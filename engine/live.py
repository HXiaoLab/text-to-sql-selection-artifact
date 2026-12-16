"""Audit online choices, charged tails, timings and paired sensitivity estimates."""

import csv
import math
import os
import random
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
from statistics import fmean, median, stdev

from files import outfile
from possible import feasible
from replay import _edges as edges

ARMS = (
    "full",
    "source-R",
    "source-G",
    "cross-R",
    "cross-G",
    "loss-R",
    "loss-G",
    "cross_loss-R",
    "cross_loss-G",
)
WIDTH = 2
CLIENTS = 8


def trace(panel, repeat, rate):
    # Same order and normalized jitter as dec11-14b/measure.py.
    order = sorted(panel, key=lambda q: q.qid)
    rnd = random.Random(20261209 + repeat)
    rnd.shuffle(order)
    gaps = [rnd.uniform(0.5, 1.5) for _ in order[1:]]
    scale = ((len(order) - 1) / rate / sum(gaps)) if rate and gaps else 0
    position = 0.0
    rows = []
    for i, q in enumerate(order):
        if i:
            position += gaps[i - 1] * scale
        rows.append((q.qid, round(position * 1e9)))
    return rows


def quantile(values, q):
    s = sorted(values)
    at = q * (len(s) - 1)
    return s[math.floor(at)] + (s[math.ceil(at)] - s[math.floor(at)]) * (at % 1)


