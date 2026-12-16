"""Audit online choices, charged tails, timings and paired sensitivity estimates."""
import csv
import os
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
import random
from statistics import fmean, median, stdev

from live_measure import ARMS, WIDTH, CLIENTS, options, trace, quantile
from server import outfile


def check(test, why):
    if not test:
        raise ValueError("时延记录核验失败 · " + why)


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
    check(len(set(seen)) == len(seen) and len(seen) % step == 0, "已读序列")
    check(len(calls)-len(seen) == row["outstanding"] and len(calls) % step == 0,
          "在途计数")
    check(0 <= row["outstanding"] <= (0 if step == 2 else 1), "尾部上限")
    sent = 0
    last = row["admitted_ns"]
    for k in range(0, len(seen)+1, step):
        opts = options(n, step, tuple(state))
        stop = k == len(state) if arm == "full" else (
            len({q.labels[i] for i in opts}) == 1 if arm.endswith("-G") else len(opts) == 1)
        check(stop == (k == len(seen)), "非最早合法停点")
        if stop:
            check(opts[0] == row["selected"] and list(opts) == row["possible"], "交付选择")
            check(sent == len(calls), "停点后仍派发")
            break
        while sent < len(calls) and calls[sent]["known"] == k:
            check(sent-k+step <= WIDTH, "在途宽度")
            ranks = sorted(range(n), key=lambda i: (losses[i] if "loss" in arm else 0, i))
            left = [(min(i,j), max(i,j)) for i,j in combinations(ranks,2)
                    if (min(i,j), max(i,j)) in slots]
            if arm.startswith("cross"):
                left.sort(key=lambda ij: q.labels[ij[0]] == q.labels[ij[1]])
            check(bool(left), "额外调用")
            pair = slots.pop(left[0])
            for direction in range(step):
                ev = calls[sent]
                check(ev["index"] == sent and ev["pair"] == pair and
                      ev["reverse"] == direction and ev["known"] == k, "调度顺序")
                check(last <= ev["submit_ns"] <= row["delivery_ns"], "派发时刻")
                sent += 1
        for idx in seen[k:k+step]:
            check(0 <= idx < sent, "观察了未派发的请求")
            event = calls[idx]
            check(last <= event["received_ns"] <= row["delivery_ns"], "观察时刻")
            last = event["received_ns"]
            p = q.pairs[event["pair"]]
            v = event["winner"]
            losses[p["j"] if v == p["i"] else p["i"]] += 1
            state[event["pair"]*step + event["reverse"]] = v
    check(all(c["received_ns"] >= last for c in calls if c["index"] not in seen),
          "跳过已先收到的判断")


def audit_block(raw, task, panel):
    check(raw["task"] == task, "方案不符")
    qmap = {q.qid:q for q in panel}
    expected = dict(trace(panel, task["round"]+1, task["qps"]))
    rows = []
    ticks = []
    for r in raw["rows"]:
        qid = r["qid"]
        q = qmap[qid]
        check(qid in expected and r["planned_ns"] == raw["start_ns"] + expected.pop(qid),
              "计划到达或重复题号")
        check(r["planned_ns"]-1_000_000 <= r["arrival_ns"] <= r["admitted_ns"] <=
              r["delivery_ns"] <= raw["drained_ns"], "时钟次序")
        ticks.extend([(r["admitted_ns"], 1), (r["delivery_ns"], -1)])
        for c in r["calls"]:
            p = q.pairs[c["pair"]]
            a, b = (p["b"],p["a"]) if c["reverse"] else (p["a"],p["b"])
            check(c["label"] in ("A","B") and c["winner"] == (a if c["label"] == "A" else b),
                  "方向标签不一致")
            check(c["prompt_tokens"] > 0 and c["completion_tokens"] == 1, "词元数量")
            check(c["submit_ns"] <= c["issue_ns"] <= c["http_start_ns"] <= c["http_done_ns"]
                  <= c["received_ns"] <= raw["drained_ns"], "调用时钟")
        _replay(q, r, task["mode"], task["arm"])
        def ms(a, b):
            return (r[a+"_ns"] - r[b+"_ns"]) / 1e6
        rows.append(dict(qid=qid, db=q.db, selected=r["selected"], calls=len(r["calls"]),
                         outstanding=r["outstanding"], latency_ms=ms("delivery","planned"),
                         dispatch_ms=ms("arrival","planned"), wait_ms=ms("admitted","arrival"),
                         service_ms=ms("delivery","admitted")))
    check(not expected, "题目缺失")
    active = 0
    for _, delta in sorted(ticks):
        active += delta
        check(0 <= active <= CLIENTS, "请求并发度")
    return sorted(rows, key=lambda r:r["qid"])


