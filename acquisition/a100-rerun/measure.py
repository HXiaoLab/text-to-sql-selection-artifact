"""Matrix acquisition, live event-driven Copeland service and fixed-load accounting."""
import asyncio
from collections import Counter
from contextlib import contextmanager
from itertools import product
import json
import math
import os
import random
import time
import uuid

from panel import compact, digest, edges
from possible import feasible
from functools import lru_cache
from server import now, outfile, sha_file

ARMS = ("full", "source-G", "source-R", "cross-G", "cross-R")


def progress(name, done, total, start):
    count = 16 * done // total
    elapsed = (now() - start) / 1e9
    eta = elapsed * (total - done) / done if done else 0
    print(f"[Requests] {name} [{'#' * count}{'.' * (16 - count)}] {done}/{total} "
          f"elapsed {elapsed:.1f}s · estimated time left in this block {eta:.1f}s", flush=True)


class Attempt:
    def __init__(self, root):
        self.root = root
        self.path = root / ("attempt-" + uuid.uuid4().hex)
        self.path.mkdir(parents=True)
        self.events = (self.path / "events.jsonl").open("x", buffering=1)
        self.salt = uuid.uuid4().hex + uuid.uuid4().hex

    def record(self, kind, **data):
        self.events.write(compact(dict(event=kind, **data)) + "\n")

    def commit(self, result):
        self.events.flush()
        os.fsync(self.events.fileno())
        self.events.close()
        outfile(self.path / "result.json", result)
        hashes = {p.name: sha_file(p) for p in self.path.iterdir() if p.is_file() and p.suffix in (".jsonl",".json")}
        outfile(self.root / "complete.json", dict(attempt=self.path.name, sha256=hashes))


def completed(root):
    path = root / "complete.json"
    if not path.is_file():
        return None
    state = json.loads(path.read_bytes())
    attempt = root / state["attempt"]
    if any(sha_file(attempt / p) != h for p, h in state["sha256"].items()):
        raise ValueError(f"checkpoint checksum failed: {root}")
    return json.loads((attempt / "result.json").read_bytes())


@contextmanager
def attempt(root):
    a = Attempt(root)
    try:
        a.record("start", utc_ns=time.time_ns(), monotonic_ns=now(), cache_namespace=a.salt)
        yield a
    except BaseException as exc:
        if not a.events.closed:
            a.record("interrupted", detail=repr(exc), time_ns=now())
        raise
    finally:
        a.events.close()


async def measurement(client, ps, rev, a, salt=None):
    ids = [p["id"] for p in ps]
    hashes = [p["reverse_sha256" if rev else "prompt_sha256"] for p in ps]
    issue = now()
    a.record("submitted", pair_ids=ids, prompt_sha256=hashes, reverse=rev, time_ns=issue)
    try:
        res = await client.ask([p["reverse" if rev else "prompt"] for p in ps], salt or a.salt)
    except Exception as exc:
        a.record("http_error", pair_ids=ids, detail=repr(exc), time_ns=now())
        raise
    indices = [p[("b" if label == "A" else "a") if rev else label.lower()]
               for p, label in zip(ps, res["labels"], strict=True)]
    a.record("received", pair_ids=ids, winners=indices, **res)
    return indices, res


def trace(panel, repeat, rate):
    order = sorted(panel, key=lambda q: q.qid)
    rnd = random.Random(20261209 + repeat)
    rnd.shuffle(order)
    # Spacings are jittered and normalized to match the offered rate.
    gaps = [rnd.uniform(0.5, 1.5) for _ in order[1:]]
    scale = ((len(order) - 1) / rate / sum(gaps)) if rate and gaps else 0
    position = 0.0
    rows = []
    for i, q in enumerate(order):
        if i:
            position += gaps[i - 1] * scale
        rows.append(dict(question=q.qid, db=q.db, offset_ns=round(position * 1e9)))
    return rows


def quantile(values, q):
    s = sorted(values)
    at = q * (len(s) - 1)
    return s[math.floor(at)] + (s[math.ceil(at)] - s[math.floor(at)]) * (at % 1)


