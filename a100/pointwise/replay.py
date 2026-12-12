"""Replay A100 individual scores and aggregate recorded service clocks offline."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import runpy

import numpy as np


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WIDTHS = (1, 2, 4, 8, 16)
SEED = 20261202
DRAWS = 10000


def read(path):
    with gzip.open(path, "rt", encoding="utf-8") as source:
        return [json.loads(line) for line in source]


def load(name):
    return read(HERE / "data" / (name + ".jsonl.gz"))


def winner(priors, logp):
    return int(np.argmax(np.asarray(priors, np.float32) + np.asarray(logp, np.float32)))


def lever():
    """One price per model-input key. Use its first source occurrence's log score."""
    shared = runpy.run_path(str(ROOT / "policies/individual.py"))["shared"]
    tape = read(ROOT / "tapes/lever.jsonl.gz")
    fresh = {x["q"]: x for x in load("lever")}
    assert len(tape) == len(fresh) == 1032
    totals = Counter()
    drift = []
    for i, x in enumerate(tape):
        assert x["question"] == i + 1
        slots = x["slots"]
        tokens = x["tokens"]
        priors = [float(np.float32(s["prior"])) for s in slots]
        texts = [s["sha"] for s in slots]
        rows = [("result", s["ord"]) if s["status"] == "ok" and not s["volatile"]
                and not s["unordered_limit"] else ("opaque", s["sha"]) for s in slots]
        first = [tokens.index(t) for t in tokens]
        all_scores = {"legacy": [s["logyes"] for s in slots],
                      "native": fresh[i]["native"], "singleton": fresh[i]["singleton"]}
        drift.extend(abs(a-b) for a, b in zip(all_scores["native"], all_scores["singleton"], strict=True))
        decisions = {}
        for layout, scores in all_scores.items():
            assert len(scores) == len(slots) and max(scores) <= 0
            w = winner(priors, [scores[j] for j in first])
            assert w == winner(priors, scores)
            decisions[layout] = [w]
            for contract, labels in (("G", rows), ("R", texts)):
                chosen, keys = shared(texts, rows, priors, tokens,
                                      lambda j: scores[first[j]], contract)
                assert labels[chosen] == labels[w]
                totals[layout + "_" + contract] += len(keys)
                decisions[layout].append((chosen, keys))
        assert decisions["legacy"] == decisions["native"] == decisions["singleton"]
    assert len(drift) == 19358 and totals["native_G"] == 2176 and totals["native_R"] == 2786
    return dict(questions=len(tape), slots=len(drift), changed_native_vs_singleton=int(np.count_nonzero(drift)),
                max_logp_delta=max(drift), changed_winner_or_trace=0, calls=totals)


def grade_bills(row, scores):
    """For each unseen key, try its upper endpoint with all other unknowns at zero."""
    slots = row["slots"]
    tier = max(s["tier"] for s in slots)
    valid = [i for i, s in enumerate(slots) if s["tier"] == tier]
    order = list(dict.fromkeys(slots[i]["key"] for i in valid))
    values = dict(zip(row["keys"], scores, strict=True))
    text = [s["text"] for s in slots]
    result = [s["result"] for s in slots]
    guard = [("r", r) if row["eligible"][t] else ("t", t) for t, r in zip(text, result)]

    def pick(v):
        return max(valid, key=lambda i: (v[slots[i]["key"]], -i))

    w = pick(values)
    bills = {}
    for n in range(len(order)+1):
        low = {k: values[k] if k in order[:n] else 0 for k in order}
        possible = {pick(low)}
        for k in order[n:]:
            possible.add(pick({**low, k: 1}))
        assert w in possible
        for goal, labels in (("G", result), ("guard", guard), ("R", text)):
            if all(labels[i] == labels[w] for i in possible):
                bills.setdefault(goal, n)
    assert bills["G"] <= bills["guard"] <= bills["R"]
    return (text[w], result[w]), bills


def yes(pair):
    return float(1 / (1 + np.exp(pair[1] - pair[0])))


