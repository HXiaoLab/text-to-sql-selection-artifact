"""Audit and package the two 14B service sessions on a CPU."""
import csv
import hashlib
import html
import json
import math
import os
import random
import re
import statistics
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from design import expand
from legacy_report import analyze
from measure import completed
from panel import load_panel, smoke_panel
from server import outfile, sha_file

CONTRASTS = [
    ("source-R", "source-G"), ("cross-R", "cross-G"),
    ("source-G", "cross-G"), ("source-R", "cross-R"),
    ("full", "source-R"), ("full", "cross-G"),
]
ROUND_FIELDS = ["session", "round", "mode", "A", "B", "questions", "launch_A", "launch_B", "same_process", "block_position_A", "block_position_B",
                "A_ms", "B_ms", "A_minus_B_ms", "saving_pct_A",
                "dispatch_diff_ms", "admission_wait_diff_ms", "after_admit_diff_ms",
                "calls_A_minus_B", "mismatches_A", "mismatches_B"]
SUMMARY_FIELDS = ["scope", "mode", "A", "B", "rounds", "B_faster_rounds", "mean_diff_ms",
                  "median_diff_ms", "round_sd_ms", "min_diff_ms", "max_diff_ms",
                  "round_ci_low", "round_ci_high", "median_round_saving_pct_A",
                  "pooled_saving_pct_A", "mean_calls_A_minus_B", "mean_dispatch_diff_ms",
                  "mean_admission_wait_diff_ms", "mean_after_admit_diff_ms"]
CELL_FIELDS = ["session", "round", "mode", "arm", "launch", "schedule_position", "process_position", "block_start_ns", "questions", "offered_qps",
               "mean_ms", "p50_ms", "p95_ms", "p99_ms", "qps_drained", "dispatch_ms",
               "admission_wait_ms", "after_admit_ms", "calls", "outstanding",
               "mismatches", "decision_drift"]
QUESTION_FIELDS = ["session", "round", "mode", "arm", "launch", "question", "db", "latency_ms",
                   "dispatch_ms", "admission_wait_ms", "after_admit_ms", "submitted",
                   "outstanding", "same_result", "same_literal", "sql_sha256"]
SUMMARY_FILES = ["server-metrics.csv", "cells.csv", "questions.csv", "rounds.csv", "paired.csv", "progress.html", "audit.json"]
MODES_ZH = {"single": "单向", "dual": "双向"}


def read(path):
    return json.loads(path.read_bytes())


def csv_file(path, rows, fields):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


def design_for(out):
    from protocol import expected_tasks, cell_path
    plan = read(out / "plan.json")
    return plan, [(t, cell_path(out, t)) for t in expected_tasks()]


def safe_attempt(root):
    stamp = read(root / "complete.json")
    target = root / stamp["attempt"]
    if (not target.name.startswith("attempt-") or target.parent != root or target.is_symlink()
            or set(stamp["sha256"]) != {"events.jsonl", "result.json", "trace.json"}):
        raise ValueError(f"区块完成记录异常 {root}")
    return target


