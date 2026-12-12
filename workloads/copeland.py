"""Partition Copeland lists before replaying the frozen and served Full judgments."""
import argparse
from collections import Counter
import csv
from itertools import product
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "a100" / "judges"))
import paired_replay as paired
import replay as judge

CONFIGS = tuple(product(judge.MODES, judge.SIZES))
STRATA = ("single", "unanimous", "distinct", "mixed", "all")
ROUNDS = range(1, 9)
DATABASES = range(11)
COSTS = ("source_R", "source_G", "cross_R", "cross_G")


def structure(pool):
    labels = pool["labels"]
    m, g = len(labels), len(set(labels))
    assert 1 <= g <= m <= 5 and len(pool["freq"]) == m and sum(pool["freq"]) == 5
    for label, ok in zip(labels, pool["success"], strict=True):
        assert ok or labels.count(label) == 1
    stratum = ("single" if m == 1 else "unanimous" if g == 1 else
               "distinct" if g == m else "mixed")
    changed = judge.schedule(labels, 1, "source") != judge.schedule(labels, 1, "cross")
    assert changed == (judge.schedule(labels, 2, "source") != judge.schedule(labels, 2, "cross"))
    assert not changed or stratum == "mixed"
    return dict(db=pool["db"], m=m, g=g, stratum=stratum, changed_schedule=int(changed))


def read_index(path, *fields):
    result = {}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = tuple(row[k] for k in ("size_B", "prompts", *fields))
            assert key not in result, key
            result[key] = row
    return result


def verify(row, **expected):
    for k, v in expected.items():
        assert int(row[k]) == v, (k, row[k], v)


def question(pool, shape, width, votes, full, checks, *, size_B, prompts, round, question):
    labels = pool["labels"]
    assert len(votes) == width * len(labels) * (len(labels) - 1) // 2
    edges = judge.edges(len(labels), width)
    assert all(w in edge for edge, w in zip(edges, votes, strict=True))
    assert full == judge.champion(range(len(labels)), edges, votes)
    row = dict(size_B=size_B, prompts=prompts, round=round, question=question, **shape,
               Full=len(votes))
    for order in paired.ORDERS:
        stops = paired.check(labels, width, order, votes)
        r, ri = stops["R"]
        g, gi = stops["G"]
        assert ri == full and labels[gi] == labels[full]
        assert 0 <= g <= r <= len(votes) and g % width == r % width == 0
        assert (g == 0) == (shape["g"] == 1) and (r == 0) == (shape["m"] == 1)
        assert shape["g"] != shape["m"] or g == r
        if round:
            key = size_B, prompts, str(round), question, order
            verify(checks.pop(key), full_choice=full, R_choice=ri, G_choice=gi,
                   Full_calls=len(votes), R_calls=r, G_calls=g, R_SQL_mismatch=0,
                   G_rows_mismatch=0)
        row[order + "_R"], row[order + "_G"] = r, g
    for order in paired.ORDERS:
        row[order + "_gap"] = row[order + "_R"] - row[order + "_G"]
    for c in paired.CONTRACTS:
        delta = row["cross_" + c] - row["source_" + c]
        assert shape["changed_schedule"] or delta == 0
        row["delta_" + c] = delta
    return row


def counts(data, contract):
    values = [x["delta_" + contract] for x in data]
    return {contract + "_up": sum(v > 0 for v in values),
            contract + "_tie": values.count(0),
            contract + "_down": sum(v < 0 for v in values)}


def summarize(data, **key):
    row = dict(**key, questions=len(data))
    for k in ("changed_schedule", "Full", *COSTS, "source_gap", "cross_gap", "delta_R", "delta_G"):
        row[k] = sum(v[k] for v in data)
    for order in paired.ORDERS:
        row[order + "_strict"] = sum(v[order + "_gap"] > 0 for v in data)
        assert row[order + "_gap"] == row[order + "_R"] - row[order + "_G"]
    for c in paired.CONTRACTS:
        row.update(counts(data, c))
        assert row["delta_" + c] == row["cross_" + c] - row["source_" + c]
    for k in COSTS:
        row["Full_minus_" + k] = row["Full"] - row[k]
    return row


def signs(rows, **key):
    row = dict(**key, n=len(rows))
    for c in paired.CONTRACTS:
        values = [x["delta_" + c] for x in rows]
        row[c + "_min"], row[c + "_max"] = min(values), max(values)
        row.update(counts(rows, c))
    row["both"] = sum(x["delta_R"] > 0 and x["delta_G"] < 0 for x in rows)
    return row


