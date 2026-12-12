"""Replay the 32B knockout from the same BIRD judgments as Copeland."""
import argparse
import gzip
from itertools import combinations
import json
from pathlib import Path


def knockout(pool):
    labels = pool["labels"]
    n = len(labels)
    # The first recorded prompt order supplies the winner of each unordered pair.
    wins = dict(zip(combinations(range(n), 2), pool["judgments"]["32"][0], strict=True))
    incumbent = 0
    stop = None
    for k in range(n):
        if stop is None and all(y == labels[incumbent] for y in labels[k+1:]):
            stop = k
            result = labels[incumbent]
        if k + 1 < n:
            match = incumbent, k + 1
            incumbent = wins[match]
            assert incumbent in match
    assert result == labels[incumbent]
    return n-1, stop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    dest = parser.parse_args().output
    if not __debug__:
        parser.error("Enable Python assertions.")
    with gzip.open(Path(__file__).resolve().parents[1]/"judges/pools.json.gz") as f:
        pools = json.load(f)
    costs = [knockout(p) for p in pools.values()]
    full = sum(n for n, _ in costs)
    g = sum(t for _, t in costs)
    entry = sum(n for n, t in costs if t == 0)
    assert (len(costs), full, g, entry) == (132, 473, 357, 80)
    row = dict(full=full, R=full, G=g, entry=entry, extra=full-g,
               affected=sum(t < n for n, t in costs), premium_pct=100*(full-g)/g)
    report = {"32B": {"canonical": {"bills": {"knockout-source": row}}}}
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    print("Verified the 32B knockout on 132 BIRD questions.")


if __name__ == "__main__":
    main()