def grade_flash():
    data = load("gradesql")
    costs = defaultdict(Counter)
    stats = Counter()
    for x in data:
        role = {"natural": "balanced", "stress": "competitive"}[x["role"]]
        native, bill = grade_bills(x, x["native"])
        costs[role].update(bill)
        costs[role].update(pools=1, keys=len(x["keys"]))
        control = [grade_bills(x, [yes(p) for p in x[b]]) for b in ("singleton", "mixed")]
        assert control[0][0] == control[1][0]
        stats["changed_text_vs_native"] += native[0] != control[0][0][0]
        stats["changed_result_vs_native"] += native[1] != control[0][0][1]
        stats["with_partners"] += len(x["keys"]) > 1
        for k, (_, bills) in zip(("first_token_singleton", "first_token_mixed"), control):
            costs[k].update(bills)
    assert len(data) == 120
    assert stats == {"with_partners": 103, "changed_text_vs_native": 58, "changed_result_vs_native": 5}
    assert costs["balanced"] == dict(pools=80, keys=289, G=39, guard=76, R=96)
    assert costs["competitive"] == dict(pools=40, keys=190, G=78, guard=81, R=81)
    assert costs["first_token_singleton"] == costs["first_token_mixed"] == dict(G=254, guard=385, R=444)
    flash = load("flash")
    for x in flash:
        for layout in ("singleton", "mixed"):
            scores = [(g["votes"]*yes(p), g["votes"], -g["slot"])
                      for g, p in zip(x["groups"], x[layout], strict=True)]
            assert -max(scores)[2] == x["archived_slot"]
    n = sum(len(x["groups"]) for x in flash)
    assert len(flash) == 4 and n == 12
    return dict(grade_bills=costs, first_token_control=stats,
                flash=dict(pools=len(flash), keys=n, winner_changes=0))


def stats_ms(ns):
    values = np.asarray(ns, dtype=float) / 1e6
    return dict(mean=float(values.mean()), p50=float(np.percentile(values, 50)),
                p95=float(np.percentile(values, 95)))


