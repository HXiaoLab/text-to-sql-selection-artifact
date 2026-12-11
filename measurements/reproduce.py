"""Recompute paired SQL execution costs, verifier costs, and group-score minima offline."""
import csv
import gzip
import json
import random
from collections import Counter, defaultdict
from itertools import combinations
from math import floor
from pathlib import Path

HERE = Path(__file__).resolve().parent
B = 10_000
SEED = 20261201


def records(name):
    with gzip.open(HERE / (name + ".csv.gz"), "rt", encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


def grouped(rows, *columns):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[c] for c in columns)].append(row)
    return groups


def quantile(numbers, p):
    ordered = sorted(numbers)
    pos = (len(ordered) - 1) * p
    lo = floor(pos)
    return ordered[lo] + (pos - lo) * (ordered[min(lo + 1, len(ordered) - 1)] - ordered[lo])


def ci(values):
    return [quantile(values, .025), quantile(values, .975)]


def add(rows, col):
    return sum(int(r[col]) for r in rows)


def paired(rows, unit):
    g, r = "g_" + unit, "r_" + unit
    left, right = add(rows, g), add(rows, r)
    return {"questions": len(rows), "G": left, "R": right, "R_more": sum(int(v[r]) > int(v[g]) for v in rows),
            "extra_per_100": 100 * (right - left) / len(rows)}


def vote_results():
    # Each byte is the multiplicity of one database in the original bootstrap sample.
    multiplicities = gzip.decompress((HERE / "vote_bootstrap.bin.gz").read_bytes())
    assert len(multiplicities) == B * 40
    output = {}
    for (size, cache, plan), rows in grouped(records("vote"), "size", "cache", "plan").items():
        assert len({r["question"] for r in rows}) == len(rows) == 2147
        cost = paired(rows, "x")
        cost.update(build_X=add(rows, "build_x"), same_answer=add(rows, "g_same_answer"),
                    same_text=add(rows, "g_same_text"), reproduced_source_text=add(rows, "author_match"))
        if cache == "cold" and plan == "freq":
            db = grouped(rows, "cluster")
            clusters = [db[(str(i),)] for i in range(1, 41)]
            sizes = [len(v) for v in clusters]
            excess = [add(v, "r_x") - add(v, "g_x") for v in clusters]
            bs = []
            for start in range(0, len(multiplicities), 40):
                weights = multiplicities[start:start+40]
                assert sum(weights) == 40
                bs.append(100 * sum(w*s for w, s in zip(weights, excess)) / sum(w*n for w, n in zip(weights, sizes)))
            cost["cluster95_extra_per_100"] = ci(bs)
            cost["hindsight_G_bounds"] = [add(rows, "g_lower"), add(rows, "g_shortest")]
            cost["hindsight_R"] = add(rows, "r_shortest")
            for feature in ("entry", "earlier"):
                cost[feature] = {label: paired(group, "x") for (label,), group in grouped(rows, feature).items()}
        output["/".join((size, cache, plan))] = cost
    return output


def score_interval(rows):
    clusters = list(grouped(rows, "cluster").values())
    items = [(len(v), add(v, "r_v") - add(v, "g_v")) for v in clusters]
    rng = random.Random(SEED)
    boot = []
    for _ in range(B):
        draw = rng.choices(items, k=len(items))
        boot.append(100 * sum(effect for _, effect in draw) / sum(n for n, _ in draw))
    return ci(boot)


def lever_results():
    result = {}
    for (mode, plan), rows in grouped(records("lever"), "score_key", "plan").items():
        account = paired(rows, "v")
        assert len({r["question"] for r in rows}) == len(rows) == 1032
        account.update(slots=add(rows, "slots"), cluster95_extra_per_100=score_interval(rows),
                       G_zero_only=sum(int(r["g_v"]) == 0 < int(r["r_v"]) for r in rows))
        result[mode + "/" + plan] = account
    return result


