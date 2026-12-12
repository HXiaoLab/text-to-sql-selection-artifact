"""Enumerate atomic pair subsets and compare certificates with online discovery."""
import argparse
from collections import Counter, defaultdict
import csv
from functools import lru_cache
from itertools import product
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "a100/judges"))
import paired_replay as paired
import replay as judge

NAMES = ("source", "cross", "loss", "cross_loss")
FIELDS = tuple(name + "_" + c for name in NAMES for c in ("R", "G"))


@lru_cache(None)
def lattice(m, width):
    """One axis per pair. Digits count wins for the first endpoint, or * (width+1).

    Build winner bits directly on complete profiles. A wildcard cell is the
    union of its possible replacements. Equal scores favor smaller indices.
    """
    edges = judge.edges(m, 1)
    p = len(edges)
    assert m <= 5 and width in (1, 2) and p <= 10
    base = width + 2
    table = np.zeros((base,) * p, dtype=np.uint8)
    scores = np.zeros((m,) + (width + 1,) * p, dtype=np.int16)
    for k, (i, j) in enumerate(edges):
        digit = np.arange(width + 1, dtype=np.int16).reshape(
            (1,) * k + (width + 1,) + (1,) * (p-k-1))
        scores[i] += digit
        scores[j] += width - digit
    table[(slice(None, -1),) * p] = 1 << scores.argmax(axis=0)
    for k in range(p):
        view = np.moveaxis(table, k, 0)
        view[-1] = np.bitwise_or.reduce(view[:-1], axis=0)
    assert table.size == base ** p and np.all(table) and table.flat[-1] == (1 << m)-1
    # Row s identifies the revealed subset, with edge zero in the low bit.
    masks = np.arange(1 << p, dtype=np.int32)
    reveal = (masks[:, None] >> np.arange(p, dtype=np.int32)) & 1
    powers = base ** np.arange(p-1, -1, -1, dtype=np.int32)
    return table.ravel(), reveal * powers, reveal.sum(axis=1).astype(np.int16)


def zero_based_winner(m, votes):
    wins = Counter(votes)
    return max(range(m), key=wins.__getitem__)