def render(out, total, n, fixture, sessions, summaries=(), done=False):
    parts = ['<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>14B 补跑进度</title><style>body{max-width:62rem;margin:2rem auto;padding:0 1rem;font:16px/1.6 system-ui,sans-serif;color:#322c35}progress{width:100%;accent-color:#793555}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:right;padding:.35em;border-bottom:1px solid #dad5d4}th:first-child,td:first-child{text-align:left}h1,h2{line-height:1.2}small{color:#625a64}</style>',
             '<h1>14B 裁判补跑</h1>', f'<p>{"CPU 模拟自检" if fixture else "A100 服务计时"} · {n}/{total} 个区块</p>',
             f'<progress value="{n}" max="{total}">{n}/{total}</progress>',
             '<p>' + '　'.join(f'会话 {s} 已完成 {sessions[s]}/{total//2}' for s in (1, 2)) + '</p>']
    if not done:
        parts.insert(1,'<meta http-equiv=refresh content=30>')
    if summaries:
        parts += ['<h2>配对轮差</h2><table><tr><th>方向与比较（A − B）</th><th>轮</th><th>均值 ms</th><th>中位数 ms</th><th>轮间标准差 ms</th><th>B 更快</th></tr>']
        for z in summaries:
            if z["scope"] != "both": continue
            sd = f'{z["round_sd_ms"]:.1f}' if z["rounds"] > 1 else '—'
            parts.append(f'<tr><td>{MODES_ZH[z["mode"]]} · {html.escape(z["A"])} − {html.escape(z["B"])}</td>'
                         f'<td>{z["rounds"]}</td><td>{z["mean_diff_ms"]:.1f}</td><td>{z["median_diff_ms"]:.1f}</td>'
                         f'<td>{sd}</td><td>{z["B_faster_rounds"]}/{z["rounds"]}</td></tr>')
        parts.append('</table><p>正值表示 B 较快。每轮在两臂共用的到达轨迹上比较同一批题；各时段单列于 paired.csv。95% 百分位区间在时段内配对重抽轮次，反映这两个时段的轮间波动。每个时段计划八轮。若中断后重新启动服务，可在 rounds.csv 检查两臂是否来自同一个服务进程。</p>')
    if done:
        parts.append('<p>逐轮比较见 <a href="rounds.csv">rounds.csv</a>，逐题计时见 <a href="questions.csv">questions.csv</a>。'
                     'dispatch 为计划到达到实际到达，admission_wait 为实际到达到入场，after_admit 为入场到交付。三者相加即请求时延。</p>')
    parts.append('</html>')
    tmp = out / ".progress.tmp"
    tmp.write_text("".join(parts), encoding="utf-8")
    tmp.replace(out / "progress.html")


def status(out):
    """In the timed run, only examine completion markers between arms."""
    out = Path(out)
    plan, jobs = design_for(out)
    by_session = Counter(t["session"] for t, p in jobs if (p / "complete.json").is_file())
    count = sum(by_session.values())
    audit = out / "audit.json"
    if not (audit.is_file() and read(audit)["checked"]==count and (out / "progress.html").is_file()):
        render(out, len(jobs), count, plan["fixture"], by_session)
    print(f"14B 实验进度 {count}/{len(jobs)} · 会话 1 {by_session[1]}/{len(jobs)//2} · 会话 2 {by_session[2]}/{len(jobs)//2}", flush=True)
    return count


def bootstrap(data):
    # Conditional on the observed process sessions and their number of rounds.
    groups = defaultdict(list)
    for row in data:
        groups[row["session"]].append(row["A_minus_B_ms"])
    if any(len(values) < 2 for values in groups.values()):
        return "", ""
    rng = random.Random(20261211)
    draws = sorted(sum(sum(rng.choices(v, k=len(v))) for v in groups.values()) / len(data)
                   for _ in range(10000))
    def at(p):
        x = p * (len(draws)-1)
        return draws[math.floor(x)] * (1-x%1) + draws[math.ceil(x)] * (x%1)
    return at(.025), at(.975)


