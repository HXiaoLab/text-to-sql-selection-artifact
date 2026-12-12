"""Replay fixed pair orders and a dual-prompt direct-credit variant on frozen BIRD lists."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "a100" / "judges"))
import paired_replay as paired
import replay as judge

DATABASES = range(11)
SEEDS = range(16)
BASE = ("source", "cross", "within", "reverse")
DRAWS = tuple(f"seed{s}" for s in SEEDS)


def verify_inputs(pools):
    """Reconstruct Mini-Dev success bits by first SQL occurrence, before any scheduling."""
    with gzip.open(ROOT / "schedules" / "bird-transfer.jsonl.gz") as stream:
        records = [r for r in map(json.loads, stream) if str(r["id"]) in pools]
    databases = sorted({r["db"] for r in records})
    assert len(records) == len(pools) == len({r["id"] for r in records}) == 132
    assert Counter(p["db"] for p in pools.values()) == {d: 12 for d in DATABASES}
    for record in records:
        p = pools[str(record["id"])]
        assert databases.index(record["db"]) == p["db"] and len(record["slots"]) == 5
        status, freq = {}, Counter()
        for slot in record["slots"]:
            key = slot["sha"]
            assert status.setdefault(key, slot["status"]) == slot["status"]
            freq[key] += 1
        assert p["freq"] == list(freq.values())
        assert p["success"] == [int(s == "ok") for s in status.values()]
        for group, ok in zip(p["labels"], p["success"], strict=True):
            assert ok or p["labels"].count(group) == 1
    assert sum(len(p["labels"]) for p in pools.values()) == 605
    assert sum(all(p["success"]) for p in pools.values()) == 60


def schedules(q, labels):
    """Return pair IDs in evaluation order, independent of model, judgments and contract."""
    pairs = judge.edges(len(labels), 1)
    source = tuple(range(len(pairs)))
    within = tuple(k for k, (i, j) in enumerate(pairs) if labels[i] == labels[j])
    cross = tuple(k for k in source if k not in within)
    result = dict(source=source, cross=cross + within, within=within + cross,
                  reverse=source[::-1])
    for seed in SEEDS:
        keys = [sha256(f"order-v1|{seed}|{int(q)}|{i}|{j}".encode("ascii")).digest()
                for i, j in pairs]
        result[f"seed{seed}"] = tuple(sorted(source, key=keys.__getitem__))
    assert all(sorted(order) == list(source) for order in result.values())
    return result, within


def first_stops(labels, width, votes, paid_order, credits):
    """Reveal one complete pair at a time. Credits replace both within-group wins at entry."""
    n = len(labels)
    state = [-1] * len(votes)
    for k in credits:
        i, j = judge.edges(n, 1)[k]
        assert width == 2 and labels[i] == labels[j]
        state[2*k:2*k+2] = [i, j]
    g = None
    for step in range(len(paid_order) + 1):
        possible = judge.options(n, width, tuple(state))
        if g is None and len({labels[i] for i in possible}) == 1:
            g = step * width, possible[0]
        if len(possible) == 1:
            return (step * width, possible[0]), g
        start = paid_order[step] * width
        assert state[start:start+width] == [-1] * width
        state[start:start+width] = votes[start:start+width]
    raise AssertionError("No terminal certificate")


def question_rows(q, pool, orders, within, mode, size):
    labels = pool["labels"]
    n = len(labels)
    width = 1 if mode == "single" else 2
    a, b = pool["judgments"][size]
    votes = a if width == 1 else [v for pair in zip(a, b, strict=True) for v in pair]
    pairs = judge.edges(n, width)
    assert all(v in edge for v, edge in zip(votes, pairs, strict=True))
    original = judge.champion(range(n), pairs, votes)
    for rule in (("original", "credit") if width == 2 else ("original",)):
        credits = within if rule == "credit" else ()
        # Compute each exhaustive winner independently of first_stops.
        wins = Counter(v for k, v in enumerate(votes) if k // width not in credits)
        for k in credits:
            wins.update(pairs[2*k])
        assert sum(wins.values()) == len(votes)
        winner = max(range(n), key=wins.__getitem__)  # first index on a tie
        if rule == "original":
            assert winner == original
        for name in (paired.ORDERS if rule == "credit" else orders):
            paid = tuple(k for k in orders[name] if k not in credits)
            (r, ri), (g, gi) = first_stops(labels, width, votes, paid, credits)
            full = width * len(paid)
            assert ri == winner and labels[gi] == labels[winner]
            assert 0 <= g <= r <= full and g % width == r % width == 0
            assert (g == 0) == (len(set(labels)) == 1)
            if rule == "credit":
                if name == "source":
                    reference = paid, r, ri, g, gi
                else:
                    assert reference == (paid, r, ri, g, gi)
            elif name in paired.ORDERS:
                assert (r, ri) == judge.prefix(labels, width, name + "-R", votes)
                assert (g, gi) == judge.prefix(labels, width, name + "-G", votes)
            yield dict(rule=rule, prompts=mode, size_B=size, order=name, question=q,
                       db=pool["db"], all_success=int(all(pool["success"])),
                       mixed=int(1 < len(set(labels)) < n), Full=full, R=r, G=g,
                       Full_choice=winner, R_choice=ri, G_choice=gi,
                       SQL_changes=int(winner != original),
                       group_changes=int(labels[winner] != labels[original]))


def totals(rows, **key):
    assert len(rows) == len({x["question"] for x in rows}) == 132
    gap = sum(x["R"] - x["G"] for x in rows)
    entry = sum(x["R"] for x in rows if x["G"] == 0)
    return dict(**key, questions=len(rows), Full=sum(x["Full"] for x in rows),
                R=sum(x["R"] for x in rows), G=sum(x["G"] for x in rows),
                gap=gap, entry=entry, after=gap-entry,
                SQL_changes=sum(x["SQL_changes"] for x in rows),
                group_changes=sum(x["group_changes"] for x in rows))


def random_summary(rows, **key):
    assert [x["order"] for x in rows] == list(DRAWS)
    summary = dict(**key, draws=len(rows))
    for contract in ("R", "G"):
        values = [x[contract] for x in rows]
        summary[contract + "_mean"] = sum(values) / len(values)
        summary[contract + "_min"] = min(values)
        summary[contract + "_max"] = max(values)
    return summary


def joint_counts(pairs, **key):
    def sign(delta):
        return "up" if delta > 0 else "down" if delta < 0 else "tie"
    counts = Counter((sign(b["R"] - a["R"]), sign(b["G"] - a["G"]))
                     for a, b in pairs if a["mixed"])
    assert sum(counts.values()) == 67
    return dict(**key, mixed=sum(counts.values()),
                **{r + "_" + g: counts[r, g]
                   for r, g in product(("up", "tie", "down"), repeat=2)})


def costs(pairs, **key):
    row = dict(**key, questions=len(pairs), mixed=sum(a["mixed"] for a, _ in pairs),
               Full=sum(a["Full"] for a, _ in pairs))
    for i, name in enumerate(paired.ORDERS):
        for c in paired.CONTRACTS:
            row[name + "_" + c] = sum(pair[i][c] for pair in pairs)
    for c in paired.CONTRACTS:
        row["delta_" + c] = row["cross_" + c] - row["source_" + c]
    return row


def slices(pairs, out, **key):
    for ok, name in ((1, "all_success"), (0, "has_failure")):
        subset = [(a, b) for a, b in pairs if a["all_success"] == ok]
        row = costs(subset, **key, slice=name)
        omissions = [costs([(a, b) for a, b in subset if a["db"] != db],
                           **key, slice=name, omitted_db=db) for db in DATABASES]
        for c in paired.CONTRACTS:
            changes = [x["delta_" + c] for x in omissions]
            row[c + "_min"], row[c + "_max"] = min(changes), max(changes)
        row["both"] = sum(x["delta_R"] > 0 and x["delta_G"] < 0 for x in omissions)
        assert sum(x["questions"] for x in omissions) == 10 * len(subset)
        out["slices"].append(row)
        out["omit-db"].extend(omissions)


def analyze():
    pools = judge.load("pools")
    verify_inputs(pools)
    orders = {q: schedules(q, pools[q]["labels"]) for q in sorted(pools, key=int)}
    # Compare against the original frozen replay. Its EX statistics are unused.
    reference, _ = judge.frozen(pools)
    out = {name: [] for name in ("questions", "totals", "random", "joint", "slices", "omit-db")}
    for mode, size in product(judge.MODES, judge.SIZES):
        key = dict(prompts=mode, size_B=size)
        groups = {("original", name): [] for name in (*BASE, *DRAWS)}
        if mode == "dual":
            groups.update({("credit", name): [] for name in paired.ORDERS})
        for q, (seq, within) in orders.items():
            for row in question_rows(q, pools[q], seq, within, mode, size):
                groups[row["rule"], row["order"]].append(row)
        draws = []
        ref = reference["judges"][size][mode]
        for (rule, name), rows in groups.items():
            total = totals(rows, rule=rule, **key, order=name)
            if rule == "original":
                assert total["Full"] == ref["full"]
                if name in paired.ORDERS:
                    same = ("R", "G", "entry", "after")
                    assert all(total[k] == ref[name][k] for k in same)
                    assert total["gap"] == ref[name]["delta"]
                if name in DRAWS:
                    draws.append(total)
            else:
                assert total["Full"] == ref["full"] - 2 * sum(len(w) for _, w in orders.values())
            out["questions"].extend(rows)
            out["totals"].append(total)
        out["random"].append(random_summary(draws, **key))
        pairs = list(zip(groups["original", "source"], groups["original", "cross"], strict=True))
        for a, b in pairs:
            assert a["question"] == b["question"] and a["Full_choice"] == b["Full_choice"]
            assert a["mixed"] or (a["R"], a["G"]) == (b["R"], b["G"])
        out["joint"].append(joint_counts(pairs, **key))
        slices(pairs, out, **key)
    assert len(out["questions"]) == 132 * (6 * 20 + 3 * 2)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled.")
    args.output.mkdir(parents=True, exist_ok=True)
    tables = analyze()
    paths = {k: args.output / ("orders-" + k + ".csv") for k in tables}
    for path in paths.values():
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    for k, path in paths.items():
        paired.write(path, tables[k])
    print(f"Verified {len(tables['questions']):,} paired first-stop decisions per contract.")


if __name__ == "__main__":
    main()