def verify_witness(labels, width, votes, mask, expected, required_bits):
    state = tuple(v if mask & (1 << (k // width)) else -1 for k, v in enumerate(votes))
    possible = judge.options(len(labels), width, state)
    assert expected in possible and sum(1 << i for i in possible) == required_bits
    assert all(labels[i] == labels[expected] for i in possible)


def minimum(mask_ok, sizes):
    n = int(sizes[mask_ok].min())
    return n, np.flatnonzero(mask_ok & (sizes == n)).tolist()


def schedule(labels, width, votes, name):
    """Generator: only reveal the next observation after choosing a pending pair."""
    n = len(labels)
    edges = judge.edges(n, 1)
    losses = [0] * n
    pending = set(range(len(edges)))
    while pending:
        def key(k):
            i, j = edges[k]
            cross_first = name in ("cross", "cross_loss")
            a, b = sorted(((losses[i], i), (losses[j], j)))
            return (int(cross_first and labels[i] == labels[j]), a, b)
        k = min(pending, key=key)
        pending.remove(k)
        yield k
        if name in ("loss", "cross_loss"):
            i, j = edges[k]
            for v in votes[k*width:(k+1)*width]:
                losses[j if v == i else i] += 1


@lru_cache(None)
def analyze(labels, width, votes):
    m = len(labels)
    edges = judge.edges(m, 1)
    assert len(votes) == len(edges)*width
    assert all(v in edges[k//width] for k, v in enumerate(votes))
    digits = np.array([votes[k*width:(k+1)*width].count(i)
                       for k, (i, _) in enumerate(edges)], dtype=np.int32)
    table, strides, sizes = lattice(m, width)
    # The last offset encodes all wildcards. Replace precisely the revealed digits.
    possible = table[table.size - 1 - strides @ (width + 1 - digits)]
    w = zero_based_winner(m, votes)
    required = 1 << w
    group = sum(1 << j for j in range(m) if labels[j] == labels[w])
    assert possible[-1] == required and np.all(possible & required)
    exact, same = possible == required, (possible & group) == possible
    r, rs = minimum(exact, sizes)
    g, gs = minimum(same, sizes)
    assert 0 <= g <= r <= len(edges) and (g == 0) == (len(set(labels)) == 1)
    if width == 1:
        # A revealed comparison contributes one loss to at most one rival.
        n, score = m - 1, votes.count(w)
        assert r == (n if score == n else n * (n - score) + w)
    nested = next(((a, b) for a in rs for b in gs if a & b == b), None)
    a, b = nested if nested is not None else (rs[0], gs[0])
    for mask in (a, b):
        verify_witness(labels, width, votes, mask, w, int(possible[mask]))
    out = dict(min_R=r*width, min_G=g*width, min_gap=(r-g)*width,
               equal=int(r == g), incompatible=int(nested is None),
               R_mask=a, G_mask=b, R_minima=len(rs), G_minima=len(gs))
    for name in NAMES:
        mask = 0
        seq = schedule(labels, width, votes, name)
        for step in range(len(edges)+1):
            if same[mask] and name+"_G" not in out:
                out[name+"_G"] = step*width
                verify_witness(labels, width, votes, mask, w, int(possible[mask]))
            if exact[mask]:
                out[name+"_R"] = step*width
                verify_witness(labels, width, votes, mask, w, required)
                break
            mask |= 1 << next(seq)
        assert out[name+"_R"] >= out[name+"_G"] >= g*width and out[name+"_R"] >= r*width
    return out


def details(results):
    with (results / "workloads/copeland-questions.csv").open(newline="") as f:
        previous = {(r["size_B"], r["prompts"], int(r["round"]), r["question"]): r
                    for r in csv.DictReader(f)}
    blocks = {(b["model"], b["mode"], b["rep"]): b["rows"]
              for b in judge.load("service") if b["arm"] == "full"}
    pools = judge.load("pools")
    assert len(blocks) == 48 and len(pools) == 132 and len(previous) == 7128
    for mode, size, rep in product(judge.MODES, judge.SIZES, range(9)):
        width = 1 if mode == "single" else 2
        for q in sorted(pools, key=int):
            pool = pools[q]
            labels = tuple(pool["labels"])
            ref = previous.pop((size, mode, rep, q))
            if rep:
                votes, _ = paired.vector(len(labels), width, blocks[size, mode, rep][q])
            else:
                a, b = pool["judgments"][size]
                votes = tuple(a) if width == 1 else tuple(v for z in zip(a, b, strict=True) for v in z)
            facts = analyze(labels, width, votes)
            assert all(facts[k] == int(ref[k]) for k in FIELDS[:4])
            assert ref["stratum"] == "mixed" or not facts["incompatible"]
            yield dict(prompts=mode, size_B=size, round=rep, question=q, db=pool["db"],
                       stratum=ref["stratum"], Full=len(votes), **facts)
    assert not previous


def totals(sample, **key):
    assert len({x["question"] for x in sample}) == len(sample)
    sums = {k: sum(x[k] for x in sample) for k in
            ("Full", "min_R", "min_G", "min_gap", "equal", "incompatible", *FIELDS)}
    for name in NAMES:
        for c in ("R", "G"):
            sums[name+"_extra_"+c] = sums[name+"_"+c] - sums["min_"+c]
        sums[name+"_gap"] = sums[name+"_R"] - sums[name+"_G"]
        assert sums[name+"_gap"] == sums["min_gap"] + sums[name+"_extra_R"] - sums[name+"_extra_G"]
    for a, b in (("source", "cross"), ("loss", "cross_loss")):
        for c in ("R", "G"):
            delta = sums[b+"_"+c] - sums[a+"_"+c]
            sums[b+"_delta_"+c] = delta
        sums[b+"_reversal"] = int(sums[b+"_delta_R"] > 0 > sums[b+"_delta_G"])
    # Exploratory overlap of a schedule-dependent event and an order-free test.
    opposite = [x for x in sample if x["source_R"] < x["cross_R"] and x["source_G"] > x["cross_G"]]
    sums["opposite"] = len(opposite)
    sums["intersection"] = sum(x["incompatible"] for x in opposite)
    return dict(**key, questions=len(sample), **sums)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True, help="output of the original workflow")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    rows = list(details(args.results))
    by = defaultdict(list)
    for x in rows:
        by[x["prompts"], x["size_B"], x["round"]].append(x)
    summary, omissions = [], []
    assert len(rows) == 7128 and len(by) == 54
    for (mode, size, rep), items in by.items():
        assert len(items) == 132
        for kind in ("all", "single", "unanimous", "distinct", "mixed"):
            sample = [x for x in items if kind == "all" or x["stratum"] == kind]
            key = dict(prompts=mode, size_B=size, round=rep, stratum=kind)
            summary.append(totals(sample, **key))
            if rep == 0:
                for db in range(11):
                    subset = [x for x in sample if x["db"] != db]
                    omissions.append(totals(subset, **key, omitted_db=db))
    args.output.mkdir(exist_ok=True, parents=True)
    for name, data in [("lists", rows), ("totals", summary), ("omit-db", omissions)]:
        paired.write(args.output / ("evidence-" + name + ".csv"), data)
    print("Verified 792 frozen and 6,336 served records, both minima and four schedules.")


if __name__ == "__main__":
    main()
