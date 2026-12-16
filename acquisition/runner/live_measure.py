"""One local service block. All clocks use perf_counter_ns as in dec11-14b."""
import asyncio
import math
import random
import re
import time
import uuid
from collections import defaultdict
from functools import lru_cache

from panel import edges
from possible import feasible
from server import now

ARMS = ("full", "source-R", "source-G", "cross-R", "cross-G",
        "loss-R", "loss-G", "cross_loss-R", "cross_loss-G")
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
            position += gaps[i-1] * scale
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


def ready(arm, labels, opts, read, total):
    if arm == "full":
        return read == total
    if arm.endswith("-G"):
        return len({labels[i] for i in opts}) == 1
    return len(opts) == 1


def choose(q, arm, unasked, losses):
    # Order endpoints by (observed losses, source position) before comparing
    # unordered pairs. A pending request cannot contribute a loss.
    def priority(k):
        p = q.pairs[k]
        i, j = p["i"], p["j"]
        within = arm.startswith("cross") and q.labels[i] == q.labels[j]
        if "loss" in arm:
            a, b = sorted(((losses[i], i), (losses[j], j)))
            return within, a, b
        return within, i, j
    return min(unasked, key=priority)


async def ask(client, salt, q, event):
    k, direction = event["pair"], event["reverse"]
    pair = q.pairs[k]
    prompt = pair["reverse" if direction else "prompt"]
    result = await client.ask([prompt], salt)
    label, = result["labels"]
    if label not in ("A", "B"):
        raise ValueError("非法的判别器响应")
    winner = pair["a" if (label == "A") != bool(direction) else "b"]
    # Only numeric timing, token counts, A/B and local indices leave the client.
    usage = result["usage"]
    event.update(label=label, winner=winner, prompt_tokens=int(usage["prompt_tokens"]),
                 completion_tokens=int(usage["completion_tokens"]),
                 issue_ns=int(result["issue_ns"]),
                 http_start_ns=int(result.get("http_start_ns", result["issue_ns"])),
                 http_done_ns=int(result.get("http_done_ns", result["client_observed_ns"])),
                 received_ns=int(result["client_observed_ns"]))
    return event


async def deliver(q, arm, dual, client, salt, tails):
    """Use the first returned single calls, or a two-orientation barrier."""
    step = 2 if dual else 1
    n = len(q.texts)
    state = [-1] * (step * len(q.pairs))
    losses = [0] * n
    unasked = set(range(len(q.pairs)))
    calls, seen, pending = [], [], set()
    try:
        while True:
            opts = options(n, step, tuple(state))
            if ready(arm, q.labels, opts, len(seen), len(state)):
                return dict(selected=opts[0], possible=list(opts), seen=seen, calls=calls,
                            outstanding=len(pending))
            while unasked and len(pending) < WIDTH:
                k = choose(q, arm, unasked, losses)
                unasked.remove(k)
                for reverse in range(step):
                    record = dict(index=len(calls), pair=k, reverse=reverse,
                                  known=len(seen), submit_ns=now())
                    calls.append(record)
                    pending.add(asyncio.create_task(ask(client, salt, q, record)))
            done, _ = await asyncio.wait(
                pending, return_when=asyncio.ALL_COMPLETED if dual else asyncio.FIRST_COMPLETED)
            for t in sorted(done, key=lambda f: f.result()["received_ns"]):
                response = t.result()
                pending.remove(t)
                k, direction = response["pair"], response["reverse"]
                pair = q.pairs[k]
                w = response["winner"]
                losses[pair["i"] + pair["j"] - w] += 1
                state[k * step + direction] = w
                seen.append(response["index"])
                if not dual and ready(arm, q.labels, options(n, step, tuple(state)),
                                      len(seen), len(state)):
                    break
    finally:
        # These calls are charged even if the client has already returned.
        tails.extend(pending)


class CounterSink:
    """Collect only name/counts, without writing Prometheus labels or paths."""
    TIMERS = ("request_queue_time_seconds", "request_prefill_time_seconds",
              "request_inference_time_seconds", "request_decode_time_seconds",
              "time_to_first_token_seconds", "e2e_request_latency_seconds")
    PATTERN = re.compile(r"^([^ {]+)(?:\{.*\})?\s+([^\s]+)(?:\s|$)")
    def __init__(self):
        self.counters = defaultdict(float)

    def write_bytes(self, data):
        self.write_text(data.decode(errors="replace"))
        return len(data)

    def write_text(self, data, *args, **kwargs):
        allowed = {f"vllm:{timer}_{suffix}" for timer in self.TIMERS for suffix in ("count", "sum")}
        for line in data.splitlines():
            match = self.PATTERN.match(line)
            if match and match[1] in allowed:
                number = float(match[2])
                if math.isfinite(number):
                    self.counters[match[1]] += number
        return len(data)


async def counters(client):
    sink = CounterSink()
    try:
        await client.metrics(sink)
    except (OSError, ValueError, RuntimeError, AttributeError):
        return {}
    return dict(sink.counters)


async def block(client, panel, task, session):
    """Drain every submitted request before scheduling the next block."""
    salt = uuid.uuid4().hex + uuid.uuid4().hex
    qs = {q.qid: q for q in panel}
    visits = trace(panel, task["round"] + 1, task["qps"])
    sem = asyncio.Semaphore(CLIENTS)
    tails, rows = [], []
    before = await counters(client)
    utc_start_ns = time.time_ns()
    start = now()

    async def serve(qid, offset):
        q = qs[qid]
        target = start + offset
        if task["qps"]:
            await asyncio.sleep(max(0, (target - now()) / 1e9))
        arrival = now()
        async with sem:
            admitted = now()
            delivery = await deliver(q, task["arm"], task["mode"] == "dual", client, salt, tails)
            delivered = now()
        rows.append(dict(qid=qid, planned_ns=target, arrival_ns=arrival,
                         admitted_ns=admitted, delivery_ns=delivered, **delivery))
        if len(rows) % 24 == 0 or len(rows) == len(panel):
            elapsed = (now() - start) / 1e9
            print(f"  题目 {len(rows)}/{len(panel)} · 当前块已用 {elapsed:.1f}s · "
                  f"预计余 {elapsed*(len(panel)-len(rows))/len(rows):.1f}s", flush=True)

    launched = await asyncio.gather(*(serve(*slot) for slot in visits), return_exceptions=True)
    drained = await asyncio.gather(*tails, return_exceptions=True)
    finish = now()
    after = await counters(client)
    failures = [r for r in launched + drained if isinstance(r, BaseException)]
    if failures:
        raise RuntimeError(f"{len(failures)} 个时延请求失败，区块需重跑，异常类型 "
                           f"{type(failures[0]).__name__}") from None
    return dict(task=task, session=session, start_ns=start, drained_ns=finish,
                utc_start_ns=utc_start_ns, rows=rows, counters_before=before, counters_after=after)