def check_totals(ref, summary, frozen, rounds, lists):
    assert frozen["questions"] == 132 and frozen["Full"] == ref["full"]
    assert len(rounds) == 8 and all(x["Full"] == ref["full"] for x in rounds)
    for order in paired.ORDERS:
        r, g = order + "_R", order + "_G"
        gap = frozen[order + "_gap"]
        entry = sum(x[r] for x in lists if x[g] == 0)
        verify(ref[order], R=frozen[r], G=frozen[g], delta=gap, entry=entry, after=gap-entry,
               zero_G=sum(x[g] == 0 for x in lists), zero_R=sum(x[r] == 0 for x in lists))
        key = frozen["size_B"], frozen["prompts"], order
        verify(summary.pop(key), checks_per_contract=8 * 132,
               Full_calls=sum(x["Full"] for x in rounds),
               R_calls=sum(x[r] for x in rounds), G_calls=sum(x[g] for x in rounds),
               R_SQL_mismatch=0, G_rows_mismatch=0)


def analyze(results):
    pools = judge.load("pools")
    shapes = {q: structure(p) for q, p in pools.items()}
    assert Counter(p["db"] for p in shapes.values()) == {d: 12 for d in DATABASES}
    assert sum(p["m"] for p in shapes.values()) == 605
    blocks = {}
    for b in judge.load("service"):
        if b["arm"] == "full":
            key = b["mode"], b["model"], b["rep"]
            assert key not in blocks and set(b["rows"]) == set(pools)
            blocks[key] = b["rows"]
    assert set(blocks) == {(mode, size, r) for mode, size in CONFIGS for r in ROUNDS}
    ref = json.loads((results / "judges.json").read_text())["frozen"]["judges"]
    checks = read_index(results / "paired-checks.csv", "round", "question", "order")
    summary = read_index(results / "paired-summary.csv", "order")
    out = {k: [] for k in ("questions", "frozen", "rounds", "round-signs", "omit-db", "db-signs")}
    for mode, size in CONFIGS:
        width = 1 if mode == "single" else 2
        config = dict(size_B=size, prompts=mode)
        rows = []
        for q in sorted(pools, key=int):
            pool, shape = pools[q], shapes[q]
            m = shape["m"]
            a, b = pool["judgments"][size]
            votes = a if width == 1 else [w for pair in zip(a, b, strict=True) for w in pair]
            full = judge.champion(range(m), judge.edges(m, width), votes)
            rows.append(question(pool, shape, width, votes, full, checks, **config, round=0, question=q))
            for rep in ROUNDS:
                raw = blocks[mode, size, rep][q]
                assert raw[6] == full
                votes, winner = paired.vector(m, width, raw)
                rows.append(question(pool, shape, width, votes, winner, checks,
                                     **config, round=rep, question=q))
        out["questions"].extend(rows)
        for stratum in STRATA:
            key = dict(**config, stratum=stratum)
            sample = [x for x in rows if stratum == "all" or x["stratum"] == stratum]
            frozen = [x for x in sample if x["round"] == 0]
            total = summarize(frozen, **key)
            rounds = [summarize([x for x in sample if x["round"] == i], **key, round=i)
                      for i in ROUNDS]
            omissions = [summarize([x for x in frozen if x["db"] != d], **key, omitted_db=d)
                         for d in DATABASES]
            if stratum == "all":
                check_totals(ref[size][mode], summary, total, rounds, frozen)
                assert total["Full"] == 1129 * width
                assert all(x["questions"] == 120 for x in omissions)
            assert all(x["questions"] == len(frozen) for x in rounds)
            out["frozen"].append(total)
            out["rounds"].extend(rounds)
            out["round-signs"].append(signs(rounds, **key))
            out["omit-db"].extend(omissions)
            out["db-signs"].append(signs(omissions, **key))
    assert not checks and not summary and len(out["questions"]) == 132 * 6 * 9
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled.")
    tables = analyze(args.results / "a100")
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in tables.items():
        paired.write(args.output / ("copeland-" + name + ".csv"), data)
    print("Checked 792 frozen and 6,336 served Full vectors in both evaluation orders.")


if __name__ == "__main__":
    main()