def contrasts(cells):
    index = {(z["session"], z["round"], z["mode"], z["arm"]): z for z in cells}
    rows = []
    for s, rnd, mode in sorted({k[:3] for k in index}):
        for a, b in CONTRASTS:
            x = index.get((s, rnd, mode, a))
            y = index.get((s, rnd, mode, b))
            if not x or not y: continue
            diff = x["mean_ms"]-y["mean_ms"]
            rows.append(dict(session=s, round=rnd, mode=mode, A=a, B=b, questions=x["questions"],
                             launch_A=x["launch"], launch_B=y["launch"], same_process=x["launch"]==y["launch"],
                             block_position_A=x["process_position"], block_position_B=y["process_position"],
                             A_ms=x["mean_ms"], B_ms=y["mean_ms"], A_minus_B_ms=diff,
                             saving_pct_A=100*diff/x["mean_ms"], calls_A_minus_B=x["calls"]-y["calls"],
                             dispatch_diff_ms=x["dispatch_ms"]-y["dispatch_ms"],
                             admission_wait_diff_ms=x["admission_wait_ms"]-y["admission_wait_ms"],
                             after_admit_diff_ms=x["after_admit_ms"]-y["after_admit_ms"],
                             mismatches_A=x["mismatches"], mismatches_B=y["mismatches"]))
    groups = defaultdict(list)
    for z in rows:
        for scope in ("both", f'session-{z["session"]}'):
            groups[scope,z["mode"],z["A"],z["B"]].append(z)
    summaries = []
    for (scope, mode, a, b), vals in groups.items():
        diffs = [r["A_minus_B_ms"] for r in vals]
        lo, hi = bootstrap(vals)
        item = dict(scope=scope, mode=mode, A=a, B=b, rounds=len(vals),
                    B_faster_rounds=sum(v>0 for v in diffs), mean_diff_ms=statistics.mean(diffs),
                    median_diff_ms=statistics.median(diffs), round_sd_ms=statistics.stdev(diffs) if len(vals)>1 else "",
                    min_diff_ms=min(diffs), max_diff_ms=max(diffs), round_ci_low=lo, round_ci_high=hi,
                    median_round_saving_pct_A=statistics.median(r["saving_pct_A"] for r in vals),
                    pooled_saving_pct_A=100*sum(diffs)/sum(r["A_ms"] for r in vals))
        for key in ["calls_A_minus_B", "dispatch_diff_ms", "admission_wait_diff_ms", "after_admit_diff_ms"]:
            item["mean_"+key] = statistics.mean(r[key] for r in vals)
        summaries.append(item)
    return rows, summaries


def audited_cell(out, t, root, expanded, rate):
    safe_attempt(root)
    r = completed(root)
    stamp = read(root / "launch.json")
    if stamp["session_number"] != t["session"] or stamp["cell"] != t["name"]:
        raise ValueError(f"区块会话标记不符 {root}")
    launch = stamp["launch_id"]
    if Path(launch).name != launch:
        raise ValueError("进程标记须为单一目录名")
    provenance = out/f'session-{t["session"]}'/"sessions"/launch/"service.json"
    if provenance.exists():
        service = read(provenance)
        if (service["session_number"] != t["session"] or service["launch_id"] != launch
                or t["name"] not in service["planned_cells"]):
            raise ValueError(f"进程记录与区块归属不符 {root}")
    deliveries = analyze(root, *expanded, t, rate)
    questions = []
    for qid, row in sorted(deliveries.items()):
        stages = dict(dispatch_ms=(row["arrival_ns"]-row["planned_ns"])/1e6,
                      admission_wait_ms=(row["admitted_ns"]-row["arrival_ns"])/1e6,
                      after_admit_ms=(row["delivery_ns"]-row["admitted_ns"])/1e6)
        if abs(sum(stages.values())-row["latency_ms"]) > 1e-7:
            raise ValueError(f"时延分解不符 {root}/{qid}")
        questions.append({**{k:t[k] for k in ["session", "round", "mode", "arm"]},
                          "launch":launch, **{k:row[k] for k in ["question","db","latency_ms","submitted",
                          "outstanding","same_result","same_literal","sql_sha256"]}, **stages})
    cell = {**{k:t[k] for k in ["session", "round", "mode", "arm"]},
            "launch":launch, "block_start_ns":r["time_start_ns"], "questions":len(questions), "offered_qps":rate, "mean_ms":r["latency_ms_mean"],
            "p50_ms":r["latency_ms_p50"], "p95_ms":r["latency_ms_p95"], "p99_ms":r["latency_ms_p99"],
            "qps_drained":r["question_rate_drained"], "calls":r["model_judgments"], "outstanding":r["paid_beyond_decision"],
            "mismatches":r["contract_mismatches"], "decision_drift":r["observed_judgment_drift"]}
    for key in ["dispatch_ms","admission_wait_ms","after_admit_ms"]:
        cell[key] = statistics.mean(z[key] for z in questions)
    return cell, questions


