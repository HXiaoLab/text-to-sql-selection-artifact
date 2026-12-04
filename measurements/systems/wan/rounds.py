"""Rebuild the WAN block estimates and validate deliveries from the released numeric ledgers."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
from math import floor
from pathlib import Path
from random import Random
from statistics import fmean
import struct
from zipfile import ZipFile

ARMS = ("R", "S", "U", "SB", "UB")
LOADS = (1, 8)
PAIRS = (("S", "U"), ("SB", "UB"), ("R", "UB"), ("S", "UB"), ("SB", "R"),
         ("S", "R"), ("SB", "S"), ("UB", "U"), ("R", "U"), ("SB", "U"))
REPS = 5
DRAWS = 10000
SEED = 20261204
METRICS = ("throughput_rps", "p95_ms", "mean_ms")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def percentile(ordered, p):
    """Linear interpolation, with index (n - 1) p."""
    x = (len(ordered) - 1) * p
    lo = floor(x)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (x - lo)


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def for_reference(source, filename):
    if source.is_dir():
        return (source / filename).read_bytes()
    with ZipFile(source) as z:
        return z.read("wan-figure6/records/" + filename)


def float32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def load_reference(source):
    original = for_reference(source, "exhaustive.json")
    corrections = for_reference(source, "version-check.json")
    overrides = {(r["db"], r["literal"]): r["remote"]
                 for r in json.loads(corrections)["mismatches"]}
    questions = {}
    sql = {}
    for q in json.loads(original):
        qid = q["id"]
        slots = q["slots"]
        winner = max(range(len(slots)), key=lambda j: float32(slots[j]["prior"] + slots[j]["logp"]))
        require(qid not in questions and q["winner"] == winner, f"Invalid native reference for {qid}")
        for s in slots:
            key = (q["db"], s["literal"])
            if key in overrides:
                for field in ("status", "arity", "rows", "ordered"):
                    if field in overrides[key]:
                        s[field] = overrides[key][field]
                    else:
                        s.pop(field, None)
            value = tuple(s.get(k) for k in ("status", "arity", "rows", "ordered"))
            require(key not in sql or sql[key] == value, "Conflicting reference for database/literal")
            sql[key] = value
        questions[qid] = q
    require(len(questions) == 100 and len({q["db"] for q in questions.values()}) == 19,
            "Original panel must have 100 requests in 19 databases")
    return questions, sql, {"exhaustive_sha256": fingerprint(original), "version_check_sha256": fingerprint(corrections),
                            "remote_version_overrides":len(overrides)}


def validate_block(b, refs, sql):
    arm, load = b["arm"], b["load"]
    label = f'{b["rep"]}/{load}/{arm}'
    rows = b["rows"]
    require(len(rows) == len(refs) and {r["id"] for r in rows} == refs.keys(), f"Incomplete block {label}")
    require(b["end_ns"] == max(r["end_ns"] for r in rows), f"Wrong makespan endpoint {label}")
    identity_fields = ("literal", "status", "arity", "rows", "ordered")
    counts = Counter({k: 0 for k in ("executions","forwards","rpcs","request_bytes","response_bytes",
                                        "deliveries_exact","deliveries_result_only","deliveries_failed",
                                        "capture_matches","capture_mismatches","requests_with_execution")})
    deltas = []
    failed = []
    outputs = {}
    physical_keys = set()
    worker_intervals = defaultdict(list)
    for row in rows:
        qid = row["id"]
        ref = refs[qid]
        db = ref["db"]
        require(db == row["db"] and 0 <= row["worker"] < load, f"Bad worker/database {label}/{qid}")
        require(b["begin_ns"] <= row["start_ns"] < row["end_ns"] <= b["end_ns"], f"Out-of-clock row {label}/{qid}")
        worker_intervals[row["worker"]].append((row["start_ns"], row["end_ns"]))
        slots = ref["slots"]
        selected = slots[row["slot"]]
        winner = slots[ref["winner"]]
        require(selected["literal"] == row["literal"], f"Slot/literal mismatch {label}/{qid}")
        same_literal = winner["literal"] == selected["literal"]
        same_result = (winner["status"] == selected["status"] == "ok"
                       and all(winner[k] == selected[k] for k in ("arity", "rows", "ordered")))
        if same_literal:
            counts["deliveries_exact"] += 1
        elif same_result and arm != "R":
            counts["deliveries_result_only"] += 1
        else:
            counts["deliveries_failed"] += 1
            failed.append({"id": qid, "reason": "native delivery", "slot": row["slot"]})
        outputs[qid] = (row["slot"], selected["literal"])
        captures = row["captures"]
        reads = sum(c["executed"] for c in captures)
        counts["requests_with_execution"] += int(reads > 0)
        counts["executions"] += reads
        if arm == "R":
            require(not captures, f"Zero-read R acquired a certificate {label}/{qid}")
        if arm in ("S", "SB"):
            require(len(captures) <= 2, f"Selective policy exceeded two captures {label}/{qid}")
        for c in captures:
            s = slots[c["slot"]]
            require(c["executed"] in (0, 1), f"Bad executed flag {label}/{qid}")
            if c["executed"]:
                key = (db, c["literal"])
                require(key not in physical_keys, f"Double purchase {label}/{qid}")
                physical_keys.add(key)
            same = all(c.get(k) == s.get(k) for k in identity_fields)
            counts["capture_matches" if same else "capture_mismatches"] += 1
            if not same:
                failed.append({"id": qid, "reason": "captured result", "slot": c["slot"]})
        invoices = row["rpc"]
        require(len(invoices) == reads if arm in ("R", "S", "U") else len(invoices) <= reads,
                f"Wrong number of RPCs for {label}/{qid}")
        require(bool(invoices) == bool(reads), f"Missing or empty paid RPC {label}/{qid}")
        if arm == "UB":
            require(len(invoices) <= 1, f"Read-all batch split within {label}/{qid}")
        for invoice in invoices:
            for field in ("request_bytes", "response_bytes"):
                require(isinstance(invoice[field], int) and invoice[field] > 0, f"Bad framed bytes {label}/{qid}")
                counts[field] += invoice[field]
        counts["rpcs"] += len(invoices)
        counts["forwards"] += len(row["forwards"])
        for f in row["forwards"]:
            deltas.append(abs(slots[f["slot"]]["logp"] - f["logp"]))
    for intervals in worker_intervals.values():
        ordered = sorted(intervals)
        require(all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:])), f"Overlapping same-worker requests {label}")
    if arm in ("U", "UB"):
        unguarded = {key for key, value in sql.items() if value[0] not in ("unordered_limit", "volatile")}
        require(physical_keys == unguarded, f"Read-all omitted or added SQL keys {label}")
    return dict(counts), max(deltas, default=0.), failed, outputs


def measure(durations, spans):
    latencies = sorted(t for group in durations for t in group)
    seconds = sum(spans) / 1e9
    return dict(mean_ms=fmean(latencies), p95_ms=percentile(latencies, .95),
                throughput_rps=len(latencies) / seconds, requests=len(latencies), elapsed_s=seconds)


def interval(counts):
    """Quantiles of 10k draws; equivalent draws can be grouped by block multiplicity."""
    values = sorted(v for v, n in counts for _ in range(n))
    return [percentile(values, .025), percentile(values, .975)]


def describe(records, prior):
    refs, sql, info = load_reference(prior)
    blocks = {}
    outputs = {}
    acquisitions = {}
    info["panel_requests"] = len(refs)
    info["databases"] = len({r["db"] for r in refs.values()})
    comparisons = []
    for path in sorted(records.glob("block-*.json")):
        b = json.loads(path.read_bytes())
        rep, load, arm = key = b["rep"], b["load"], b["arm"]
        require(arm in ARMS and load in LOADS and b.get("site", "remote") == "remote" and key not in blocks,
                f"Unexpected/duplicate block {path.name}")
        counts, max_delta, failed, results = validate_block(b, refs, sql)
        durations = [(r["end_ns"] - r["start_ns"]) / 1e6 for r in b["rows"]]
        span = b["end_ns"] - b["begin_ns"]
        summary = dict(rep=rep, clients=load, arm=arm, **measure([durations], [span]), **counts,
                       max_forward_logp_delta=max_delta)
        blocks[key] = (summary, durations, span)
        outputs[key] = results
        acquisitions[key] = {
            r["id"]: {(r["db"], c["literal"]) for c in r["captures"] if c["executed"]}
            for r in b["rows"]
        }
        comparisons.extend({**d, "rep":rep, "clients":load, "arm":arm} for d in failed)
    reps = sorted({key[0] for key in blocks})
    require(len(reps) == REPS and len(blocks) == REPS * len(ARMS) * len(LOADS),
            f"Expected {REPS} complete paired rounds at both client loads; found {len(blocks)} cells")
    # Draw IDs in lockstep for both arms, all requests retained each time a block is drawn.
    rng = Random(SEED)
    draws = Counter(tuple(sorted(rng.randrange(REPS) for _ in reps)) for _ in range(DRAWS))
    original = tuple(range(REPS))

    @lru_cache(maxsize=None)
    def sample(load, arm, draw):
        bb = [blocks[reps[i], load, arm] for i in draw]
        return measure([b[1] for b in bb], [b[2] for b in bb])

    cells = {}
    contrasts = {}
    for load in LOADS:
        for arm in ARMS:
            rep_summaries = [blocks[k, load, arm][0] for k in reps]
            pooled = dict(sample(load, arm, original))
            for field in ("executions", "forwards", "rpcs", "request_bytes", "response_bytes",
                          "requests_with_execution", "deliveries_exact", "deliveries_result_only",
                          "deliveries_failed", "capture_matches", "capture_mismatches"):
                pooled[field] = sum(r[field] for r in rep_summaries)
            per_question = {q: {outputs[k,load,arm][q] for k in reps} for q in refs}
            pooled["questions_changing_slot_across_reps"] = sum(len(v) > 1 for v in per_question.values())
            pooled["questions_changing_literal_across_reps"] = sum(len({x[1] for x in v}) > 1 for v in per_question.values())
            pooled["max_forward_logp_delta"] = max(r["max_forward_logp_delta"] for r in rep_summaries)
            ci = {k: interval((sample(load, arm, d)[k], n) for d, n in draws.items()) for k in METRICS}
            cells[f"{load}-{arm}"] = {"pooled":pooled, "bootstrap_95":ci, "repeats":rep_summaries}
        for a, b in PAIRS:
            def difference(draw, metric):
                return sample(load, a, draw)[metric] - sample(load, b, draw)[metric]

            paired = {k: {"difference":difference(original, k),
                          "bootstrap_95":interval((difference(d, k), n) for d, n in draws.items()),
                          "per_rep":[difference((i,), k) for i in range(REPS)]} for k in METRICS}
            paired["matched_deliveries"] = REPS * len(refs)
            paired["same_slot"] = sum(outputs[r,load,a][q][0] == outputs[r,load,b][q][0] for r in reps for q in refs)
            paired["same_literal"] = sum(outputs[r,load,a][q][1] == outputs[r,load,b][q][1] for r in reps for q in refs)
            if (a, b) in (("SB", "S"), ("UB", "U")):
                comparisons_by_rep = []
                for rep in reps:
                    left, right = acquisitions[rep,load,a], acquisitions[rep,load,b]
                    left_keys = set().union(*left.values())
                    right_keys = set().union(*right.values())
                    changed = [q for q in refs if left[q] != right[q]]
                    comparisons_by_rep.append(dict(rep=rep, only_left_block_keys=sorted(left_keys - right_keys),
                                                   only_right_block_keys=sorted(right_keys - left_keys),
                                                   changed_acquisition_owners_or_keys=sorted(changed),
                                                   same_delivery_literals=sum(outputs[rep,load,a][q][1] == outputs[rep,load,b][q][1] for q in refs)))
                paired["physical_acquisitions_and_deliveries"] = comparisons_by_rep
            contrasts[f"{load}-{a}-minus-{b}"] = paired
    return {"design":{"replicates":REPS,"bootstrap_draws":DRAWS,"random_seed":SEED,
                      "sampling_unit":"paired full-roster timing round within each concurrency",
                      "quantile":"linear; pooled over all request latencies in selected blocks",
                      "throughput":"sum of requests / sum of makespans"},
            "reference":info,"cells":cells,"paired":contrasts,"parity_failures":comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path, help="Directory of measured block-*.json files")
    parser.add_argument("prior", type=Path, help="Prior records directory or original wan-sqlite-reproduction.zip")
    parser.add_argument("output", type=Path, help="Rebuilt numerical JSON summary")
    args = parser.parse_args()
    result = describe(args.records, args.prior)
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")
    if result["parity_failures"]:
        raise SystemExit("Completed with delivery or capture mismatches; inspect parity_failures.")


if __name__ == "__main__":
    main()
