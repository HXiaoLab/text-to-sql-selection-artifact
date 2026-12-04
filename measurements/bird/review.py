"""Replay BIRD-132 service purchases and pairwise tournaments using recorded numerical evidence."""
import argparse
import csv
import gzip
import json
import struct
from collections import Counter, defaultdict
from functools import cache
from itertools import combinations
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
ENGINES = ("pg", "duck")
ORDERS = (("koth", "source"), ("koth", "frequency"),
          ("copeland", "source"), ("copeland", "cross_first"))


def load_json_lines(name):
    with gzip.open(HERE / name, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def write_csv(path, records):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def quantile(values, fraction):
    series = sorted(values)
    at = (len(series) - 1) * fraction
    lo = int(at)
    return series[lo] + (at - lo) * (series[min(lo + 1, len(series) - 1)] - series[lo])


def bootstrap_indices():
    raw = gzip.decompress((HERE / "bootstrap.bin.gz").read_bytes())
    assert len(raw) == 10_000 * 11 and max(raw) == 10
    return [raw[i:i + 11] for i in range(0, len(raw), 11)]


def interval(effects, draws):
    # Exactly 12 arrivals per DB. The pooled per-question mean is DB-balanced.
    assert set(effects) == set(range(11)) and all(len(v) == 12 for v in effects.values())
    means = [fmean(effects[i]) for i in range(11)]
    samples = [fmean(means[i] for i in block) for block in draws]
    return quantile(samples, .025), quantile(samples, .975)


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def native_path(visit, pool):
    """Repeat each stopping decision with only the scores and labels purchased so far."""
    items = pool["candidates"]
    arm, engine = visit["arm"], visit["engine"]
    order = sorted(range(len(items)), key=lambda i: (-items[i]["prior"], i))
    score_keys, read_keys = [], []
    seen_scores, seen_labels = {}, {}

    def read(indices):
        for i in indices:
            event = visit["reads"][len(read_keys)]
            assert event["candidate"] == i and i not in seen_labels
            assert bool(event["ok"]) == items[i][engine + "_ok"]
            assert event["paid"] or not event["sql_ns"]
            read_keys.append(i)
            if event["ok"]:
                seen_labels[i] = ("rows", items[i][engine])
            else:
                seen_labels[i] = ("text", i)

    if arm == "U":
        read(range(len(items)))

    def common_result(viable):
        return len({seen_labels.get(i, ("text", i)) for i in viable}) == 1

    while True:
        best = max(seen_scores, key=lambda i: (seen_scores[i], -i), default=None)
        floor = (-float("inf"), 0) if best is None else (seen_scores[best], -best)
        viable = [i for i, s in enumerate(items) if i not in seen_scores and (s["prior"], -i) > floor]
        if best is not None:
            viable.append(best)
        viable.sort()
        if common_result(viable):
            break
        if arm == "S":
            missing = [i for i in viable if i not in seen_labels]
            existing = {seen_labels[i] for i in viable if i in seen_labels}
            previews = {items[i]["preview"] for i in viable}
            if (0 < len(missing) <= 2 - len(read_keys) and len(previews) == 1 and None not in previews
                    and len(existing) <= 1 and all(k[0] == "rows" for k in existing)
                    and all(not items[i]["guarded"] for i in missing)):
                read(missing)
                if common_result(viable):
                    break
        i = next(i for i in order if i not in seen_scores)
        event = visit["scores"][len(score_keys)]
        assert event["candidate"] == i and event["logp"] == items[i]["logp"] <= 0
        score_keys.append(i)
        seen_scores[i] = f32(items[i]["prior"] + event["logp"])

    chosen = min(viable)
    oracle = max(range(len(items)), key=lambda i: (f32(items[i]["prior"] + items[i]["logp"]), -i))
    exact = chosen == oracle
    assert len(read_keys) == len(visit["reads"]) and len(score_keys) == len(visit["scores"])
    assert visit["selected"] == chosen and items[chosen][engine] == items[oracle][engine]
    assert exact or arm != "R"
    return oracle, exact


def native(pools, draws, output):
    visits = load_json_lines("visits.jsonl.gz")
    visits_by_arm = defaultdict(list)
    slow_reads = defaultdict(list)
    requests = []
    for v in visits:
        e, db, q, arm = (v[k] for k in ("engine", "db", "question", "arm"))
        oracle, exact = native_path(v, pools[db, q])
        reads, scores = v["reads"], v["scores"]
        row = dict(engine=e, db=db, question=q, rep=v["rep"], arm=arm, selected=v["selected"],
                   oracle=oracle, exact=int(exact), wall_ms=v["wall_ns"] / 1e6,
                   executions=sum(x["paid"] for x in reads), scores=len(scores),
                   acquisition_ms=sum(x["wall_ns"] for x in reads) / 1e6,
                   sql_fetch_ms=sum(x["sql_ns"] for x in reads) / 1e6,
                   hash_ms=sum(x["hash_ns"] for x in reads) / 1e6,
                   score_ms=sum(x["wall_ns"] for x in scores) / 1e6,
                   forward_ms=sum(x["forward_ns"] for x in scores) / 1e6)
        requests.append(row)
        visits_by_arm[e, arm].append(row)
        if arm == "U":
            for x in reads:
                if x["paid"]:
                    slow_reads[e, db, q, x["candidate"]].append(x)
    cells, prices, slow = [], [], []
    for engine in ENGINES:
        by_question = defaultdict(dict)
        arm_totals = {}
        for arm in ("R", "S", "U"):
            group = visits_by_arm[engine, arm]
            assert {(r["db"], r["question"], r["rep"]) for r in group} == {
                (*key, rep) for key in pools for rep in (0, 1)} and len(group) == 264
            for r in group:
                by_question[r["db"], r["question"]][r["rep"], arm] = r["wall_ms"]
            walls = [r["wall_ms"] for r in group]
            billing = {k: sum(r[k] for r in group) for k in (
                "scores", "executions", "acquisition_ms", "sql_fetch_ms", "hash_ms", "score_ms", "forward_ms")}
            arm_totals[arm] = billing
            cells.append(dict(engine=engine, arm=arm, services=len(group), exact_text=sum(r["exact"] for r in group),
                              certified_result=len(group), mean_ms=fmean(walls), p50_ms=quantile(walls, .50),
                              p95_ms=quantile(walls, .95), p99_ms=quantile(walls, .99), **billing))
        effects = defaultdict(list)
        for (db, _), r in by_question.items():
            effects[db].append(fmean(r[i, "U"] - r[i, "S"] for i in (0, 1)))
        lo, hi = interval(effects, draws)
        r, s, u = (arm_totals[a] for a in ("R", "S", "U"))
        saved = s["scores"] - u["scores"]
        extra = u["acquisition_ms"] - s["acquisition_ms"]
        prices.append(dict(engine=engine, U_minus_S_ms=fmean(v for group in effects.values() for v in group),
                           lo95=lo, hi95=hi, extra_executions=u["executions"] - s["executions"],
                           score_calls_saved=saved, extra_acquisition_ms=extra,
                           acquisition_ms_per_score_saved=extra / saved, c_X_ms=u["acquisition_ms"] / u["executions"],
                           c_V_ms=r["score_ms"] / r["scores"]))
        for (e, db, q, candidate), events in sorted(slow_reads.items()):
            if e != engine:
                continue
            assert len(events) == 2
            if all(x["ok"] for x in events):
                slow.append(dict(engine=e, db=db, question=q, candidate=candidate,
                                 rep0_sql_fetch_ms=events[0]["sql_ns"] / 1e6, rep1_sql_fetch_ms=events[1]["sql_ns"] / 1e6,
                                 mean_sql_fetch_ms=fmean(x["sql_ns"] for x in events) / 1e6))
    write_csv(output / "native_requests.csv", requests)
    write_csv(output / "native_cells.csv", cells)
    write_csv(output / "native_prices.csv", prices)
    write_csv(output / "native_successful_reads.csv", slow)
    return {"visits": len(visits), "scores": sum(s["scores"] for s in cells),
            "successful_native_reads": {engine: {
                "two_pass_literals": sum(s["engine"] == engine for s in slow),
                "over20ms": sum(s["engine"] == engine and s["mean_sql_fetch_ms"] > 20 for s in slow),
                "over100ms": sum(s["engine"] == engine and s["mean_sql_fetch_ms"] > 100 for s in slow)}
                for engine in ENGINES}}


@cache
def copeland_champions(n, state):
    """All attainable winners after orienting the remaining edges. State is in source-pair order."""
    if 0 in state:
        i = state.index(0)
        return (copeland_champions(n, state[:i] + (1,) + state[i + 1:]) |
                copeland_champions(n, state[:i] + (-1,) + state[i + 1:]))
    wins = [0] * n
    for (i, j), sign in zip(combinations(range(n), 2), state, strict=True):
        wins[i if sign == 1 else j] += 1
    return frozenset((wins.index(max(wins)),))


def tournament(pool, matrix, engine, mode, order, representatives):
    labels = [s[engine] for s in pool["candidates"]]
    ids = [i for i in range(len(labels)) if not representatives or labels[i] == i]
    path = []
    stops = {}

    def certify(viable):
        if "G" not in stops and len({labels[i] for i in viable}) == 1:
            stops["G"] = (len(path), min(viable))
        if "R" not in stops and len(viable) == 1:
            stops["R"] = (len(path), min(viable))

    def play(i, j):
        pair = tuple(sorted((i, j)))
        path.append(pair)
        return matrix[pair]["winner"]

    if mode == "koth":
        chain = sorted(ids, key=lambda i: -pool["draws"].count(i)) if order == "frequency" else ids
        champion = chain[0]
        for k in range(len(chain)):
            if k:
                champion = play(champion, chain[k])
            certify([champion, *chain[k + 1:]])
    else:
        pairs = list(combinations(ids, 2))
        schedule = sorted(pairs, key=lambda p: labels[p[0]] == labels[p[1]]) if order == "cross_first" else pairs
        state = [0] * len(pairs)
        wins = Counter()
        certify(ids)
        for i, j in schedule:
            winner = play(i, j)
            wins[winner] += 1
            state[pairs.index((i, j))] = 1 if winner == i else -1
            certify([ids[k] for k in copeland_champions(len(ids), tuple(state))])
        champion = max(ids, key=lambda i: (wins[i], -i))
    r, g = stops["R"], stops["G"]
    assert r[1] == champion and labels[g[1]] == labels[champion] and g[0] <= r[0]
    assert not representatives or r == g
    clocks = [matrix[p]["wall_ns"] for p in path]
    return dict(oracle=champion, G_chosen=g[1], R_chosen=r[1], G=g[0], R=r[0],
                G_ns=sum(clocks[:g[0]]), R_ns=sum(clocks[:r[0]]))


def pairwise(pools, draws, output):
    matrix = defaultdict(dict)
    position = Counter()
    with gzip.open(HERE / "pairs.csv.gz", "rt", newline="") as stream:
        for row in csv.DictReader(stream):
            r = {k: int(v) for k, v in row.items()}
            edge = r["i"], r["j"]
            calls = matrix[r["db"], r["question"]]
            assert edge not in calls and r["i"] < r["j"] and r["winner"] in edge and r["a"] in edge
            assert r["wall_ns"] > 0
            calls[edge] = r
            position["A" if r["a"] == r["winner"] else "B"] += 1
    cycles = triples = 0
    groups = defaultdict(list)
    paths = []
    for (db, q), pool in sorted(pools.items()):
        calls = matrix[db, q]
        texts = range(len(pool["candidates"]))
        assert set(calls) == set(combinations(texts, 2))
        for tri in combinations(texts, 3):
            triples += 1
            cycles += len({calls[p]["winner"] for p in combinations(tri, 2)}) == 3
        for engine in ("sqlite", *ENGINES):
            for mode, order in ORDERS:
                for reps in (False, True):
                    row = tournament(pool, calls, engine, mode, order, reps)
                    key = engine, mode, order, int(reps)
                    groups[key].append((db, row))
                    paths.append(dict(db=db, question=q, result_interface=engine, tournament=mode, order=order,
                                      one_representative_per_group=int(reps), **row))
    totals = []
    for (engine, mode, order, reps), group in sorted(groups.items()):
        counts, times = defaultdict(list), defaultdict(list)
        for db, x in group:
            counts[db].append(100 * (x["R"] - x["G"]))
            times[db].append((x["R_ns"] - x["G_ns"]) / 1e6)
        lo, hi = interval(counts, draws)
        lot, hit = interval(times, draws)
        g = sum(x["G"] for _, x in group)
        r = sum(x["R"] for _, x in group)
        totals.append(dict(result_interface=engine, tournament=mode, order=order, one_representative_per_group=reps,
                           questions=len(group), G_comparisons=g, R_comparisons=r, R_minus_G=r-g,
                           affected_questions=sum(x["R"] != x["G"] for _, x in group),
                           saved_calls_per_100=100 * (r-g) / len(group), lo95=lo, hi95=hi,
                           mean_saved_replayed_ms=fmean(v for values in times.values() for v in values),
                           lo95_ms=lot, hi95_ms=hit))
    write_csv(output / "pairwise_paths.csv", paths)
    write_csv(output / "pairwise_results.csv", totals)
    clocks = [r["wall_ns"] / 1e6 for calls in matrix.values() for r in calls.values()]
    return dict(paid_pairs=len(clocks), A=position["A"], B=position["B"], eligible_triples=triples,
                preference_cycles=cycles, paired_paths=len(paths), mean_singleton_ms=fmean(clocks),
                p50_singleton_ms=quantile(clocks, .50), p95_singleton_ms=quantile(clocks, .95))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Directory for reconstructed tables")
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=True)
    rows = load_json_lines("pools.jsonl.gz")
    pools = {(p["db"], p["question"]): p for p in rows}
    assert len(rows) == len(pools) == 132 and set(Counter(p["db"] for p in rows).values()) == {12}
    assert all(len(p["draws"]) == 5 for p in rows)
    bootstrap = bootstrap_indices()
    result = dict(questions=len(rows), databases=len({p["db"] for p in rows}),
                  draws=sum(len(p["draws"]) for p in rows), distinct_texts=sum(len(p["candidates"]) for p in rows),
                  native=native(pools, bootstrap, out), pairwise=pairwise(pools, bootstrap, out))
    summary = json.dumps(result, indent=2) + "\n"
    (out / "summary.json").write_text(summary, encoding="utf-8")
    print(summary, end="")


if __name__ == "__main__":
    main()