# Keep server-side counters if vLLM exports them. Exclude metric labels (may contain paths).
TIMERS = ("request_queue_time_seconds", "request_prefill_time_seconds", "request_inference_time_seconds",
          "request_decode_time_seconds", "time_to_first_token_seconds", "e2e_request_latency_seconds")
COUNTERS = {f"vllm:{name}_{suffix}" for name in TIMERS for suffix in ("count", "sum")}
PROM_LINE = re.compile(r"^([^ {]+)(?:\{.*\})?\s+([^\s]+)(?:\s|$)")


def counter_snapshots(chosen):
    public = chosen / "server-counters.json"
    if public.is_file():
        return read(public)
    counters = {}
    for point in ("before","after"):
        path = chosen / f"metrics-{point}.txt"
        if not path.is_file():
            return {}
        values = defaultdict(float)
        for line in path.read_text(encoding="utf-8").splitlines():
            m = PROM_LINE.match(line)
            if m and m[1] in COUNTERS:
                v = float(m[2])
                if math.isfinite(v): values[m[1]] += v
        counters[point] = values
    return counters


def write_report(out):
    """Recompute clocks, calls and the stopping certificates from committed events."""
    out = Path(out)
    plan, jobs = design_for(out)
    from protocol import RATES
    ps = load_panel()
    if plan["fixture"]: ps = smoke_panel(ps)
    options = {mode:expand(ps,"14",mode) for mode in MODES_ZH}
    cells, requests, metrics = [], [], []
    pending = []
    for t, root in jobs:
        if not (root / "complete.json").is_file():
            pending.append(f'session-{t["session"]}/{t["name"]}')
            continue
        rates = read(out / f'session-{t["session"]}' / "14" / "rates.json")
        if not plan["fixture"] and rates != RATES:
            raise ValueError(f"请求速率偏离协议 {root}")
        c, q = audited_cell(out, t, root, options[t["mode"]], rates[t["mode"]])
        cells.append(c)
        requests.extend(q)
        snap = counter_snapshots(safe_attempt(root))
        for key in sorted(set(snap.get("before",{})).intersection(snap.get("after",{}))):
            delta = snap["after"][key]-snap["before"][key]
            metrics.append({**{k:t[k] for k in ["session","round","mode","arm"]},
                            "metric":key, "before":snap["before"][key], "after":snap["after"][key], "delta":delta})
    for sid in (1,2):
        schedule = [entry["name"] for entry, root in jobs if entry["session"]==sid]
        by_process = defaultdict(list)
        for cell in (v for v in cells if v["session"]==sid):
            number = cell["round"]
            name = f'{cell["mode"]}-r{number:02}-{cell["arm"]}'
            cell["schedule_position"] = schedule.index(name)+1
            by_process[cell["launch"]].append(cell)
        for process_cells in by_process.values():
            for position, cell in enumerate(sorted(process_cells, key=lambda z:z["block_start_ns"]),1):
                cell["process_position"] = position
    if cells and not plan["fixture"]:
        root_id = read(out / "identity.json")
        if root_id["model"] != "14" or root_id["revision"] != plan["model_revision"]:
            raise ValueError("14B 模型身份与计划不一致")
        seen = set()
        for sid in {c["session"] for c in cells}:
            launches = {c["launch"] for c in cells if c["session"]==sid}
            if launches & seen: raise ValueError("两个时段共用同一进程标识")
            seen.update(launches)
            session = out/f"session-{sid}"
            if read(session/"14"/"identity.json") != root_id:
                raise ValueError("两个时段使用的环境或模型不同")
            if any(not (session/"sessions"/name/"service.json").is_file() for name in launches):
                raise ValueError("缺少进程启动记录")
    raw, paired = contrasts(cells)
    for file, lines, headers in [("cells",cells,CELL_FIELDS),("questions",requests,QUESTION_FIELDS),
                                 ("rounds",raw,ROUND_FIELDS),("paired",paired,SUMMARY_FIELDS)]:
        csv_file(out / (file+".csv"),lines,headers)
    csv_file(out/"server-metrics.csv", metrics, ["session","round","mode","arm","metric","before","after","delta"])
    state = dict(model="14B", fixture=bool(plan["fixture"]), complete=not pending, checked=len(cells),
                 expected=len(jobs), missing=pending,
                 launches_per_session={str(sid):len({c["launch"] for c in cells if c["session"]==sid}) for sid in (1,2)},
                 cross_process_pairs=sum(not r["same_process"] for r in raw), requests=len(requests), calls=sum(c["calls"] for c in cells))
    outfile(out / "audit.json",state)
    render(out, len(jobs), len(cells), plan["fixture"], Counter(c["session"] for c in cells), paired, True)
    return state


