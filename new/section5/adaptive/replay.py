"""Reconstruct cached labels and compare six score acquisition policies."""
import argparse
from collections import Counter, defaultdict
from functools import cache
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import platform
from statistics import median
from time import perf_counter_ns

from planner import Planner

HERE = Path(__file__).resolve().parent
POLICIES = ("source", "singleton", "greedy", "static", "pruned", "adaptive")
ENDPOINTS = ("materialized", "guarded", "text")


def encode_decisions(records):
    """Stable JSONL and RFC 1952 header across Python gzip.compress variants."""
    data = ("\n".join(json.dumps(row, separators=(",", ":"), sort_keys=True)
                      for row in records) + "\n").encode()
    buffer = BytesIO()
    # GzipFile emits OS=255; gzip.compress(mtime=0) inherits zlib's OS on 3.12.
    with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=buffer, mtime=0) as stream:
        stream.write(data)
    return buffer.getvalue()


def load(path):
    data = gzip.open(path, "rb").read() if path.suffix == ".gz" else path.read_bytes()
    return json.loads(data)


def singleton_order(labels):
    order = tuple(range(len(labels)))
    other = [i for i in order if labels[i] != labels[0]]
    if len(order) >= 3 and len(other) == 1:
        i, = other
        return (i,) + tuple(k for k in order if k != i)
    return order


def read_inputs(base):
    spider = base / "gradesql-7b/evidence"
    bird = base / "bird-purchase-order/evidence"
    spider_checks = {x["q"]: x for x in load(spider / "paired.json")}
    bird_checks = {x["q"]: x for x in load(bird / "paired.json.gz")}
    bird_scores = {x["q"]: x["verifications"] for x in load(bird / "scores.json")}
    signatures = {}
    for path in (spider/"ledger.json", spider/"paired.json", bird/"capture.json.gz",
                 bird/"scores.json", bird/"paired.json.gz"):
        signatures[str(path.relative_to(base))] = hashlib.sha256(path.read_bytes()).hexdigest()
    inputs = []
    durations = defaultdict(list)
    for dataset, dataset_rows in (("spider", load(spider / "ledger.json")),
                                  ("bird", load(bird / "capture.json.gz"))):
        for row in dataset_rows:
            q = row["q"]
            tier = max(s["tier"] for s in row["slots"])
            reps = {}
            for slot_id, s in enumerate(row["slots"]):
                if s["tier"] == tier:
                    reps.setdefault(s["key"], (slot_id, s))
            slots = [s for _, s in reps.values()]
            times = row["verifications"] if dataset == "spider" else bird_scores.get(q, [])
            paid = {v["key"]: v["score"] for v in times}
            scores = tuple(paid[k] for k in reps) if paid else ()
            assert all(0 <= v <= 1 for v in scores)
            durations[dataset].extend(v["seconds"] for v in times if v["key"] in reps)
            materialized, guarded = [], []
            for s in slots:
                text = ("text", s["text"])
                result = ("result", s["result"])
                materialized.append(text if dataset == "bird" and tier == 0 else result)
                eligible = row["executions"][s["text"]]["conservative"]
                guarded.append(result if eligible else text)
            labels = {"materialized": tuple(materialized), "guarded": tuple(guarded),
                      "text": tuple(("text", s["text"]) for s in slots)}
            n = len(slots)
            assert len(set(labels["text"])) == n
            checks = (spider_checks if dataset == "spider" else bird_checks)[q]
            if dataset == "bird":
                gate = any(singleton_order(labels[e]) != tuple(range(n)) for e in ENDPOINTS[:2])
                assert gate == bool(scores) == checks["union_trigger"]
                assert all(tuple(map(tuple, checks["endpoints"][e]["labels_in_source_order"])) == labels[e]
                           for e in ENDPOINTS[:2])
            else:
                assert len(scores) == n
            expected_slot = checks["reference_slot"]
            reference = max(range(n), key=scores.__getitem__) if scores else None
            assert (list(reps.values())[reference][0] if scores else None) == expected_slot
            inputs.append(dict(panel=row["role"] if dataset == "spider" else "bird",
                               q=q, family=row["family"], labels=labels, scores=scores,
                               n=n, reference=reference, checks=checks))
    return inputs, signatures, {k: median(v)*1000 for k,v in durations.items()}


