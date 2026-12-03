"""Exploratory paired database bootstrap with a fresh fit in each leave-database-out fold."""
import csv
import json
import random
from collections import Counter
import os
from pathlib import Path

HERE = Path(os.environ["SQL_IDENTITY_OUTPUT"])
DRAWS = 10000
SEED = 20261203


def quantile(vals, p):
    x = (len(vals) - 1) * p
    i = int(x)
    return vals[i] + (x - i) * (vals[min(i+1, len(vals)-1)] - vals[i])


def marginal(db_ids, n, by_db, nrules):
    multiplicities = Counter(db_ids)
    if len(multiplicities) < 2:
        return None
    train_all = [[sum(w * by_db[d][r][c] for d, w in multiplicities.items())
                  for c in range(2)] for r in range(nrules)]
    calls_saved = 0
    for d, w in multiplicities.items():
        # Remove all copies of the test database, even when sampled more than once.
        train = [[train_all[r][c] - w * by_db[d][r][c] for c in range(2)] for r in range(nrules)]
        g = min(range(nrules), key=lambda r: train[r][0])
        t = min(range(nrules), key=lambda r: train[r][1])
        common = min(range(nrules), key=lambda r: sum(train[r]))
        calls_saved += w * (sum(by_db[d][common]) - by_db[d][g][0] - by_db[d][t][1])
    return 100 * calls_saved / (2 * sum(w * n[d] for d, w in multiplicities.items()))


def main():
    results = json.loads((HERE / "results.json").read_text())
    rules = results["rules"]
    n = Counter()
    by_db = {}
    with (HERE / "questions.csv").open() as f:
        for row in csv.DictReader(f):
            d = int(row["database"])
            n[d] += 1
            if d not in by_db:
                by_db[d] = [[0, 0] for _ in rules]
            for r, rule in enumerate(rules):
                for c, contract in enumerate(("G", "R")):
                    by_db[d][r][c] += int(row[f"{rule}/{contract}"])
    dbs = sorted(n)
    empirical = marginal(dbs, n, by_db, len(rules))
    mix = results["fold_totals"]["equal_mix_calls"]
    assert empirical == 100 * (mix["common"] - mix["specialists"]) / (2 * sum(n.values()))
    rng = random.Random(SEED)
    values = []
    while len(values) < DRAWS:
        x = marginal([rng.choice(dbs) for _ in dbs], n, by_db, len(rules))
        if x is not None:
            values.append(x)
    values.sort()
    output = dict(seed=SEED, draws=DRAWS, bootstrap_unit="database",
                  unit="common minus specialists, verifier calls per 100 equal-mix requests",
                  refit="remove all copies of each test database, select on remaining weighted database counts",
                  point=empirical, percentile_95=[quantile(values,p) for p in (.025,.975)],
                  below_zero=sum(v < 0 for v in values), equal_zero=values.count(0))
    (HERE / "uncertainty.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps(output))


if __name__ == "__main__":
    main()