def verify(out):
    out = Path(out)
    manifest = out / "return-sha256.json"
    if manifest.is_file():
        for name, expected in read(manifest).items():
            path = (out/name).resolve()
            if not path.is_relative_to(out.resolve()) or sha_file(path)!=expected:
                raise ValueError(f"回传文件校验失败 {name}")
    return write_report(out)["complete"]


def pack(out):
    return archive(out)


def archive(out):
    """Return verified complete attempts and an inventory of interrupted ones."""
    out = Path(out)
    plan, jobs = design_for(out)
    state = write_report(out)
    tmp, dest = out / ".return.partial.zip", out / "return.zip"
    files = [out / "plan.json"] + [out / f for f in SUMMARY_FILES]
    if (out / "identity.json").is_file(): files.append(out / "identity.json")
    extras = {}
    attempts = []
    for t, root in jobs:
        chosen = safe_attempt(root) if (root / "complete.json").is_file() else None
        if chosen:
            snapshots = counter_snapshots(chosen)
            if snapshots:
                extras[str((chosen/"server-counters.json").relative_to(out))] = snapshots
            files.extend([root/"complete.json", root/"launch.json"] +
                         [chosen/p for p in ("events.jsonl", "result.json", "trace.json")])
        for directory in sorted(root.glob("attempt-*")):
            evt = directory/"events.jsonl"
            if not evt.is_file(): continue
            name = str(directory.relative_to(out))
            if directory == chosen:
                attempts.append(dict(attempt=name, state="accepted"))
                continue
            counts = Counter()
            with evt.open(encoding="utf-8") as f:
                for line in f:
                    try: counts[json.loads(line)["event"]]+=1
                    except (ValueError,KeyError): counts["truncated"]+=1
            attempts.append(dict(attempt=name, state="incomplete", event_counts=dict(counts)))
    for sid in (1,2):
        session = out/f"session-{sid}"
        for file in [session/"14"/"identity.json",session/"14"/"rates.json"]:
            if file.is_file(): files.append(file)
        for sub in sorted((session/"sessions").glob("*")):
            if not sub.is_dir(): continue
            for name in ["service.json","finished.json","gpu-samples.csv","telemetry.csv"]:
                file = sub/name
                if file.is_file(): files.append(file)
            for name in ["launch.json","stopped.json"]:
                file = sub/name
                if file.is_file():
                    item = read(file)
                    argv = list(item.pop("argv",[]))
                    if argv:
                        argv[0] = "<python>"
                        if "--model" in argv: argv[argv.index("--model")+1]="<14B>"
                        if "--port" in argv: argv[argv.index("--port")+1]="<loopback-port>"
                        item["argv"]=argv
                    extras[str(file.relative_to(out))] = item
    extras["attempts.json"] = attempts
    extras["return-status.json"] = state
    manifest = {}
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for file in sorted(set(files)):
            if file.is_symlink(): raise ValueError(f"不支持的软链接 {file}")
            name = file.relative_to(out).as_posix()
            z.write(file,name)
            manifest[name]=sha_file(file)
        for name,item in sorted(extras.items()):
            data = (json.dumps(item,sort_keys=True,ensure_ascii=False)+"\n").encode()
            z.writestr(name,data)
            manifest[name] = hashlib.sha256(data).hexdigest()
        z.writestr("return-sha256.json",json.dumps(manifest,indent=2,sort_keys=True))
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None: raise OSError("ZIP CRC 校验异常")
    tmp.replace(dest)
    return dest
