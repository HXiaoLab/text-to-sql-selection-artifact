"""DPC schema prompts on the local vLLM service. Only exhaustive trials enter the repeatability check."""

import argparse
import asyncio
import csv
import gzip
import http.client
import json
import os
import random
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

from prepare import BIRD, SUFFIX, USER, compact, sha

ALIAS = "bird-local-judge"
SEED = 20261204
now = time.perf_counter_ns


def check(ok, message):
    if not ok:
        raise ValueError(message)


def spec(q, model, name):
    return dict(
        model=model,
        panel=name,
        qid=q.qid,
        db=q.db,
        n=q.size,
        inputs=sha(compact([sha(s.encode()) for s in prompt_list(q, model)]).encode()),
    )


class Client:
    def __init__(self, port, token_ids, cache):
        self.port = port
        self.token_ids = token_ids
        self.cache = cache
        self.local = threading.local()

    def _http(self, method, path, data=None):
        conn = getattr(self.local, "conn", None)
        # Recycle idle transports before a submission. Never replay a sent request.
        if conn is not None and time.monotonic() - self.local.last > 3.0:
            conn.close()
            conn = None
        if conn is None:
            conn = self.local.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        try:
            conn.request(method, path, body=data, headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            raw = resp.read()
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status}: {raw.decode(errors='replace')[:800]}")
            self.local.last = time.monotonic()
            return raw
        except Exception:
            conn.close()
            self.local.conn = None
            raise

    async def ask(self, prompts, salt):
        req = dict(
            model=ALIAS,
            prompt=prompts if len(prompts) > 1 else prompts[0],
            max_tokens=1,
            n=1,
            temperature=0,
            seed=SEED,
            add_special_tokens=False,
            allowed_token_ids=self.token_ids,
        )
        if self.cache:
            req["cache_salt"] = salt
        body = compact(req).encode()

        def send():
            start = now()
            raw = self._http("POST", "/v1/completions", body)
            return start, now(), json.loads(raw)

        issue = now()
        start, finish, result = await asyncio.to_thread(send)
        choices = sorted(result["choices"], key=lambda c: c["index"])
        labels = [c["text"] for c in choices]
        usage = result["usage"]
        if (
            [c["index"] for c in choices] != list(range(len(prompts)))
            or any(s not in ("A", "B") for s in labels)
            or usage["completion_tokens"] != len(prompts)
            or usage["prompt_tokens"] < len(prompts)
            or result["model"] != ALIAS
        ):
            raise ValueError(f"invalid one-token response: {result!r}")
        return dict(
            issue_ns=issue,
            http_start_ns=start,
            http_done_ns=finish,
            client_observed_ns=now(),
            response_id=result["id"],
            usage=usage,
            labels=labels,
            finish_reasons=[c.get("finish_reason") for c in choices],
        )


def native(raw, model):
    if model != "phi":
        return raw
    header = "<|im_start|>system\n"
    check(raw.startswith(header) and raw.endswith(SUFFIX), "ChatML envelope")
    system, user = raw[len(header) : -len(SUFFIX)].split(USER, 1)
    return (
        "<|im_start|>system<|im_sep|>" + system + "<|im_end|>"
        "<|im_start|>user<|im_sep|>" + user + "<|im_end|><|im_start|>assistant<|im_sep|>"
    )


def prompt_list(q, model):
    return [native(p[key], model) for p in q.pairs for key in ("prompt", "reverse")]


def tokencheck(tok, raw, model):
    h = "<|im_start|>system\n"
    system, user = raw[len(h) : -len(SUFFIX)].split(USER, 1)
    expected = tok.apply_chat_template(
        [dict(role="system", content=system), dict(role="user", content=user)],
        tokenize=False,
        add_generation_prompt=True,
    )
    check(native(raw, model) == expected, "chat template mismatch")


def unpack(q, meta, row):
    check(row["input"] == meta, "input mismatch")
    check(len(row["observations"]) == 2 * len(q.pairs), "partial matrix")
    result = []
    for j, p in enumerate(q.pairs):
        pair = []
        for k, rev in enumerate((False, True)):
            a = row["observations"][2 * j + k]
            check(
                a["label"] in ("A", "B")
                and 0 < a["tokens"] <= 8191
                and a["elapsed_ns"] >= 0
                and a["ordinal"] == 2 * j + k,
                "invalid response",
            )
            pair.append(p["a" if (a["label"] == "A") != rev else "b"])
        result.append(pair)
    check(result == row["wins"], "orientation drift")
    return result


async def collect(client, q, model, name, session, salt, gate, tokenizer=None):
    prompts = prompt_list(q, model)
    # Fast byte bound for the byte-level tokenizers, exact length on larger inputs.
    if tokenizer is not None:
        for s in prompts:
            if len(s.encode()) >= 8192:
                check(
                    len(tokenizer.encode(s, add_special_tokens=False)) < 8192,
                    "input exceeds context, no truncation",
                )

    async def ask(i, s):
        async with gate:
            ans = await client.ask([s], salt)
        check(len(ans["labels"]) == 1 and ans["usage"]["completion_tokens"] == 1, "bad output")
        return dict(
            ordinal=i,
            label=ans["labels"][0],
            tokens=ans["usage"]["prompt_tokens"],
            elapsed_ns=ans["client_observed_ns"] - ans["issue_ns"],
        )

    obs = await asyncio.gather(*(ask(i, s) for i, s in enumerate(prompts)))
    wins = [
        [p[obs[2 * j]["label"].lower()], p["b" if obs[2 * j + 1]["label"] == "A" else "a"]]
        for j, p in enumerate(q.pairs)
    ]
    row = dict(
        input=spec(q, model, name),
        observations=obs,
        wins=wins,
        session=session,
        utc_ns=time.time_ns(),
    )
    unpack(q, row["input"], row)
    return row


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


