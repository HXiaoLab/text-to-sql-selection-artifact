#!/usr/bin/env python3
"""Repeat the original 14B BIRD judge service in two fresh A100 sessions."""
import argparse
import asyncio
import contextlib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import time
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

from design import BASE, bind, expand, hashes, prefix
from measure import ARMS, attempt, completed, live_cell, measurement
from panel import load_panel, smoke_panel
from protocol import (CLIENTS, MODEL, MODES, ORIGINAL_BILLS, RATES, REVISION, ROUNDS,
                      SESSIONS, WEIGHTS_DIGEST, WIDTH, cell_path, expected_tasks, plan)
from server import owned_server, outfile, reclaim_interrupted_servers, sha_file, validate_machine


def read_json(path):
    return json.loads(path.read_bytes())


def check_inputs(panel):
    """Verify both directions' frozen bills for all 132 questions before timing."""
    for mode in MODES:
        questions, matrix, winners = expand(panel, MODEL, mode)
        bills = []
        for arm in ARMS:
            bill = 0
            for q in questions:
                cost, selected = prefix(q, arm, matrix)
                winner = winners[q.qid]
                if selected != winner and not (arm.endswith("G") and q.labels[selected] == q.labels[winner]):
                    raise ValueError(f"封存参照与证书不一致 {mode} {arm} {q.qid}")
                bill += cost
            bills.append(bill)
        if tuple(bills) != ORIGINAL_BILLS[mode]:
            raise ValueError(f"14B 原始账单不符 {mode} {bills}")


def load_model(panel, manifest):
    from models import PINS, resolve
    from transformers import AutoTokenizer

    device = validate_machine()
    if device["vram"] < 75_000_000_000:
        raise RuntimeError("请分配一张完整的 A100 80 GB。")
    if PINS["q14"]["revision"] != REVISION:
        raise ValueError("模型 revision 与原始 14B 不一致")
    device.pop("visible", None)
    print("核验 14B 权重分片及 tokenizer，约 30 GB 顺序读取。", flush=True)
    model = Path(resolve("q14"))
    files = {name: sha_file(model / name) for name in sorted(PINS["q14"]["files"])}
    digest = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if digest != WEIGHTS_DIGEST:
        raise ValueError("权重或分词器与 A100 已归档的 14B 不一致")
    tokenizer = AutoTokenizer.from_pretrained(model, local_files_only=True, trust_remote_code=False)
    ids = [tokenizer.encode(letter, add_special_tokens=False) for letter in ("A", "B")]
    if ids != [[32], [33]] or [tokenizer.decode(row) for row in ids] != ["A", "B"]:
        raise ValueError("A/B 单词元编码与原始运行不一致")
    longest = max(len(tokenizer.encode(p[key], add_special_tokens=False))
                  for q in panel for p in q.pairs for key in ("prompt", "reverse"))
    if longest != 1792:
        raise ValueError("分词后最大输入长度与原始运行不一致")
    identity = dict(model=MODEL, revision=REVISION, hardware=device, weight_files=files,
                    tokens=[32, 33], max_input_tokens=longest, protocol=manifest,
                    prefix_cache=True, precision="bfloat16", tensor_parallel=1)
    return model, identity


async def warm_service(client, panel, expanded, launch):
    pairs = [p for q in panel for p in q.pairs]
    with attempt(launch / "warmup") as warm:
        for choose in (min, max):
            example = choose(pairs, key=lambda pair: len(pair["prompt"].encode()))
            await measurement(client, [example], False, warm)
        warm.commit(dict(purpose="shortest-longest warmup", calls=2))
    for mode in MODES:
        print(f"新服务预热 · {mode} 完整裁判闭环 · 固定测量投放率 {RATES[mode]:.6f} 题/秒", flush=True)
        await live_cell(client, *expanded[mode], launch / "burn-in", mode + "-calibration",
                        "full", WIDTH, 0, None, CLIENTS)


def validate_done(out, task):
    cell = cell_path(out, task)
    if completed(cell) is None:
        return False
    launch = read_json(cell / "launch.json")
    if launch["session_number"] != task["session"] or launch["cell"] != task["name"]:
        raise ValueError(f"区块进程归属不一致 {task['name']}")
    return True


