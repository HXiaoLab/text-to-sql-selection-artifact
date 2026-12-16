"""Randomized, position-balanced A100 sweep with per-block resume."""
import asyncio
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import re
from statistics import fmean
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from panel import load_panel, smoke_panel, compact, digest
from server import sha_file, outfile
from live_measure import ARMS, CLIENTS, WIDTH, block, quantile
from live_report import audit_block, reports

# Measured original Full service loads. These absolute rates stay fixed.
RATES = {"7": {"dual": 6.37267671660876},
         "14": {"single": 4.684482972271701, "dual": 3.427217394028075},
         "32": {"dual": 1.5539960400128738}}
LOADS = (("high", 1.0), ("mid", 2/3), ("low", 1/3))
SEED = 20261212
BASE = Path(__file__).resolve().parent
VERSION = "judge-sweep-1"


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
            latin[g] = [[labels[(i+j) % len(labels)] for j in cols] for i in rows]
    result = []
    for rep in range(1 if smoke else len(ARMS)):
        rng.shuffle(groups)
        for g in groups:
            mode, level, qps = g
            for pos, arm in enumerate(latin[g][rep], 1):
                name = f"{mode}-{level}-r{rep+1:02}-{arm}"
                result.append(dict(name=name, model=model, mode=mode, load=level,
                                   qps=qps, round=rep+1, arm=arm, position=pos,
                                   order=len(result)+1))
    return result


def _plan(model, smoke):
    files = ("live.py", "live_measure.py", "live_report.py", "possible.py",
             "server.py", "panel.py", "panel.json.gz")
    return dict(version=VERSION, model=model, smoke=smoke, clients=CLIENTS,
                width=WIDTH, seed=SEED, tasks=tasks(model, smoke),
                code_inputs={k: sha_file(BASE / k) for k in files})


def _check_plan(out, model, smoke, create=False):
    path = out / "plan.json"
    plan = _plan(model, smoke)
    if path.exists():
        if json.loads(path.read_bytes()) != plan:
            raise ValueError("时延方案、模型、代码或输入发生变化，请另用空目录")
    elif not create or (out / "cells").exists():
        raise ValueError("时延计划文件缺失")
    else:
        outfile(path, plan)
    return plan["tasks"]


def _paths(out, task):
    folder = out / "cells"
    name = task["name"]
    return folder / (name + ".json.gz"), folder / (name + ".done.json")


def _valid(out, task, must=False):
    data, marker = _paths(out, task)
    if not marker.is_file():
        if must:
            raise ValueError("缺少已完成的时延区块 " + task["name"])
        return False
    stamp = json.loads(marker.read_bytes())
    if (stamp["name"] != task["name"] or data.is_symlink() or not data.is_file()
            or sha_file(data) != stamp["sha256"]):
        raise ValueError("时延区块损坏 " + task["name"])
    return True


def progress(out, model, smoke=False):
    plan = tasks(model, smoke)
    return sum(_valid(Path(out), task) for task in plan), len(plan)


def _commit(out, task, raw):
    data, marker = _paths(out, task)
    data.parent.mkdir(parents=True, exist_ok=True)
    buf = gzip.compress(compact(raw).encode(), compresslevel=2, mtime=0)
    staging = data.with_suffix(".tmp-" + uuid4().hex)
    with staging.open("xb") as fp:
        fp.write(buf)
        fp.flush()
        os.fsync(fp.fileno())
    os.replace(staging, data)
    outfile(marker, dict(name=task["name"], sha256=hashlib.sha256(buf).hexdigest()))


def _read(out, task):
    _valid(out, task, must=True)
    data, _ = _paths(out, task)
    return json.loads(gzip.decompress(data.read_bytes()))


def _panel(smoke):
    all_questions = load_panel()
    return smoke_panel(all_questions) if smoke else all_questions


def verify(out, model, smoke=False):
    """Rebuild all tables from raw events, never infer completion from a report."""
    out = Path(out)
    jobs = _check_plan(out, model, smoke)
    expected = {_paths(out, t)[1].name for t in jobs}
    if set(p.name for p in (out / "cells").glob("*.done.json")) != expected:
        raise ValueError(f"{model}B 时延区块未齐全或存在混合方案")
    panel = _panel(smoke)
    return reports(out, jobs, panel, lambda task: _read(out, task), smoke)


def _label(session):
    # Raw paths and host identifiers never enter the output.
    s = str(session)
    if re.fullmatch(r"[0-9a-f]{32}", s):
        return s
    return digest(s.encode())[:32]


async def _run(out, model, client, session, smoke, jobs):
    if not getattr(client, "cache", True):
        raise ValueError("联合时延实验要求开启前缀缓存")
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=64))
    panel = _panel(smoke)
    pending = []
    for t in jobs:
        if _valid(out, t):
            audit_block(_read(out, t), t, panel)
        else:
            pending.append(t)
    if not pending:
        return
    # Two orientation modes use separate warm-up blocks. They have their own
    # cache namespaces and no contribution to the fitted comparisons.
    session = _label(session)
    for mode in RATES[model]:
        if not any(t["mode"] == mode for t in pending):
            continue
        t = dict(model=model, mode=mode, round=0, arm="full", qps=0.0)
        print(f"[时延] {model}B · {mode} · 闭环预热，共 {len(panel)} 题", flush=True)
        data = await block(client, panel, t, session)
        outfile(out / "warmup" / f"{session}-{mode}.json",
                dict(launch=session, mode=mode, questions=len(panel),
                     calls=sum(len(z["calls"]) for z in data["rows"]),
                     utc_start_ns=data["utc_start_ns"],
                     elapsed_ms=(data["drained_ns"]-data["start_ns"])/1e6))
    remaining = sum((len(panel)-1) / t["qps"] for t in pending)
    for i, t in enumerate(pending):
        completed = len(jobs) - len(pending) + i
        print(f"[时延] {model}B · {completed+1}/{len(jobs)} 块 · {t['name']} · "
              f"{t['qps']:.3f} 题/秒 · 本模型余下到达窗口合计 {remaining/60:.1f} 分钟"
              "（另计排队与排空）", flush=True)
        attempt_path = out / "attempts" / (t["name"] + "-" + uuid4().hex + ".json")
        entry = dict(session=session, name=t["name"], start_utc_ns=time.time_ns())
        outfile(attempt_path, {**entry, "status":"started"})
        try:
            data = await block(client, panel, t, session)
            rows = audit_block(data, t, panel)
            _commit(out, t, data)
        except BaseException as exc:
            outfile(attempt_path, {**entry, "status":"interrupted",
                                   "kind": type(exc).__name__, "end_utc_ns":time.time_ns()})
            raise
        outfile(attempt_path, {**entry, "status":"committed", "end_utc_ns":time.time_ns()})
        remaining -= (len(panel)-1) / t["qps"]
        latency = [r["latency_ms"] for r in rows]
        print(f"[时延] 已存盘 · {sum(r['calls'] for r in rows)} 次判别 · 均值 {fmean(latency):.1f} ms"
              f" · P95 {quantile(latency,.95):.1f} ms", flush=True)


def run(out, model, client, session, smoke=False):
    out = Path(out)
    jobs = _check_plan(out, model, smoke, create=True)
    asyncio.run(_run(out, model, client, session, smoke, jobs))
    return verify(out, model, smoke)


def selfcheck():
    from test_live import main
    return main()