def load(inputs):
    with gzip.open(inputs, "rt") as f:
        questions = [SimpleNamespace(**z) for z in map(json.loads, f)]
    assert len(questions) == 500 and sum(len(q.pairs) for q in questions) == 4138
    assert sorted(q.held for q in questions if q.held is not None) == list(range(132))
    for q in questions:
        assert [(p["i"], p["j"]) for p in q.pairs] == list(combinations(range(q.size), 2))
        for p in q.pairs:
            for k in ("prompt", "reverse"):
                assert sha(p[k].encode()) == p[k + "_sha256"]
    return questions


async def matrix(questions, out, model, client, tokenizer):
    gate = asyncio.Semaphore(32)
    salt = uuid.uuid4().hex
    tokencheck(tokenizer, next(p for q in questions for p in prompt_list(q, "q7")), model)

    async def process(q):
        path = out / f"q{q.qid:05}.json"
        if not path.is_file():
            result = await collect(client, q, model, "dpc", salt, salt, gate, tokenizer)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(compact(result))
            tmp.replace(path)
        return unpack(q, spec(q, model, "dpc"), json.loads(path.read_bytes()))

    with gzip.open(BIRD, "rt") as f:
        labels = {q["qid"]: q["groups"] for q in map(json.loads, f) if q["panel"] == "DPC"}
    # Project the all-candidate matrix onto successful Mini-Dev candidates only.
    results = {}
    for start in range(0, len(questions), 8):
        chunk = questions[start : start + 8]
        rows = await asyncio.gather(*(process(q) for q in chunk))
        for q, row in zip(chunk, rows, strict=True):
            if q.held is not None:
                continue
            g = labels[q.qid]
            if all(x is None for x in g):
                continue
            results[q.qid] = "".join(
                str(w.count(p["i"]))
                for w, p in zip(row, q.pairs, strict=True)
                if g[p["i"]] is not None and g[p["j"]] is not None
            )
    assert len(results) == 343
    (out / "points.json").write_text(compact(results))


async def repeat(questions, out, trial, client):
    panel = sorted((q for q in questions if q.held is not None), key=lambda q: q.held)
    by_id = {q.qid: q for q in panel}
    pairs = [p for q in panel for p in q.pairs]
    assert len(pairs) == 1129
    for choose in (min, max):
        await client.ask(
            [choose(pairs, key=lambda p: len(p["prompt"].encode()))["prompt"]], uuid.uuid4().hex
        )

    # Two presentations of the same pair are issued together. Both complete
    # before advancing to the next pair. Full uses no execution labels.
    async def run_round(r):
        sem = asyncio.Semaphore(8)
        salt = uuid.uuid4().hex
        visits = trace(panel, r + 1 if r else 0, 3.427217394028075 if r else None)
        start = now()

        async def serve(visit):
            q = by_id[visit["question"]]
            if r:
                await asyncio.sleep(max(0, (start + visit["offset_ns"] - now()) / 1e9))
            async with sem:
                wins = [0] * q.size
                for p in q.pairs:
                    a, b = await asyncio.gather(
                        client.ask([p["prompt"]], salt), client.ask([p["reverse"]], salt)
                    )
                    wins[p["a" if a["labels"] == ["A"] else "b"]] += 1
                    wins[p["b" if b["labels"] == ["A"] else "a"]] += 1
                return trial, r, q.qid, q.db, wins.index(max(wins))

        return await asyncio.gather(*(serve(v) for v in visits))

    await run_round(0)
    path = out / f"session-{trial}.csv"
    if path.exists():
        raise FileExistsError(path)
    with path.with_suffix(".part").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["session", "round", "question", "db", "selected"])
        for r in range(1, 9):
            writer.writerows(sorted(await run_round(r)))
            handle.flush()
            print("Finished session", trial, "round", r, flush=True)
    path.with_suffix(".part").replace(path)


async def main(args):
    questions = load(args.inputs)
    if args.check_only:
        print("500 DPC lists, including 132 held out for repeatability")
        return
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(
        args.weights, local_files_only=True, trust_remote_code=False
    )
    assert [tok.encode(c, add_special_tokens=False) for c in ("A", "B")] == [[32], [33]]
    client = Client(args.port, [32, 33], True)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.session:
        assert args.model == "q14"
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=64))
        await repeat(questions, args.out, args.session, client)
    else:
        await matrix(questions, args.out, args.model, client, tok)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs", type=Path)
    p.add_argument("model", choices=("q7", "q14", "q32", "phi"))
    p.add_argument("weights", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--session", type=int, choices=(1, 2))
    p.add_argument("--check-only", action="store_true")
    asyncio.run(main(p.parse_args()))