def minimum_group_scores(groups):
    active = [(int(g["mass"]), -int(g["first_slot"]), float(g["p_yes"]))
              for g in groups if int(g["mass"]) > 0 and g["p_yes"]]
    if len(active) < 2:
        return 0
    for n in range(len(active) + 1):
        for paid in combinations(range(len(active)), n):
            low = [(mass * (p if i in paid else 0), mass, tie) for i, (mass, tie, p) in enumerate(active)]
            high = [(mass * (p if i in paid else 1), mass, tie) for i, (mass, tie, p) in enumerate(active)]
            if any(all(i == j or lower > upper for j, upper in enumerate(high)) for i, lower in enumerate(low)):
                return n
    raise AssertionError("No complete winner")


def flash_results():
    costs = {}
    for key, rows in grouped(records("flash"), "panel", "key", "cache", "plan").items():
        charges = {col: add(rows, col) for col in ("g_x", "r_x", "g_v", "r_v")}
        charges["different_bills"] = sum((r["g_x"],r["g_v"]) != (r["r_x"],r["r_v"]) for r in rows)
        charges["questions"] = len(rows)
        if key[1] == "literal":
            charges["different_paths"] = sum(r["same_path"] == "0" for r in rows)
        costs["/".join(key)] = charges
    full = {}
    for (panel,), rows in grouped(records("flash_groups"), "panel").items():
        by_question = grouped(rows, "question")
        full[panel] = {"questions": len(by_question), "hot_min_V_either": sum(minimum_group_scores(g) for g in by_question.values()),
                       "cold_frontier_status": dict(Counter(g[0]["frontier"] for g in by_question.values()))}
    return {"bills": costs, "enumeration": full}


def external_results():
    results = {}
    for key, rows in grouped(records("external"), "panel", "key", "endpoint", "cache", "plan").items():
        cost = paired(rows, "x")
        cost["different_priority_order"] = add(rows, "orders_differ")
        cost["valid_native"] = add(rows, "native_valid")
        if rows[0]["strict_valid"] != "":
            cost["valid_strict"] = add(rows, "strict_valid")
        results["/".join(key)] = cost
    return results


def tableqa8_order_support():
    by_question = grouped(records("tableqa8_draws"), "question")
    flags = {k: [] for k in ("panel", "full_orders_differ", "at_least_one_valid_literal",
                             "at_least_two_valid_literals", "valid_relative_orders_differ")}
    for rows in by_question.values():
        rows.sort(key=lambda row: int(row["draw"]))
        assert [int(row["draw"]) for row in rows] == list(range(8))
        assert len({row["cluster"] for row in rows}) == 1
        cluster = rows[0]["cluster"]
        draws = [int(row["literal"]) for row in rows]
        source = list(dict.fromkeys(draws))
        weights = Counter(draws)
        frequency = sorted(source, key=weights.get, reverse=True)  # Stable for equal counts.
        valid = {int(row["literal"]) for row in rows if row["success"] == "1" and int(row["width"]) > 0}
        valid_source = [i for i in source if i in valid]
        valid_frequency = [i for i in frequency if i in valid]
        flags["panel"].append(cluster)
        for name, applies in (("full_orders_differ", source != frequency),
                              ("at_least_one_valid_literal", len(valid) >= 1),
                              ("at_least_two_valid_literals", len(valid) >= 2),
                              ("valid_relative_orders_differ", valid_source != valid_frequency)):
            if applies:
                flags[name].append(cluster)
    return {name: {"questions": len(clusters), "table_clusters": len(set(clusters))}
            for name, clusters in flags.items()}


if __name__ == "__main__":
    print(json.dumps({"omnisql_vote": vote_results(), "flash": flash_results(), "lever": lever_results(),
                      "external_vote": external_results(), "tableqa8_order_support": tableqa8_order_support()},
                     sort_keys=True, indent=2))
