"""Recompute paired SQL execution costs, verifier costs, and service-time contrasts offline."""
import csv
import gzip
import json
import random
from collections import Counter, defaultdict
from itertools import combinations, islice
from math import floor
from operator import itemgetter
from pathlib import Path
from statistics import fmean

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


def mean_interval(values):
    rng = random.Random(SEED)
    return ci([fmean(rng.choices(values, k=len(values))) for _ in range(B)])


def verifier_clocks():
    lever = list(records("lever_clock"))
    timed = [r for r in lever if r["service"] != "reference"]
    qs = grouped(timed, "question")
    delta, by_path = [], defaultdict(list)
    for rows in qs.values():
        arms = grouped(rows, "service")
        diff = fmean(float(r["ms"]) for r in arms[("R",)]) - fmean(float(r["ms"]) for r in arms[("G",)])
        delta.append(diff)
        same = all(r["same_as_first_path"] == "1" for r in rows)
        by_path["same_path" if same else "different_path"].append(diff)
    lever_result = {"questions": len(qs), "timed_services": len(timed), "mean_R_minus_G_ms": fmean(delta),
                    "cluster95_ms": mean_interval(delta), "different_delivered_text": sum(
                        any(r["same_sql"] == "0" for r in group) for group in qs.values()),
                    "exhaustive_V": add([r for r in lever if r["service"] == "reference"], "v")}
    for (goal,), rows in grouped(timed, "service").items():
        lever_result[goal] = {"V": add(rows, "v"), "services": len(rows), "mean_ms": fmean(float(r["ms"]) for r in rows)}
    for name, values in by_path.items():
        lever_result[name] = {"questions": len(values), "mean_R_minus_G_ms": fmean(values)}
    flash = list(records("flash_clock"))
    timed = [r for r in flash if r["kind"] == "timed"]
    warm = [r for r in flash if r["kind"] == "warm_reference"]
    flash_result = {"services": len(timed), "X": add(timed, "x"), "V": add(timed, "v"),
                    "warm_services": len(warm), "warm_X": add(warm, "x"), "warm_V": add(warm, "v")}
    for (target,), rows in grouped(timed, "target").items():
        deltas = []
        for _, group in sorted(grouped(rows, "cluster").items(), key=lambda item: int(item[0][0])):
            freq = fmean(float(r["ms"]) for r in group if r["plan"] == "mass")
            source = fmean(float(r["ms"]) for r in group if r["plan"] == "source")
            deltas.append(freq - source)
        flash_result[target] = {"mean_frequency_minus_source_ms": fmean(deltas), "cluster95_ms": mean_interval(deltas)}
    return {"LEVER": lever_result, "Flash": flash_result}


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


def uniform_cluster_indices(n):
    """NumPy-compatible PCG64 (20261201), bounded unsigned 32-bit integers, low word first."""
    state = 41750888793400594321129917388235538092
    increment = 332893962180010647281086548980830151785
    mask = (1 << 64) - 1
    state_mask = (1 << 128) - 1
    mask32 = (1 << 32) - 1
    cutoff = (1 << 32) % n
    while True:
        state = (state * 47026247687942121848144207491837523525 + increment) & state_mask
        high = state >> 64
        mix = high ^ (state & mask)
        rot = high >> 58
        word = (mix >> rot) | ((mix << (-rot & 63)) & mask)
        for half in (word & mask32, word >> 32):
            product = n * half
            if (product & mask32) >= cutoff:
                yield product >> 32


def external_clocks():
    report = {}
    for (panel,), rows in grouped(records("external_clock"), "panel").items():
        per_family = defaultdict(lambda: defaultdict(list))
        checks, all_times, noises = Counter(), defaultdict(list), defaultdict(list)
        for r in rows:
            cell = r["cache"] + "/" + r["target"]
            values = [float(r["ms" + str(i)]) for i in range(1, 11)]
            checks["crossover"] += 8
            checks["repeats"] += 2
            noises[cell].append(abs(values[9] - values[8]))
            times = {}
            for method in ("f", "s"):
                times[method] = [v for m, v in zip(r["order"][:8], values[:8]) if m == method]
                assert len(times[method]) == 4
                all_times[cell, method].extend(times[method])
            per_family[cell][int(r["cluster"])].append(fmean(times["f"]) - fmean(times["s"]))
        cells = list(per_family)
        ids = sorted(per_family[cells[0]])
        effects = {c: [fmean(per_family[c][i]) for i in ids] for c in cells}
        n = len(ids)
        draws = uniform_cluster_indices(n)
        bootstrap = {c: [] for c in cells}
        for _ in range(B):
            take = itemgetter(*islice(draws, n))
            for cell in cells:
                bootstrap[cell].append(sum(take(effects[cell])) / n)
        out = {}
        for c in cells:
            out[c] = {"freq_minus_source_ms": fmean(effects[c]), "cluster95_ms": ci(bootstrap[c]),
                      "noise_abs_p95": quantile(noises[c], .95)}
            for method in ("f", "s"):
                v = all_times[c, method]
                out[c][method + "_p50_p95_ms"] = [quantile(v, .5), quantile(v, .95)]
        reversals = {}
        for cache in ("cold", "first", "all"):
            g, r = (out[cache + "/" + t]["cluster95_ms"] for t in ("G", "R"))
            reversals[cache] = (g[0] > 0 and r[1] < 0) or (r[0] > 0 and g[1] < 0)
        report[panel] = {"questions": len({r["question"] for r in rows}), "clusters": n,
                         "services": dict(checks), "supported_reversal": reversals, "contrasts": out}
    return report


if __name__ == "__main__":
    print(json.dumps({"omnisql_vote": vote_results(), "flash": flash_results(), "lever": lever_results(),
                      "verifier_clocks": verifier_clocks(), "external_vote": external_results(),
                      "tableqa8_order_support": tableqa8_order_support(), "external_clocks": external_clocks()}, sort_keys=True, indent=2))