# Baseline A minus alternative B. Positive differences mean B used less time.
CONTRASTS = (
    ("full","source-R"), ("full","source-G"), ("full","loss-R"), ("full","cross_loss-G"),
    ("source-R","source-G"), ("cross-R","cross-G"), ("loss-R","loss-G"),
    ("cross_loss-R","cross_loss-G"), ("source-R","cross-R"), ("source-G","cross-G"),
    ("loss-R","cross_loss-R"), ("loss-G","cross_loss-G"), ("source-R","loss-R"),
    ("source-G","loss-G"), ("cross-R","cross_loss-R"), ("cross-G","cross_loss-G"),
    ("cross-G","loss-G"), ("loss-R","cross_loss-G"))
N_BOOT = 10000
SEED = 20261212


def _write(out, name, rows):
    tmp = out / (name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, out/name)


def stats(rows):
    t = [r["latency_ms"] for r in rows]
    return dict(mean_ms=fmean(t), p50_ms=quantile(t,.5), p95_ms=quantile(t,.95),
                p99_ms=quantile(t,.99), calls=sum(r["calls"] for r in rows),
                outstanding=sum(r["outstanding"] for r in rows),
                dispatch_ms=fmean(r["dispatch_ms"] for r in rows),
                wait_ms=fmean(r["wait_ms"] for r in rows),
                service_ms=fmean(r["service_ms"] for r in rows))


@lru_cache(None)
def _draws(n):
    rng = random.Random(SEED)
    return [rng.choices(range(n), k=n) for _ in range(N_BOOT)]


def _interval(v):
    if len(v) < 2:
        return "", ""
    # Every formal database has 12 questions and every round has 132.
    vals = [sum(map(v.__getitem__, sample))/len(v) for sample in _draws(len(v))]
    return quantile(vals, .025), quantile(vals, .975)


def _summary(rows, keys, db_values, smoke):
    diffs = [r["mean_diff_ms"] for r in rows]
    n = len(diffs)
    total = sum(diffs)
    omissions = [(total-d)/(n-1) for d in diffs] if n > 1 else []
    rl, rh = _interval(diffs) if not smoke else ("", "")
    dl, dh = _interval([fmean(v) for _, v in sorted(db_values.items())]) if not smoke else ("","")
    return dict(**keys, rounds=n, same_process_rounds=sum(r["same_process"] for r in rows),
                B_faster_rounds=sum(d>0 for d in diffs), mean_diff_ms=fmean(diffs),
                pooled_saving_pct=100*total/sum(r["A_ms"] for r in rows),
                median_diff_ms=median(diffs), round_sd_ms=stdev(diffs) if n>1 else "",
                round_ci_low=rl, round_ci_high=rh, db_ci_low=dl, db_ci_high=dh,
                omit_round_min_ms=min(omissions, default=""),
                omit_round_max_ms=max(omissions, default=""),
                omit_round_sign_flip=any(v*total < 0 for v in omissions) if omissions else "",
                mean_calls_diff=fmean(r["calls_diff"] for r in rows),
                mean_wait_diff_ms=fmean(r["wait_diff_ms"] for r in rows),
                mean_service_diff_ms=fmean(r["service_diff_ms"] for r in rows))


