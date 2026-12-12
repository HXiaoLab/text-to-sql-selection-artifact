"""Independent check of all smallest certificates and the four online policies.

This check reads pair outcomes directly and uses the capacitated matching
condition. It does not import the wildcard array or its ordering code.
"""
import argparse
from functools import cache
from itertools import combinations, product
from pathlib import Path
import csv
import gzip
import json
import sys

sys.dont_write_bytecode = True
JUDGES = Path(__file__).resolve().parents[1] / "a100/judges"
sys.path.insert(0, str(JUDGES))
from possible import feasible


@cache
def pairs(n):
    return tuple(combinations(range(n), 2))


@cache
def pending(n, width, mask):
    return tuple(pair for i, pair in enumerate(pairs(n)) if not mask >> i & 1
                 for _ in range(width))


@cache
def winners(wins, width, mask):
    return feasible(len(wins), wins, pending(len(wins), width, mask))


@cache
def audit(groups, outcomes, width):
    n = len(groups)
    edges = pairs(n)
    assert len(outcomes) == len(edges)
    assert all(len(v) == width and all(w in e for w in v)
               for e, v in zip(edges, outcomes, strict=True))
    full = sum(outcomes, ())
    winner = max(range(n), key=full.count)

    def score(mask):
        votes = [w for k, pair in enumerate(outcomes) if mask >> k & 1 for w in pair]
        return tuple(votes.count(i) for i in range(n))

    # Stop after the last subset at the first cardinality sufficient for R.
    r_sets, g_sets = set(), set()
    for size in range(len(edges) + 1):
        seek_g = not g_sets
        for subset in combinations(range(len(edges)), size):
            mask = sum(1 << k for k in subset)
            possible = winners(score(mask), width, mask)
            assert winner in possible
            if len(possible) == 1:
                r_sets.add(mask)
            if seek_g and all(groups[i] == groups[winner] for i in possible):
                g_sets.add(mask)
        if r_sets:
            break
    r = min(r_sets).bit_count()
    g = min(g_sets).bit_count()
    nested = any(b & ~a == 0 for a in r_sets for b in g_sets)
    check = dict(min_R=width*r, min_G=width*g, Full=len(full), min_gap=width*(r-g),
                 R_minima=len(r_sets), G_minima=len(g_sets),
                 equal=int(r == g), incompatible=int(not nested))

    # Rank by attainable score, recomputing it from wins and unseen incident calls.
    for name in ("source", "cross", "loss", "cross_loss"):
        mask = 0
        while True:
            wins = score(mask)
            possible = winners(wins, width, mask)
            calls = width * mask.bit_count()
            if len({groups[i] for i in possible}) == 1:
                check.setdefault(name + "_G", calls)
            if possible == (winner,):
                check[name + "_R"] = calls
                break
            unseen = pending(n, width, mask)
            order = list(range(n))
            if name.endswith("loss"):
                order.sort(key=lambda i: -(wins[i] + sum(i in e for e in unseen)))
            priority = [tuple(sorted(e)) for e in combinations(order, 2) if tuple(sorted(e)) in unseen]
            if name.startswith("cross"):
                priority.sort(key=lambda e: groups[e[0]] == groups[e[1]])
            mask |= 1 << edges.index(priority[0])
    return check, r_sets, g_sets


def load(name):
    with gzip.open(JUDGES / (name + ".json.gz")) as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    if not __debug__:
        parser.error("Enable assertions")
    directory = parser.parse_args().directory
    pools = load("pools")
    full = {(b["model"], b["mode"], b["rep"]): b["rows"]
            for b in load("service") if b["arm"] == "full"}
    remaining = set(product(("single", "dual"), ("7", "14", "32"), range(9), pools))
    with (directory / "evidence-lists.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            kind, size, rnd, key = row["prompts"], row["size_B"], int(row["round"]), row["question"]
            remaining.remove((kind, size, rnd, key))
            width = 1 if kind == "single" else 2
            group = tuple(pools[key]["labels"])
            if rnd:
                record = full[size, kind, rnd][key]
                ids, votes = zip(*sorted(record[-1])) if record[-1] else ((), ())
                assert ids == tuple(range(record[4]))
                assert max(range(len(group)), key=votes.count) == record[5]
                data = tuple(votes[k:k+width] for k in range(0, len(votes), width))
            else:
                data = tuple(zip(*pools[key]["judgments"][size][:width], strict=True))
            check, r_sets, g_sets = audit(group, data, width)
            assert all(int(row[k]) == v for k, v in check.items()), (key, check)
            a, b = int(row["R_mask"]), int(row["G_mask"])
            assert a in r_sets and b in g_sets and int(bool(b & ~a)) == check["incompatible"]
            if (kind, size, rnd, key) == ("dual", "7", 0, "769"):
                assert r_sets == {15} and g_sets == {20, 36, 48}
    assert not remaining
    print("Hall checks passed for 7,128 records and both contracts.")


if __name__ == "__main__":
    main()
