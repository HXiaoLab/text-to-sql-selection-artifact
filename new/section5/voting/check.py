"""Second implementation: enumerate subsets of unseen keys joining each possible winner.

This verifier imports neither the first replay nor the published certificate. Also
recompute held-out selections from unaggregated paid bills.
"""
import argparse
import csv
import gzip
import itertools
import json
import os
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ART = Path(os.environ.get("SQL_IDENTITY_ARTIFACT", HERE.parents[2])).resolve()
NAMES = ["frequency", "first_frequency", "source", "interleave",
         *[f"prefix{k}" for k in range(2, 7)], *[f"margin{k}" for k in range(1, 6)]]
FRESH = -2
FAIL = -1


def csv_gz(path):
    with gzip.open(path, "rt", newline="") as stream:
        yield from csv.DictReader(stream)


def inputs():
    for panel, name in (("Spider", "tapes/vote.jsonl.gz"), ("BIRD", "new/bird-vote-transfer/tape.jsonl.gz")):
        with gzip.open(ART/name, "rt") as stream:
            for row in map(json.loads, stream):
                if panel == "Spider":
                    if row["size"] == 7:
                        yield panel, row["question"], row, row["u"]
                else:
                    for lab, method in ((panel, "spider"), ("BIRD_native", "bird")):
                        yield lab, row["id"], row, [dict(a[method], shape=a["shape"]) for a in row["u"]]


def verify(trace, fields, out, stats):
    slots = [fields[i] for i in trace["slots"]]
    ordered_keys = list(dict.fromkeys(v["lexical"] for v in slots))
    obs = [next(v for v in slots if v["lexical"] == k) for k in ordered_keys]
    weights = [sum(v["lexical"] == k for v in slots) for k in ordered_keys]
    ranked = sorted(range(len(weights)), key=lambda i: (-weights[i], i))
    all_keys = set(ranked)
    dynamic = trace["clock"] or trace["unordered_limit"]

    @lru_cache(None)
    def judgment(read):
        stats["distinct_row_masks"] += 1
        known = {i: obs[i]["native"] for i in read if obs[i]["native"] >= 0}
        remaining = sorted(all_keys-read)
        options = set()
        for target in set(known.values()) | {FRESH}:
            anchors = [obs[i] for i in known if known[i] == target]
            available = remaining
            if anchors:
                t = anchors[0]
                available = [j for j in remaining if
                             (not t["native_rows"] or obs[j]["shape"][0] in (0, t["width"])) and
                             (t["native_rows"] <= 1 or not obs[j]["shape"][1])]
            empty_observed = any(not obs[i]["native_rows"] for i in known)
            for length in range(len(available)+1):
                for join in itertools.combinations(available, length):
                    if target == FRESH and empty_observed and len({obs[j]["shape"][0] for j in join} - {0}) > 1:
                        continue
                    stats["winner_assignments"] += 1
                    assignments = {**known, **dict.fromkeys(join, target)}
                    if not assignments:
                        options.add((FAIL, FAIL))
                        continue
                    totals = Counter()
                    for i, group in assignments.items():
                        totals[group] += weights[i]
                    winner = min(assignments, key=lambda i: (-totals[assignments[i]], i))
                    options.add((winner, assignments[winner]))
        if (FAIL, FAIL) in options:
            finished = options == {(FAIL, FAIL)}
            return finished, finished, finished
        groups = {group for _, group in options}
        weak = len(groups) == 1 and FRESH not in groups
        exact = len({obs[j]["form"] for j, _ in options}) == 1
        if exact or dynamic:
            return weak, exact, exact
        def equivalent(i, j, group):
            a, b = obs[i], obs[j]
            if a["form"] == b["form"] or i == j:
                return True
            if not b["safe"]:
                return False
            if j in read:
                return a["full"] == b["full"]
            if group != a["native"]:
                return False
            width, _, distinct = b["shape"]
            if a["native_rows"] == 0:
                return bool(width and width == a["width"])
            return distinct and a["native_rows"] == a["rows"] and (a["rows"] <= 1 or not trace["ordered"])
        g = any(obs[i]["safe"] and all(equivalent(i, j, group) for j, group in options) for i in known)
        return weak, g, exact

    for method in NAMES:
        seen = frozenset()
        found = {}
        while True:
            weak, g, r = judgment(seen)
            for tag, certified in (("G", g), ("R", r)):
                if certified:
                    found.setdefault(tag, len(seen))
            if r:
                break
            prefix = 0
            if method == "source" or method == "interleave" and weak:
                prefix = len(obs)
            if method == "first_frequency":
                prefix = 1
            if method.startswith("prefix"):
                prefix = int(method.removeprefix("prefix"))
            if method.startswith("margin"):
                prefix = int(weights[ranked[0]]-weights[0] <= int(method.removeprefix("margin")))
            key = min(all_keys-seen, key=lambda i: (0, i) if i < prefix else (1, ranked.index(i)))
            seen = seen | {key}
        assert [found[c] for c in "GR"] == [int(out[f"{method}_{c}"]) for c in "GR"], (out, method)
        stats["paired_policy_bills"] += 1


def main(folder):
    bills = {(r["panel"], int(r["question"])): r for r in csv_gz(folder/"bills.csv.gz")}
    db = defaultdict(Counter)
    stats = Counter()
    for panel, q, row, obs in inputs():
        data = bills.pop((panel, q))
        verify(row, obs, data, stats)
        stats["verified_input_rows"] += 1
        for p in NAMES:
            for c in "GR":
                db[panel, data["db"]][p,c] += int(data[f"{p}_{c}"])
    assert not bills
    with (folder/"heldout.csv").open() as stream:
        for f in csv.DictReader(stream):
            menu = NAMES[:3] if f["menu"] == "published" else NAMES
            train = Counter()
            for (panel, cluster), counts in db.items():
                if panel == f["panel"] and cluster != f["db"]:
                    train.update(counts)
            test = db[f["panel"], f["db"]]
            chosen = []
            for cs, label in (("G","G_policy"), ("R","R_policy"), ("GR","shared_policy")):
                p = min(menu, key=lambda name: sum(train[name, c] for c in cs))
                assert p == f[label]
                chosen.append(p)
            g, r, shared = chosen
            assert int(f["shared_minus_separate"]) == test[shared,"G"]+test[shared,"R"]-test[g,"G"]-test[r,"R"]
            assert int(f["G_cross_excess"]) == test[r,"G"]-test[g,"G"]
            assert int(f["R_cross_excess"]) == test[g,"R"]-test[r,"R"]
            stats["verified_heldout_folds"] += 1
    print(json.dumps(dict(stats), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE)
    main(parser.parse_args().out)