def reports(out, tasks, panel, read, smoke):
    """Pool only within model/mode/load. All contrasts retain the original pairing."""
    groups = defaultdict(list)
    for t in tasks:
        groups[t["mode"], t["load"]].append(t)
    qmap = {q.qid:q for q in panel}
    cells, queries, rounds, summaries, pooled, counters = [], [], [], [], [], []
    launches = set()
    for (mode, level), jobs in groups.items():
        context = dict(model=jobs[0]["model"], mode=mode, load=level, qps=jobs[0]["qps"])
        index, byarm = {}, defaultdict(list)
        reps = sorted({j["round"] for j in jobs})
        for t in jobs:
            raw = read(t)
            launches.add(raw["session"])
            rows = audit_block(raw,t,panel)
            key = dict(**context, round=t["round"], arm=t["arm"], session=raw["session"],
                       order=t["order"], position=t["position"])
            cell = dict(**key, **stats(rows), utc_start_ns=raw["utc_start_ns"],
                        start_ns=raw["start_ns"], drained_ns=raw["drained_ns"],
                        qps_drained=len(rows)*1e9/(raw["drained_ns"]-raw["start_ns"]),
                        questions=len(rows))
            for name in sorted(set(raw["counters_before"]) & set(raw["counters_after"])):
                x = raw["counters_before"][name]
                y = raw["counters_after"][name]
                counters.append(dict(**key, counter=name, before=x, after=y, delta=y-x))
            index[t["round"],t["arm"]] = (cell,rows)
            byarm[t["arm"]].extend(rows)
            cells.append(cell)
        for arm in ARMS:
            pooled.append(dict(**context, arm=arm, rounds=len(reps), questions=len(byarm[arm]),
                               **stats(byarm[arm])))
        for (rep,arm), (cell,rows) in index.items():
            # The other Full block is an independent invocation. These differences
            # describe model drift. Certificate validity was checked separately.
            full = index[rep,"full"][1]
            for row,ref in zip(rows,full,strict=True):
                check(row["qid"] == ref["qid"], "Full 配对题序")
                labels = qmap[row["qid"]].labels
                queries.append(dict(**context, round=rep, arm=arm, session=cell["session"], **row,
                                    full_selected=ref["selected"],
                                    same_sql_as_live_full=row["selected"] == ref["selected"],
                                    same_rows_as_live_full=labels[row["selected"]]==labels[ref["selected"]]))
        for a,b in CONTRASTS:
            keys = dict(**context, A=a, B=b)
            pair_rows = []
            db_values = defaultdict(list)
            for rep in reps:
                x,rx = index[rep,a]
                y,ry = index[rep,b]
                for u,v in zip(rx,ry,strict=True):
                    check(u["qid"] == v["qid"], "对照题序")
                    db_values[u["db"]].append(u["latency_ms"]-v["latency_ms"])
                pair = dict(**keys, round=rep, session_A=x["session"], session_B=y["session"],
                            same_process=x["session"]==y["session"], position_A=x["position"],
                            position_B=y["position"], A_ms=x["mean_ms"], B_ms=y["mean_ms"],
                            mean_diff_ms=x["mean_ms"]-y["mean_ms"],
                            p95_diff_ms=x["p95_ms"]-y["p95_ms"],
                            p99_diff_ms=x["p99_ms"]-y["p99_ms"], calls_diff=x["calls"]-y["calls"],
                            dispatch_diff_ms=x["dispatch_ms"]-y["dispatch_ms"],
                            wait_diff_ms=x["wait_ms"]-y["wait_ms"],
                            service_diff_ms=x["service_ms"]-y["service_ms"])
                pair_rows.append(pair)
                rounds.append(pair)
            summaries.append(_summary(pair_rows, keys, db_values, smoke))
    for table, rows in (("cells.csv",cells), ("questions.csv",queries), ("rounds.csv",rounds),
                        ("pooled.csv",pooled), ("paired.csv",summaries)):
        _write(out,table,rows)
    if counters:
        _write(out,"server-counters.csv",counters)
    summary = dict(model=tasks[0]["model"], smoke=smoke, blocks=len(cells), complete=True,
                   sessions=len(launches), questions=len(panel), deliveries=len(queries),
                   calls=sum(c["calls"] for c in cells), tails=sum(c["outstanding"] for c in cells),
                   certificates_checked=len(queries), paired_contrasts=len(summaries),
                   bootstrap_samples=0 if smoke else N_BOOT, seed=SEED,
                   process_split_pairs=sum(not r["same_process"] for r in rounds))
    outfile(out/"audit.json",summary)
    return summary