class Spider:
    def __init__(self):
        self.ref = {x["id"]: x for x in load("references")}
        self.ids = sorted(self.ref)
        self.clusters = np.array([self.ref[i]["cluster"] for i in self.ids])
        self.draw = np.random.default_rng(SEED).integers(19, size=(DRAWS, 19))
        self.winners = {}
        assert len(self.ids) == 100 and set(self.clusters) == set(range(19))
        assert sum(len(x["priors"]) for x in self.ref.values()) == 1870
        assert sum(len(x["order"]) for x in self.ref.values()) == 1440
        for i, x in self.ref.items():
            for b in WIDTHS:
                self.winners[i, b] = winner(x["priors"], x["scores"][str(b)])
                assert self.winners[i, b] == self.winners[i, 1]

    def check(self, row, slot, arm, width=1):
        q = row["id"]
        labels = self.ref[q]["literals" if arm in ("PR", "R", "Full") else "labels"]
        assert labels[slot] == labels[self.winners[q, width]]

    def vector(self, data, value):
        by_q = {(x["id"], x["rep"]): value(x) for x in data}
        assert len(by_q) == len(data) == 200
        return np.array([(by_q[q, 0] + by_q[q, 1])/2 for q in self.ids])

    def interval(self, numerator, denominator=None):
        """Ratio of cluster sums, with all observations from a sampled DB kept."""
        if denominator is None:
            denominator = np.ones(len(numerator))
        n = np.bincount(self.clusters, weights=numerator)
        d = np.bincount(self.clusters, weights=denominator)
        samples = n[self.draw].sum(1) / d[self.draw].sum(1)
        return [float(n.sum()/d.sum()), *np.percentile(samples, [2.5, 97.5]).tolist()]

    def prepaid(self):
        data = load("prepaid")
        index = {(x["id"], x["rep"], x["arm"]): x for x in data}
        assert len(data) == len(index) == 600
        for row in data:
            self.check(row, row["selected"], row["arm"])
            assert row["paid"] == len(row["inputs"])
        audit = json.loads((ROOT / "snapshot/manifest.json").read_text())
        expected = {p["id"]: p for p in audit["pairs"]}
        for rep in range(2):
            changed = {i for i in self.ids if index[i, rep, "G"]["literal"] != index[i, rep, "R"]["literal"]}
            paths = sum(index[i, rep, "G"]["inputs"] != index[i, rep, "R"]["inputs"] for i in self.ids)
            assert changed == set(expected) and len(changed) == 12 and paths == 26
            for i in changed:
                for goal in ("G", "R"):
                    s = index[i, rep, goal]
                    assert expected[i][goal]["slot"] == s["selected"]
                    assert expected[i][goal]["sql_sha256"] == s["literal"]
        return dict(changed_paths=paths, matched_snapshot_pairs=sorted(changed))

    def batches(self):
        data = load("batch")
        assert len(data) == 5000
        cells = {}
        for b in WIDTHS:
            arm, t, reads = {}, {}, {}
            for a in ("PG", "PR", "R", "S", "U"):
                rows = [x for x in data if x["arm"] == a and x["B"] == b]
                for x in rows:
                    self.check(x, x["slot"], a, b)
                    assert x["paid"] == len(x["inputs"]) == x["earliest_sequential"] + x["overshoot"]
                    assert x["inputs"] == self.ref[x["id"]]["order"][:x["paid"]]
                t[a] = self.vector(rows, lambda x: x["elapsed_ns"]/1e6)
                reads[a] = self.vector(rows, lambda x: x["reads"])
                arm[a] = dict(ms=stats_ms([r["elapsed_ns"] for r in rows]),
                              reads_per_100=float(reads[a].sum()), paid_per_100=sum(r["paid"] for r in rows)/2,
                              overshoot_per_100=sum(r["overshoot"] for r in rows)/2,
                              launches_per_100=sum((r["paid"]+b-1)//b for r in rows)/2,
                              acquisition_ms=sum(r["exec_ns"] for r in rows)/2e8,
                              scoring_ms=sum(r["forward_ns"] for r in rows)/2e8)
            assert arm["U"]["reads_per_100"] == 1780 and arm["R"]["reads_per_100"] == 0
            shift = [abs(x["scores"]["1"][k] - x["scores"][str(b)][k])
                     for x in self.ref.values() for k in x["order"]]
            cells[b] = dict(arms=arm, changed_scores=int(np.count_nonzero(shift)), max_delta=max(shift),
                            PR_minus_PG_ms=self.interval(t["PR"]-t["PG"]),
                            S_minus_U_ms=self.interval(t["S"]-t["U"]),
                            extra_ms_per_read=self.interval(t["S"]-t["U"], reads["U"]-reads["S"]),
                            U_cost_per_read_ms=arm["U"]["acquisition_ms"]*100/1780)
        assert [cells[b]["arms"]["PG"]["overshoot_per_100"] for b in WIDTHS] == [0,65,209,433,760]
        return cells


def generation():
    data = load("generation")
    result = {}
    n, count = 5, 100
    rows = [x for x in data if x["N"] == n]
    assert len(rows) == len({r["id"] for r in rows}) == count
    timing = []
    for r in rows:
        inline = r["services"][0]
        assert (inline["arm"], inline["B"]) == (r["inline_arm"], r["inline_width"])
        t = [r["gen_ns"], inline["forward_ns"], r["preview_ns"]+inline["exec_ns"]]
        timing.append([r["inline_total_ns"], *t, r["inline_total_ns"]-sum(t)])
    clocks = np.asarray(sorted(timing), dtype=float)/1e6
    names = ("total", "generation", "forward", "sql", "orchestration")
    result[n] = dict(questions=count, fresh_draws=sum(x["fresh_draws"] for x in rows),
                     mean_ms=dict(zip(names, clocks.mean(axis=0).tolist())))
    assert round(result[5]["mean_ms"]["total"], 2) == 455.15
    assert round(result[5]["mean_ms"]["generation"], 2) == 431.12
    return result


def main():
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    spider = Spider()
    report = dict(bootstrap=dict(seed=SEED, draws=DRAWS, clusters=19),
                  lever=lever(), controls=grade_flash(), prepaid=spider.prepaid(),
                  batch=spider.batches(), generation=generation())
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    print("A100 scores and service traces verified. Wrote", args.output)


if __name__ == "__main__":
    main()
