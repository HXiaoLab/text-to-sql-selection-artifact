"""Replay both evaluation orders on the complete judgments of each served Full request."""
import argparse
from collections import Counter
import csv
import itertools
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import replay as judge

ORDERS = ("source", "cross")
CONTRACTS = ("R", "G")


def vector(n, width, row):
    """Recover call identity independently of concurrent response order."""
    pairs = judge.edges(n, width)
    paid, selected, _, seen = row[4:]
    if paid != len(pairs) or len(seen) != paid:
        raise ValueError("Incomplete Full block or incorrect call count")
    result = [None] * paid
    for index, winner in seen:
        if not 0 <= index < paid or result[index] is not None:
            raise ValueError("Invalid or duplicate call index")
        if winner not in pairs[index]:
            raise ValueError("Winner outside the compared pair")
        result[index] = winner
    counts = Counter(result)
    expected = max(range(n), key=counts.__getitem__)
    if expected != selected:
        raise ValueError("Served Full choice does not follow the recorded votes and source ties")
    return tuple(result), expected


def check(labels, width, order, votes):
    """Independently deliver just the visible judgments, checking the first stop."""
    n = len(labels)
    pairs = list(itertools.combinations(range(n), 2))
    seq = list(range(len(pairs)))
    if order == "cross":
        seq.sort(key=lambda j: labels[pairs[j][0]] == labels[pairs[j][1]])
    state = [-1] * len(votes)
    stops = {}
    for step in range(len(seq) + 1):
        # options() checks flow and feasibility against exhaustive reachable win counts.
        possible = judge.options(n, width, tuple(state))
        if len({labels[j] for j in possible}) == 1:
            stops.setdefault("G", (step * width, possible[0]))
        if len(possible) == 1:
            stops["R"] = (step * width, possible[0])
            break
        for i in range(width):
            k = seq[step] * width + i
            state[k] = votes[k]
    for contract in CONTRACTS:
        assert stops[contract] == judge.prefix(labels, width, order + "-" + contract, votes)
    return stops


def rows(pools, blocks):
    expected = set(itertools.product(judge.SIZES, judge.MODES, range(1, 9)))
    if len(pools) != 132 or Counter(p["db"] for p in pools.values()) != {i: 12 for i in range(11)}:
        raise ValueError("Unexpected question roster")
    for block in blocks:
        if block["arm"] != "full":
            continue
        size, mode, rep = (block[t] for t in ("model", "mode", "rep"))
        key = (size, mode, rep)
        if key not in expected or set(block["rows"]) != set(pools):
            raise ValueError("Unexpected Full block or incomplete question roster")
        expected.remove(key)
        width = 1 if mode == "single" else 2
        for q in sorted(pools, key=int):
            labels = pools[q]["labels"]
            votes, full = vector(len(labels), width, block["rows"][q])
            for order in ORDERS:
                stops = check(labels, width, order, votes)
                r, ri = stops["R"]
                g, gi = stops["G"]
                yield dict(size_B=size, prompts=mode, round=rep, question=q, order=order,
                           full_choice=full, R_choice=ri, G_choice=gi,
                           Full_calls=len(votes), R_calls=r, G_calls=g,
                           R_SQL_mismatch=int(ri != full),
                           G_rows_mismatch=int(labels[gi] != labels[full]))
    if expected:
        raise ValueError("Missing Full blocks")


def write(path, data):
    with path.open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    if not __debug__:
        parser.error("Use Python with assertions enabled")
    out = parser.parse_args().output
    out.mkdir(exist_ok=True, parents=True)
    detail = list(rows(judge.load("pools"), judge.load("service")))
    write(out / "paired-checks.csv", detail)
    summary = []
    for size, mode, order in itertools.product(judge.SIZES, judge.MODES, ORDERS):
        sample = [v for v in detail if (v["size_B"], v["prompts"], v["order"]) == (size, mode, order)]
        assert len(sample) == 8 * 132
        sums = {k: sum(r[k] for r in sample)
                for k in ("Full_calls", "R_calls", "G_calls", "R_SQL_mismatch", "G_rows_mismatch")}
        assert sums["Full_calls"] == 8 * 1129 * (1 if mode == "single" else 2)
        assert all(0 <= v["G_calls"] <= v["R_calls"] <= v["Full_calls"] for v in sample)
        summary.append(dict(size_B=size, prompts=mode, order=order, checks_per_contract=len(sample), **sums))
    write(out / "paired-summary.csv", summary)
    n = len(detail)
    counts = [sum(r[k] for r in detail) for k in ("R_SQL_mismatch", "G_rows_mismatch")]
    report = dict(full_observations=n // 2, checks_per_contract=n,
                  R_SQL_mismatch=counts[0], G_rows_mismatch=counts[1])
    (out / "paired.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Same judgments in {n//2:,} Full observations. "
          f"SQL mismatches {counts[0]}/{n:,} for R, row mismatches {counts[1]}/{n:,} for G.")
    if n != 12672 or any(counts):
        raise ValueError("Inspect the saved paired checks")


if __name__ == "__main__":
    main()
