"""No GPU, weights or network. All synthetic service output is temporary."""
import asyncio
import contextlib
import gzip
import hashlib
import io
from itertools import combinations, product
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import live
from live_measure import ARMS, options, trace
from live_report import audit_block, check, _interval


class Dummy:
    cache = True
    def __init__(self):
        self.n = 0
        self.fail_on = -1

    async def metrics(self, sink):
        sink.write_bytes(b'vllm:request_queue_time_seconds_sum{model="/PRIVATE_PATH"} 1.25\n')

    async def ask(self, prompts, salt):
        self.n += 1
        if self.n == self.fail_on:
            raise OSError("PRIVATE_PATH")
        start = time.perf_counter_ns()
        if self.n % 2:
            await asyncio.sleep(0)
        label = "AB"[hashlib.sha256(prompts[0].encode()).digest()[0] % 2]
        return dict(issue_ns=start, client_observed_ns=time.perf_counter_ns(),
                    labels=[label], usage=dict(prompt_tokens=104, completion_tokens=1),
                    response_id="PRIVATE_PATH")


def reject(fn):
    try:
        fn()
    except (ValueError, RuntimeError):
        return
    raise AssertionError("模拟异常未能阻止验证")


def plan_checks():
    for m, n in [("14",486), ("7",81), ("32",81)]:
        tasks = live.tasks(m)
        check(len(tasks)==n and len({t["name"] for t in tasks})==n, "计划长度")
        for mode, level in {(j["mode"],j["load"]) for j in tasks}:
            group = [t for t in tasks if (t["mode"],t["load"]) == (mode,level)]
            for field in ("round", "position"):
                for i in range(1,10):
                    check(sorted(t["arm"] for t in group if t[field] == i) == sorted(ARMS),
                          "轮次和位置平衡")
    panel = live.load_panel()
    single = trace(panel, 2, live.RATES["14"]["single"])
    dual = trace(panel, 2, live.RATES["14"]["dual"])
    check([k for k,_ in single] == [k for k,_ in dual], "相同问题顺序")
    check(all(abs(t*live.RATES["14"]["single"]-u*live.RATES["14"]["dual"]) <= 5
              for (_,t),(_,u) in zip(single,dual,strict=True)), "同一到达轨迹缩放")
    lo, hi = _interval([1,2,3])
    check((lo,hi)==(1,3), "配对重抽样")


def enumeration():
    # All 3-candidate dual partial states, independently completed.
    edges = [pair for pair in combinations(range(3),2) for _ in range(2)]
    for state in product(*[(-1,*p) for p in edges]):
        feasible = set()
        for full in product(*[e if x==-1 else (x,) for e,x in zip(edges,state,strict=True)]):
            feasible.add(max(range(3),key=full.count))
        check(set(options(3,2,state))==feasible,"证书穷举")


def main():
    plan_checks()
    enumeration()
    with tempfile.TemporaryDirectory(prefix="live-mock-") as td, contextlib.redirect_stdout(io.StringIO()):
        out = Path(td)
        client = Dummy()
        questions = live._panel(True)
        # There is one shorter warm-up per orientation before the first block.
        client.fail_on = sum(3*len(q.pairs) for q in questions) + 1
        accelerated = {"14":{"single":1e7,"dual":1e7}}
        with patch.dict(live.RATES, accelerated):
            reject(lambda: live.run(out, "14", client, "cpu1", True))
            check(live.progress(out,"14",True)==(0,18),"中断后的进度")
            result = live.run(out,"14",client,"PRIVATE_PATH",True)
            check(result["blocks"] == 18 and result["deliveries"]==72, "回放覆盖")
            count = client.n
            check(result == live.run(out,"14",client,"cpu3",True) and count==client.n, "重复派发")
            reject(lambda: live.verify(out,"14",False))
            check(all(b"PRIVATE_PATH" not in (gzip.decompress(path.read_bytes())
                      if path.suffix==".gz" else path.read_bytes())
                      for path in out.rglob("*") if path.is_file()), "隐私")
            t = next(t for t in live.tasks("14",True) if t["arm"]=="full")
            raw = live._read(out,t)
            row = next(r for r in raw["rows"] if len(r["calls"])>=4)
            row["calls"][0]["known"] = 2
            reject(lambda:audit_block(raw,t,questions))
            data,_ = live._paths(out,t)
            with data.open("ab") as stream:
                stream.write(b"bad")
            reject(lambda:live.verify(out,"14",True))
    print("时延自检通过 · 648 块排程与位置平衡 · 729 种部分状态 · 18 块模拟中断续跑、计费与篡改核验")
    return dict(blocks=648, mock_blocks=18, partial_states=729)


if __name__ == "__main__":
    main()