async def run_session_cells(out, panel, client, number, launch, pending, fixture=False):
    loop = asyncio.get_running_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=64))
    expanded = {mode: expand(panel, MODEL, mode) for mode in MODES}
    await warm_service(client, panel, expanded, launch)
    for task in pending:
        cell = cell_path(out, task)
        outfile(cell / "launch.json", {"cell": task["name"], "session_number": number,
                                       "launch_id": launch.name})
        print(f"服务时段 {number}/2 · 第 {task['round']}/{ROUNDS} 轮 · {task['name']}", flush=True)
        # The original service used round+1 for its trace, identical across all five policies.
        rate = 1e8 if fixture else RATES[task["mode"]]
        measured = await live_cell(client, *expanded[task["mode"]], cell.parent, task["name"],
                                   task["arm"], WIDTH, task["round"] + 1, rate, CLIENTS)
        print(f"已存盘 · {measured['model_judgments']} 次调用 · 均值 {measured['latency_ms_mean']:.2f} ms"
              f" · P95 {measured['latency_ms_p95']:.2f} ms", flush=True)
        if not fixture:
            from report14 import status
            status(out)


def run_physical(out, only_session, manifest):
    todo = [t for t in expected_tasks(only_session) if not validate_done(out, t)]
    if not todo:
        return
    if shutil.disk_usage(out).free < 2_000_000_000:
        raise RuntimeError("结果盘剩余不足 2 GB，请检查 RERUN14_OUT 所在磁盘的空间与配额。")
    panel = load_panel()
    check_inputs(panel)
    model, identity = load_model(panel, manifest)
    bind(out / "identity.json", identity)
    for number in SESSIONS:
        pending = [task for task in todo if task["session"] == number]
        if not pending:
            continue
        root = out / f"session-{number}"
        bind(root / MODEL / "identity.json", identity)
        bind(root / MODEL / "rates.json", RATES)
        launch = root / "sessions" / uuid4().hex
        outfile(launch / "service.json", {"session_number": number, "launch_id": launch.name,
                                          "started_utc_ns": time.time_ns(), "planned_cells": [t["name"] for t in pending]})
        print(f"启动新的 14B vLLM 服务 · 时段 {number}/2 · 本次剩余 {len(pending)}/80 个区块", flush=True)
        with owned_server(model, True, launch, identity["tokens"]) as client:
            asyncio.run(run_session_cells(out, panel, client, number, launch, pending))
        outfile(launch / "finished.json", {"finished_utc_ns": time.time_ns(), "cells": len(pending)})


class FixtureClient:
    """Return actual archived labels locally to exercise restart and accounting."""
    cache = True

    def __init__(self, panel):
        self.outcomes = {}
        questions, matrix, _ = expand(panel, MODEL, "dual")
        for q in questions:
            for pair in q.pairs:
                label = "A" if matrix[pair["id"]]["winner"] == pair["a"] else "B"
                assert self.outcomes.setdefault(pair["prompt"], label) == label
        self.fail = False

    async def ask(self, prompts, salt):
        if self.fail:
            self.fail = False
            raise OSError("intentional-interruption")
        start = time.perf_counter_ns()
        await asyncio.sleep(0)
        return dict(issue_ns=start, client_observed_ns=time.perf_counter_ns(),
                    labels=[self.outcomes[p] for p in prompts],
                    usage=dict(prompt_tokens=10 * len(prompts), completion_tokens=len(prompts)))

    async def metrics(self, path):
        path.write_text("CPU fixture only\n", encoding="utf-8")