@lru_cache(maxsize=200_000)
def options(n, step, state):
    wins = [0] * n
    unread = []
    pairs = edges(n)
    for slot, candidate in enumerate(state):
        if candidate >= 0:
            wins[candidate] += 1
        else:
            unread.append(pairs[slot // step])
    return feasible(n, wins, unread)


# Measured original Full service loads. These absolute rates stay fixed.
RATES = {
    "7": {"dual": 6.37267671660876},
    "14": {"single": 4.684482972271701, "dual": 3.427217394028075},
    "32": {"dual": 1.5539960400128738},
}
LOADS = (("high", 1.0), ("mid", 2 / 3), ("low", 1 / 3))
SEED = 20261212


def tasks(model, smoke=False):
    """One complete, independently randomized 9x9 Latin square per stratum."""
    rng = random.Random(SEED + int(model))
    loads = LOADS if model == "14" and not smoke else LOADS[:1]
    groups, latin = [], {}
    for mode, rate in RATES[model].items():
        for level, factor in loads:
            g = (mode, level, rate * factor)
            groups.append(g)
            labels = rng.sample(ARMS, len(ARMS))
            rows = rng.sample(range(len(labels)), len(labels))
            cols = rng.sample(range(len(labels)), len(labels))
            latin[g] = [[labels[(i + j) % len(labels)] for j in cols] for i in rows]
    result = []
    for rep in range(1 if smoke else len(ARMS)):
        rng.shuffle(groups)
        for g in groups:
            mode, level, qps = g
            for pos, arm in enumerate(latin[g][rep], 1):
                name = f"{mode}-{level}-r{rep + 1:02}-{arm}"
                result.append(
                    dict(
                        name=name,
                        model=model,
                        mode=mode,
                        load=level,
                        qps=qps,
                        round=rep + 1,
                        arm=arm,
                        position=pos,
                        order=len(result) + 1,
                    )
                )
    return result


def check(test, why):
    if not test:
        raise ValueError("Service audit failed · " + why)


def _replay(q, row, mode, arm):
    """Reconstruct the scheduler from observed calls, including dual barriers.

    Enumerate candidate ranks first. This is independent of the pair priority
    key used by live_measure.choose(). Each paid prompt has a local index.
    """
    n, step = len(q.texts), 2 if mode == "dual" else 1
    state = [-1] * (step * len(q.pairs))
    slots = {(p["i"], p["j"]): k for k, p in enumerate(q.pairs)}
    losses = [0] * n
    calls, seen = row["calls"], row["seen"]
    check(len(set(seen)) == len(seen) and len(seen) % step == 0, "invalid observation order")
    check(len(calls) - len(seen) == row["outstanding"] and len(calls) % step == 0, "pending count")
    check(0 <= row["outstanding"] <= (0 if step == 2 else 1), "pending limit")
    sent = 0
    last = row["admitted_ns"]
    for k in range(0, len(seen) + 1, step):
        opts = options(n, step, tuple(state))
        stop = (
            k == len(state)
            if arm == "full"
            else (len({q.labels[i] for i in opts}) == 1 if arm.endswith("-G") else len(opts) == 1)
        )
        check(stop == (k == len(seen)), "unsafe or late stop")
        if stop:
            check(opts[0] == row["selected"] and list(opts) == row["possible"], "selection")
            check(sent == len(calls), "late dispatch")
            break
        while sent < len(calls) and calls[sent]["known"] == k:
            check(sent - k + step <= WIDTH, "width")
            ranks = sorted(range(n), key=lambda i: (losses[i] if "loss" in arm else 0, i))
            left = [
                (min(i, j), max(i, j))
                for i, j in combinations(ranks, 2)
                if (min(i, j), max(i, j)) in slots
            ]
            if arm.startswith("cross"):
                left.sort(key=lambda ij: q.labels[ij[0]] == q.labels[ij[1]])
            check(bool(left), "extra call")
            pair = slots.pop(left[0])
            for direction in range(step):
                ev = calls[sent]
                check(
                    ev["index"] == sent
                    and ev["pair"] == pair
                    and ev["reverse"] == direction
                    and ev["known"] == k,
                    "pair order",
                )
                check(last <= ev["submit_ns"] <= row["delivery_ns"], "dispatch time")
                sent += 1
        for idx in seen[k : k + step]:
            check(0 <= idx < sent, "not sent")
            event = calls[idx]
            check(last <= event["received_ns"] <= row["delivery_ns"], "received time")
            last = event["received_ns"]
            p = q.pairs[event["pair"]]
            v = event["winner"]
            losses[p["j"] if v == p["i"] else p["i"]] += 1
            state[event["pair"] * step + event["reverse"]] = v
    check(
        all(c["received_ns"] >= last for c in calls if c["index"] not in seen), "earlier response missed"
    )


def audit_block(raw, task, panel):
    check(raw["task"] == task, "task mismatch")
    qmap = {q.qid: q for q in panel}
    expected = dict(trace(panel, task["round"] + 1, task["qps"]))
    rows = []
    ticks = []
    for r in raw["rows"]:
        qid = r["qid"]
        q = qmap[qid]
        check(
            qid in expected and r["planned_ns"] == raw["start_ns"] + expected.pop(qid),
            "arrival or duplicate",
        )
        check(
            r["planned_ns"] - 1_000_000
            <= r["arrival_ns"]
            <= r["admitted_ns"]
            <= r["delivery_ns"]
            <= raw["drained_ns"],
            "clock order",
        )
        ticks.extend([(r["admitted_ns"], 1), (r["delivery_ns"], -1)])
        for c in r["calls"]:
            p = q.pairs[c["pair"]]
            a, b = (p["b"], p["a"]) if c["reverse"] else (p["a"], p["b"])
            check(
                c["label"] in ("A", "B") and c["winner"] == (a if c["label"] == "A" else b), "A/B label"
            )
            check(
                r["admitted_ns"] <= c["submit_ns"] <= c["received_ns"] <= raw["drained_ns"],
                "invalid call clock",
            )
        _replay(q, r, task["mode"], task["arm"])

        def ms(a, b):
            return (r[a + "_ns"] - r[b + "_ns"]) / 1e6

        rows.append(
            dict(
                qid=qid,
                db=q.db,
                selected=r["selected"],
                calls=len(r["calls"]),
                outstanding=r["outstanding"],
                latency_ms=ms("delivery", "planned"),
                dispatch_ms=ms("arrival", "planned"),
                wait_ms=ms("admitted", "arrival"),
                service_ms=ms("delivery", "admitted"),
            )
        )
    check(not expected, "missing list")
    active = 0
    for _, delta in sorted(ticks):
        active += delta
        check(0 <= active <= CLIENTS, "concurrency")
    return sorted(rows, key=lambda r: r["qid"])


# Baseline A minus alternative B. Positive differences mean B used less time.
CONTRASTS = (
    ("full", "source-R"),
    ("full", "source-G"),
    ("full", "loss-R"),
    ("full", "cross_loss-G"),
    ("source-R", "source-G"),
    ("cross-R", "cross-G"),
    ("loss-R", "loss-G"),
    ("cross_loss-R", "cross_loss-G"),
    ("source-R", "cross-R"),
    ("source-G", "cross-G"),
    ("loss-R", "cross_loss-R"),
    ("loss-G", "cross_loss-G"),
    ("source-R", "loss-R"),
    ("source-G", "loss-G"),
    ("cross-R", "cross_loss-R"),
    ("cross-G", "cross_loss-G"),
    ("cross-G", "loss-G"),
    ("loss-R", "cross_loss-G"),
)
N_BOOT = 10000


def _write(out, name, rows):
    tmp = out / (name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, out / name)


def stats(rows):
    t = [r["latency_ms"] for r in rows]
    return dict(
        mean_ms=fmean(t),
        p50_ms=quantile(t, 0.5),
        p95_ms=quantile(t, 0.95),
        p99_ms=quantile(t, 0.99),
        calls=sum(r["calls"] for r in rows),
        outstanding=sum(r["outstanding"] for r in rows),
        dispatch_ms=fmean(r["dispatch_ms"] for r in rows),
        wait_ms=fmean(r["wait_ms"] for r in rows),
        service_ms=fmean(r["service_ms"] for r in rows),
    )


@lru_cache(None)
def _draws(n):
    rng = random.Random(SEED)
    return [rng.choices(range(n), k=n) for _ in range(N_BOOT)]


def _interval(v):
    if len(v) < 2:
        return "", ""
    # Every formal database has 12 questions and every round has 132.
    vals = [sum(map(v.__getitem__, sample)) / len(v) for sample in _draws(len(v))]
    return quantile(vals, 0.025), quantile(vals, 0.975)


def _summary(rows, keys, db_values, smoke):
    diffs = [r["mean_diff_ms"] for r in rows]
    n = len(diffs)
    total = sum(diffs)
    omissions = [(total - d) / (n - 1) for d in diffs] if n > 1 else []
    rl, rh = _interval(diffs) if not smoke else ("", "")
    dl, dh = _interval([fmean(v) for _, v in sorted(db_values.items())]) if not smoke else ("", "")
    return dict(
        **keys,
        rounds=n,
        same_process_rounds=sum(r["same_process"] for r in rows),
        B_faster_rounds=sum(d > 0 for d in diffs),
        mean_diff_ms=fmean(diffs),
        pooled_saving_pct=100 * total / sum(r["A_ms"] for r in rows),
        median_diff_ms=median(diffs),
        round_sd_ms=stdev(diffs) if n > 1 else "",
        round_ci_low=rl,
        round_ci_high=rh,
        db_ci_low=dl,
        db_ci_high=dh,
        omit_round_min_ms=min(omissions, default=""),
        omit_round_max_ms=max(omissions, default=""),
        omit_round_sign_flip=any(v * total < 0 for v in omissions) if omissions else "",
        mean_calls_diff=fmean(r["calls_diff"] for r in rows),
        mean_wait_diff_ms=fmean(r["wait_diff_ms"] for r in rows),
        mean_service_diff_ms=fmean(r["service_diff_ms"] for r in rows),
    )


def reports(out, tasks, panel, read, smoke):
    """Pool only within model/mode/load. All contrasts retain the original pairing."""
    groups = defaultdict(list)
    for t in tasks:
        groups[t["mode"], t["load"]].append(t)
    qmap = {q.qid: q for q in panel}
    cells, queries, rounds, summaries, pooled = [], [], [], [], []
    launches = set()
    for (mode, level), jobs in groups.items():
        context = dict(model=jobs[0]["model"], mode=mode, load=level, qps=jobs[0]["qps"])
        index, byarm = {}, defaultdict(list)
        reps = sorted({j["round"] for j in jobs})
        for t in jobs:
            raw = read(t)
            launches.add(raw["session"])
            rows = audit_block(raw, t, panel)
            key = dict(
                **context,
                round=t["round"],
                arm=t["arm"],
                session=raw["session"],
                order=t["order"],
                position=t["position"],
            )
            cell = dict(
                **key,
                **stats(rows),
                failed=raw["failed"],
                start_ns=raw["start_ns"],
                drained_ns=raw["drained_ns"],
                qps_drained=len(rows) * 1e9 / (raw["drained_ns"] - raw["start_ns"]),
                questions=len(rows),
            )
            index[t["round"], t["arm"]] = (cell, rows)
            byarm[t["arm"]].extend(rows)
            cells.append(cell)
        for arm in ARMS:
            pooled.append(
                dict(
                    **context, arm=arm, rounds=len(reps), questions=len(byarm[arm]), **stats(byarm[arm])
                )
            )
        for (rep, arm), (cell, rows) in index.items():
            # The other Full block is an independent invocation. These differences
            # describe model drift. Certificate validity was checked separately.
            full = index[rep, "full"][1]
            for row, ref in zip(rows, full, strict=True):
                check(row["qid"] == ref["qid"], "Full pairing")
                labels = qmap[row["qid"]].labels
                queries.append(
                    dict(
                        **context,
                        round=rep,
                        arm=arm,
                        session=cell["session"],
                        **row,
                        full_selected=ref["selected"],
                        same_sql_as_live_full=row["selected"] == ref["selected"],
                        same_rows_as_live_full=labels[row["selected"]] == labels[ref["selected"]],
                    )
                )
        for a, b in CONTRASTS:
            keys = dict(**context, A=a, B=b)
            pair_rows = []
            db_values = defaultdict(list)
            for rep in reps:
                x, rx = index[rep, a]
                y, ry = index[rep, b]
                for u, v in zip(rx, ry, strict=True):
                    check(u["qid"] == v["qid"], "paired order")
                    db_values[u["db"]].append(u["latency_ms"] - v["latency_ms"])
                pair = dict(
                    **keys,
                    round=rep,
                    session_A=x["session"],
                    session_B=y["session"],
                    same_process=x["session"] == y["session"],
                    position_A=x["position"],
                    position_B=y["position"],
                    A_ms=x["mean_ms"],
                    B_ms=y["mean_ms"],
                    mean_diff_ms=x["mean_ms"] - y["mean_ms"],
                    p95_diff_ms=x["p95_ms"] - y["p95_ms"],
                    p99_diff_ms=x["p99_ms"] - y["p99_ms"],
                    calls_diff=x["calls"] - y["calls"],
                    dispatch_diff_ms=x["dispatch_ms"] - y["dispatch_ms"],
                    wait_diff_ms=x["wait_ms"] - y["wait_ms"],
                    service_diff_ms=x["service_ms"] - y["service_ms"],
                )
                pair_rows.append(pair)
                rounds.append(pair)
            summaries.append(_summary(pair_rows, keys, db_values, smoke))
    for table, rows in (
        ("cells.csv", cells),
        ("questions.csv", queries),
        ("rounds.csv", rounds),
        ("pooled.csv", pooled),
        ("paired.csv", summaries),
    ):
        _write(out, table, rows)
    summary = dict(
        model=tasks[0]["model"],
        smoke=smoke,
        blocks=len(cells),
        complete=True,
        sessions=len(launches),
        questions=len(panel),
        deliveries=len(queries),
        calls=sum(c["calls"] for c in cells),
        tails=sum(c["outstanding"] for c in cells),
        certificates_checked=len(queries),
        paired_contrasts=len(summaries),
        bootstrap_samples=0 if smoke else N_BOOT,
        seed=SEED,
        process_split_pairs=sum(not r["same_process"] for r in rounds),
    )
    outfile(out / "audit.json", summary)
    return summary


def unpack(z):
    rows = []
    for qid, planned, arrival, admitted, delivery, pick, possible, seen, outstanding, records in z[
        "rows"
    ]:
        calls = [
            dict(
                index=i,
                pair=pair,
                reverse=rev,
                known=k,
                label=label,
                winner=win,
                submit_ns=sent,
                received_ns=got,
            )
            for i, (pair, rev, k, label, win, sent, got) in enumerate(records)
        ]
        rows.append(
            dict(
                qid=qid,
                planned_ns=planned,
                arrival_ns=arrival,
                admitted_ns=admitted,
                delivery_ns=delivery,
                selected=pick,
                possible=possible,
                seen=seen,
                outstanding=outstanding,
                calls=calls,
            )
        )
    return {**z, "start_ns": 0, "rows": rows}


def audit(panel, root):
    from files import stream, writecsv

    retry, attempts, totals = set(), [], []
    for model in ("7", "14", "32"):
        out = root / ("live-q" + model)
        out.mkdir()
        jobs = tasks(model)
        archive = {}
        for job, z in zip(jobs, stream("live-q" + model), strict=True):
            del job["name"]
            assert job == z["task"] and z["failed"] >= 0
            attempts.append(dict(**job, session=z["session"], interrupted=z["failed"]))
            if z["failed"]:
                retry.add((int(model), job["mode"], job["load"], job["round"], job["arm"]))
            archive[job["order"]] = z
        totals.append(reports(out, jobs, panel, lambda t: unpack(archive.pop(t["order"])), False))
        assert not archive
        print("  " + model + "B live replay complete", flush=True)
    assert sum(z["interrupted"] for z in attempts) == 91 and len(retry) == 73
    assert [
        sum(z[k] for z in totals) for k in ("blocks", "sessions", "deliveries", "calls", "tails")
    ] == [648, 76, 85536, 839094, 18341]
    writecsv(root / "attempts.csv", attempts)
    return retry