@lru_cache(maxsize=200000)
def champions(n, state):
    wins=[0]*n
    pending=[]
    pairs=edges(n)
    k=2 if pairs and len(state)==2*len(pairs) else 1
    assert len(state)==len(pairs)*k
    for z, val in enumerate(state):
        i,j=pairs[z//k]
        if val:
            wins[i if val==1 else j]+=1
        else:
            pending.append((i,j))
    return feasible(n,wins,pending)


async def deliver(q, arm, width, client, a, canonical, oracle, tails):
    n = len(q.texts)
    dual = n>1 and len(q.pairs)==n*(n-1)
    state = [0] * len(q.pairs)
    order = list(range(len(q.pairs)))
    if arm.startswith("cross"):
        order.sort(key=lambda k: q.labels[q.pairs[k]["i"]] == q.labels[q.pairs[k]["j"]])
    cursor = 0
    pending = {}
    seen = []
    while True:
        options = champions(n, tuple(state))
        if arm == "full":
            stop = len(seen) == len(order)
        elif arm.endswith("-G"):
            stop = len({q.labels[k] for k in options}) == 1
        else:
            stop = len(options) == 1
        if stop:
            selected = min(options)
            sql = q.texts[selected]
            tails.extend(pending)
            return dict(selected=selected, delivered_sql=sql, possible=sorted(options),
                        observed_before_delivery=seen, submitted=cursor, outstanding=cursor - len(seen),
                        matrix_champion=oracle, same_literal=(selected == oracle),
                        same_result=(q.labels[selected] == q.labels[oracle]))
        while cursor < len(order) and len(pending) < width:
            k = order[cursor]
            p = q.pairs[k]
            task = asyncio.create_task(measurement(client, [p], False, a))
            pending[task] = k
            cursor += 1
        done, _ = await asyncio.wait(pending, return_when=asyncio.ALL_COMPLETED if dual else asyncio.FIRST_COMPLETED)
        # Commit actual responses in received order; after each, immediately recheck.
        for task in sorted(done, key=lambda t: t.result()[1]["client_observed_ns"] if not t.exception() else -1):
            k = pending.pop(task)
            try:
                ws, detail = task.result()
            except Exception:
                tails.extend(pending)
                raise
            p = q.pairs[k]
            w = ws[0]
            state[k] = 1 if w == p["i"] else -1
            seen.append(dict(pair=p["id"], winner=w, received_ns=detail["client_observed_ns"],
                             differs_from_matrix=w != canonical[p["id"]]["winner"]))
            if dual:  # Paired barrier, both directions are already paid.
                continue
            feasible = champions(n, tuple(state))
            if not dual and ((arm.endswith("-G") and len({q.labels[i] for i in feasible}) == 1) or
                    (arm.endswith("-R") and len(feasible) == 1)):
                break


def peak_between(spans):
    # Finish existing work before counting an arrival at the identical timestamp.
    changes = sorted((ts, delta) for start, end in spans if end > start
                     for ts, delta in ((start, 1), (end, -1)))
    active = highest = 0
    for _, delta in changes:
        active += delta
        highest = max(highest, active)
    return highest


async def live_cell(client, panel, canonical, oracles, base, name, arm, width, repeat, rate, clients):
    root = base / name
    previous = completed(root)
    if previous is not None:
        return previous
    qs = {q.qid: q for q in panel}
    visits = trace(panel, repeat, rate)
    with attempt(root) as a:
        outfile(a.path / "trace.json", dict(rate_qps=rate, max_active_questions=clients, visits=visits))
        await client.metrics(a.path / "metrics-before.txt")
        sem = asyncio.Semaphore(clients)
        start = now()
        tails = []
        arrivals = []

        async def serve(slot):
            q = qs[slot["question"]]
            target = start + slot["offset_ns"]
            if rate:
                await asyncio.sleep(max(0, (target - now()) / 1e9))
            arrived = now()
            async with sem:
                admitted = now()
                a.record("admit", question=q.qid, db=q.db, planned_ns=target, arrived_ns=arrived,
                         admitted_ns=admitted)
                delivery = await deliver(q, arm, width, client, a, canonical, oracles[q.qid], tails)
                delivery["delivery_ns"] = now()
            delivery["sql_sha256"] = digest(delivery.pop("delivered_sql").encode())
            # With no offered rate, launchers fill the next free closed-loop client.
            latency_origin = target if rate else admitted
            row = dict(question=q.qid, db=q.db, arrival_ns=arrived, planned_ns=target, admitted_ns=admitted,
                       latency_ms=(delivery["delivery_ns"] - latency_origin) / 1e6, **delivery)
            a.record("delivered", **row)
            arrivals.append(row)
            if len(arrivals) % 8 == 0 or len(arrivals) == len(panel):
                progress(name, len(arrivals), len(panel), start)
        result = await asyncio.gather(*(serve(v) for v in visits), return_exceptions=True)
        leftover = await asyncio.gather(*tails, return_exceptions=True)
        drained = now()
        await client.metrics(a.path / "metrics-after.txt")
        failures = [repr(x) for x in [*result, *leftover] if isinstance(x, BaseException)]
        if failures:
            raise RuntimeError(f"{len(failures)} HTTP/service failures, first: {failures[0]}")
        times = [s["latency_ms"] for s in arrivals]
        last = max(s["delivery_ns"] for s in arrivals)
        events = [json.loads(line) for line in (a.path / "events.jsonl").read_bytes().splitlines()]
        calls = [evt for evt in events if evt["event"] == "received"]
        paid = sum(r["submitted"] for r in arrivals)
        if len(calls) != paid or len(arrivals) != len(panel):
            raise ValueError("paid accounting mismatch")
        submitted = [v["pair_ids"][0] for v in calls]
        drift = sum(c["winners"][0] != canonical[p]["winner"] for c, p in zip(calls, submitted))
        last_target = start + visits[-1]["offset_ns"]
        summary = dict(name=name, profile_questions=len(panel), arm=arm, width=width, repeat=repeat,
                       cache=client.cache, max_active_questions=clients, offered_qps=rate,
                       time_start_ns=start, last_delivery_ns=last, all_paid_drained_ns=drained,
                       question_rate_delivered=len(panel)*1e9/(last-start),
                       question_rate_drained=len(panel)*1e9/(drained-start), http_requests=paid,
                       model_judgments=paid, http_rate_drained=paid*1e9/(drained-start),
                       prompt_tokens=sum(c["usage"]["prompt_tokens"] for c in calls),
                       completion_tokens=sum(c["usage"]["completion_tokens"] for c in calls),
                       observed_judgment_drift=drift, paid_beyond_decision=sum(r["outstanding"] for r in arrivals),
                       successful_questions=len(arrivals),
                       peak_waiting_questions=(peak_between((r["planned_ns"], r["admitted_ns"]) for r in arrivals)
                                               if rate else None),
                       peak_offered_not_delivered=(peak_between((r["planned_ns"], r["delivery_ns"]) for r in arrivals)
                                                  if rate else None),
                       delivered_by_last_offered_arrival=(sum(r["delivery_ns"] <= last_target for r in arrivals)
                                                          if rate else None),
                       latency_ms_mean=sum(times)/len(times),latency_ms_p99=quantile(times,.99),
                       latency_ms_p50=quantile(times, .5),
                       latency_ms_p95=quantile(times, .95),
                       max_late_arrival_ms=max((r["arrival_ns"]-r["planned_ns"])/1e6 for r in arrivals),
                       max_wait_for_client_ms=max((r["admitted_ns"]-r["arrival_ns"])/1e6 for r in arrivals),
                       matching_literal=sum(s["same_literal"] for s in arrivals),
                       matching_result=sum(s["same_result"] for s in arrivals),
                       contract_mismatches=sum(not s["same_result" if arm.endswith("-G") else "same_literal"]
                                               for s in arrivals))
        a.commit(summary)
        return summary