def cpu_check():
    panel = load_panel()
    check_inputs(panel)
    tasks = expected_tasks()
    assert len(tasks) == 160
    assert all(len({(t["session"], t["name"]) for t in tasks if t["session"] == s}) == 80 for s in SESSIONS)
    assert [t["name"] for t in tasks[:80]] == [t["name"] for t in tasks[80:]]
    sample = smoke_panel(panel)
    client = FixtureClient(sample)
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
        out = Path(tmp)
        chosen = [next(t for t in tasks if t["mode"] == mode and t["arm"] == arm)
                  for mode in MODES for arm in ARMS]
        launch = out / "session-1" / "sessions" / "check"
        asyncio.run(run_session_cells(out, sample, client, 1, launch, chosen[:1], fixture=True))
        assert validate_done(out, chosen[0])
        task = chosen[1]
        data = expand(sample, MODEL, task["mode"])
        client.fail = True
        cell = cell_path(out, task)
        try:
            asyncio.run(live_cell(client, *data, cell.parent, cell.name, task["arm"], WIDTH,
                                  task["round"] + 1, 1e8, CLIENTS))
        except RuntimeError as err:
            assert "intentional-interruption" in str(err)
        else:
            raise AssertionError("fixture interruption was lost")
        assert not validate_done(out, task)
        pending = [t for t in chosen if not validate_done(out, t)]
        asyncio.run(run_session_cells(out, sample, client, 1, launch.with_name("resume"), pending, fixture=True))
        assert all(validate_done(out, t) for t in chosen)
        saved = read_json(cell / "complete.json")
        with (cell / saved["attempt"] / "result.json").open("a") as f:
            f.write(" ")
        try:
            validate_done(out, task)
        except ValueError:
            pass
        else:
            raise AssertionError("fixture accepted tampered checkpoint")
    print("CPU 自检通过 · 132 题冻结账单、160 区块计划、两种方向、五策略、断点续跑、校验和。")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", default="run",
                        choices=["run", "check", "status", "pack", "verify"])
    parser.add_argument("--session", type=int, choices=SESSIONS)
    args = parser.parse_args()
    if sys.flags.optimize:
        parser.error("请关闭 PYTHONOPTIMIZE")
    if args.session is not None and args.command != "run":
        parser.error("--session 只用于 run")
    manifest = hashes()
    if args.command == "check":
        cpu_check()
        return
    out = Path(os.getenv("RERUN14_OUT", BASE / "results")).expanduser().resolve()
    if args.command == "status":
        for number in SESSIONS:
            done = sum((cell_path(out, task) / "complete.json").is_file() for task in expected_tasks(number))
            print(f"时段 {number} · {done}/80 区块已落盘")
        if (out / "progress.html").is_file():
            print(out / "progress.html")
        return
    if args.command == "run":
        out.mkdir(parents=True, exist_ok=True)
    if not out.is_dir():
        raise FileNotFoundError("找不到本次 14B 结果目录，检查 RERUN14_OUT")
    from report14 import archive, verify
    with (out / ".runner14.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("已有进程正在使用这个 14B 输出目录。") from None
        plan_file = out / "plan.json"
        if not plan_file.exists():
            if args.command != "run" or any(p.name not in {".runner14.lock"} for p in out.iterdir()):
                raise ValueError("目标目录没有本补跑协议；请选择新的 RERUN14_OUT 或原 14B 续跑目录。")
        bind(plan_file, plan(manifest))
        if args.command == "verify":
            if not verify(out):
                raise SystemExit(3)
            return
        if args.command == "pack":
            dest = archive(out)
            state = read_json(out / "audit.json")
            print(f"回传包已生成 · 已完成 {state['checked']}/{state['expected']} 个区块 · {dest}")
            if not state["complete"]:
                raise SystemExit(3)
            return
        for number in SESSIONS:
            reclaim_interrupted_servers(out / f"session-{number}")
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, stop_run)
        try:
            run_physical(out, args.session, manifest)
        except BaseException:
            print("本次运行中断，已完成区块保存在", out, flush=True)
            raise
        print("回传文件", archive(out), flush=True)
        report = read_json(out / "audit.json")
        if report["complete"]:
            print("14B 补跑完成 · 全部 160 个策略区块已核对。请发回上面的 return.zip。")
        elif args.session is not None:
            print(f"时段 {args.session} 已完成 · 整体 {report['checked']}/160 个区块。另一个时段请使用同一输出目录。")
        else:
            raise RuntimeError("仍有缺失区块，请用相同命令继续。")


def stop_run(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("重复同一命令可从未完成区块继续。", flush=True)
        sys.exit(130)