def trainer(inputs):
    training = [r for r in inputs if r["panel"] == "natural"]
    @cache
    def fit(excluded):
        ranks = [Counter() for i in range(8)]
        for row in training:
            if row["family"] == excluded:
                continue
            for i, score in enumerate(row["scores"]):
                ranks[i][0 if score == 0 else (2 if score == 1 else 1)] += 1
        pooled = sum(ranks, Counter({0:1, 1:1, 2:1}))
        smooth = [6 * pooled[k] / pooled.total() for k in range(3)]
        return tuple(tuple((rank[k] + smooth[k]) / (rank.total() + 6) for k in range(3))
                     for rank in ranks)
    return fit


def serve(labels, probabilities, policy, read):
    clock = perf_counter_ns()
    p = Planner(labels, probabilities)
    state = p.start
    order = tuple(range(p.n))
    expected = None
    if policy == "singleton":
        order = singleton_order(labels)
    if policy in ("static", "pruned"):
        value, order = p.static_order()
        if policy == "static":
            expected = value
    if policy == "adaptive":
        expected, _ = p.adaptive(state)
    path, states = [], []
    while p.label_count(state) != 1:
        if policy == "greedy":
            i = p.greedy(state)
        elif policy == "adaptive":
            _, i = p.adaptive(state)
        else:
            feasible = p.winners(state)
            i = next(i for i in order if state[0] & (1 << i)
                     and (policy != "pruned" or i in feasible))
        if policy == "adaptive":
            states.append((state, i))
        path.append(i)
        score = read(i)
        state = p.advance(state, i, score)
    chosen = min(p.winners(state))
    elapsed_ns = perf_counter_ns() - clock
    # Audit counterfactual branches after the timed service has stopped.
    branches = []
    for state, i in states:
        alternatives = [(child[1:], p.adaptive(child)[1]) for prob, child in p.children(state, i)]
        distinct = {action for _, action in alternatives if action != -1}
        branches.append(len(distinct) > 1)
    return dict(path=path, chosen=chosen, expected=expected, branches=sum(branches)), elapsed_ns


def run(base, out):
    inputs, sources, measured_ms = read_inputs(base)
    fit = trainer(inputs)
    report, timings = [], []
    for row in inputs:
        n = row["n"]
        probabilities = fit(row["family"])[:n]
        for endpoint in ENDPOINTS:
            labels = row["labels"][endpoint]
            record = {k:row[k] for k in ("panel","q","family","n","reference")}
            record["endpoint"] = endpoint
            record["scored"] = bool(row["scores"])
            if not row["scores"]:
                record["common_fallback"] = True
                record["known_zero"] = len(set(labels)) == 1
                report.append(record)
                continue
            record["policies"] = {}
            for policy in POLICIES:
                # The planner gets only the visible labels, training prior and one paid callback.
                result, elapsed_ns = serve(labels, probabilities, policy, row["scores"].__getitem__)
                assert labels[result["chosen"]] == labels[row["reference"]]
                assert len(result["path"]) == len(set(result["path"]))
                timings.append((row["panel"], row["q"], endpoint, n, policy, elapsed_ns))
                record["policies"][policy] = result
            results = record["policies"]
            assert results["adaptive"]["expected"] <= results["static"]["expected"] + 1e-9
            if row["panel"] != "bird":
                metric = {"materialized":"result_paid", "guarded":"strict_result_paid","text":"text_paid"}[endpoint]
                assert len(results["source"]["path"]) == row["checks"][metric]
            elif endpoint != "text":
                old = row["checks"]["endpoints"][endpoint]
                assert len(results["source"]["path"]) == old["source_calls"]
                assert len(results["singleton"]["path"]) == old["new_calls"]
            report.append(record)
    out.mkdir(parents=True,exist_ok=True)
    (out/"decisions.jsonl.gz").write_bytes(encode_decisions(report))
    (out/"provenance.json").write_text(json.dumps(dict(inputs=sources,median_archived_score_ms=measured_ms),
                                                  indent=2,sort_keys=True)+'\n')
    (out/"timing.json").write_text(json.dumps(dict(platform=platform.platform(),architecture=platform.machine(),
                  python=platform.python_version(),clock="perf_counter_ns",columns=["panel","q","endpoint","n","policy","elapsed_ns"],
                  rows=timings),separators=(",",":"))+'\n')


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence",type=Path,help="directory containing gradesql-7b and bird-purchase-order")
    parser.add_argument("out",type=Path)
    args = parser.parse_args()
    run(args.evidence, args.out)
