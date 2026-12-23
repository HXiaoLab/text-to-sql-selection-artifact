"""Generator and read-only executor shared by the timed and Spider reuse runs."""

import argparse
import json
import math
import re
import sqlite3
import struct
from contextlib import closing
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from time import monotonic, perf_counter_ns
from types import SimpleNamespace

from snapshot20 import fixed, permit, read, sha, write

REV = "c03e6d358207e414f1eca0bb1891e29f1db0e242"

GEN_REV = "aedcc2d42b622764e023cf882b6652e646b95671"
INPUT = "76fe9995aeae532b572aab006df4fedaed29e96a8cfb5db7ddc2ad080e0ab05b"
HEAD = "<|im_start|>system\nYou are Qwen, created by Alibaba Cloud. You are a helpful assistant.<|im_end|>\n<|im_start|>user\n"
TAIL = "<|im_end|>\n<|im_start|>assistant\n"
FENCE = re.compile(r"\x60\x60\x60(?:sqlite|sql)?[ \t]*\n?(.*?)\x60\x60\x60", re.I | re.S)
START = re.compile(r"^(?:(?:--[^\n]*(?:\n|$)|/\*.*?\*/)\s*)*(?:select|with)\b", re.I | re.S)


def packed(o):
    return json.dumps(
        o, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode()


def stamp(o):
    return sha256(packed(o)).hexdigest()


def prompt(t):
    h = ("\nHint: " + t["hint"]) if t["hint"] else ""
    return (
        HEAD
        + (
            "Write one SQLite SELECT query to answer the question. Use only the tables and columns "
            "in the schema. Return just the SQL, without Markdown or an explanation.\n\n"
            "Database schema (PK marks key columns and arrows indicate foreign keys):\n"
            + t["schema"]
            + "\n\nQuestion: "
            + t["question"]
            + h
        )
        + TAIL
    )


def extract(s):
    m = FENCE.search(s)
    return (m[1] if m else s).strip()


def permit_fixed(action, a, b, *args):
    if action == sqlite3.SQLITE_FUNCTION and str(b).lower() in {
        "random",
        "randomblob",
        "changes",
        "last_insert_rowid",
        "total_changes",
        "sqlite_source_id",
        "sqlite_version",
        "current_time",
        "sqlite_compileoption_get",
    }:
        return sqlite3.SQLITE_DENY
    return permit(action, a, b, *args)


def execute_one(db, sql):
    if not START.match(sql):
        return {"status": "format"}
    deadline = monotonic() + 5
    db.set_authorizer(permit_fixed)
    db.set_progress_handler(lambda: monotonic() > deadline, 5000)
    try:
        cur = db.execute(fixed(sql))
        if not cur.description:
            return {"status": "format"}
        width = len(cur.description)
        h = sha256(struct.pack(">I", width))
        n = 0
        preview = []
        for row in cur:
            n += 1
            if n > 200000:
                return {"status": "row_cap"}
            if monotonic() > deadline:
                return {"status": "timeout"}
            h.update(repr(tuple((type(x).__name__, x) for x in row)).encode() + b"\n")
            if n <= 20:
                preview.append(repr(row))
        if monotonic() > deadline:
            return {"status": "timeout"}
        while len(preview) > 1 and len(", ".join(preview)) > 638:
            preview.pop()
        shown = "[" + ", ".join(preview) + "]"
        if len(shown) > 640:
            shown = shown[:636] + "...]"
        return dict(
            status="ok",
            stamp=h.hexdigest(),
            n=n,
            preview=f"Rows: {n}, Columns: {width if n else 0}, Results: {shown}",
        )
    except (sqlite3.Error, ValueError, OverflowError) as e:
        if monotonic() >= deadline:
            return {"status": "timeout"}
        return {"status": getattr(e, "sqlite_errorname", "bad_query")}
    finally:
        db.set_progress_handler(None, 0)
        db.set_authorizer(None)


def materialize(database, draws, previous=None):
    with closing(read(database)) as db:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 8_000_000)
        db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 150)
        db.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 20)
        db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 65536)
        cache = {} if previous is None else {e["sql"]: e for e in previous}
        for text in draws:
            if text not in cache:
                cache[text] = dict(sql=text, **execute_one(db, text))
    usable = []
    g = []
    found = {}
    for i, item in enumerate(cache.values()):
        if item["status"] == "ok":
            usable.append(i)
            g.append(found.setdefault(item["stamp"], len(g)))
    index = {text: i for i, text in enumerate(cache)}
    return dict(raw=[index[s] for s in draws], choices=list(cache.values()), ids=usable, g=g)


def choose(g, ask, priority, clock=perf_counter_ns):
    """Observe display on the exact same pass that goes on to choose SQL."""
    from possible import feasible

    start = clock()
    n = len(g)
    assert n > 0
    entry = len(set(g)) == 1
    first = clock() - start if entry else None
    sql0 = 0 if entry else None
    stop = 0 if entry else None
    left = set(combinations(range(n), 2))
    wins = [0] * n
    losses = [0] * n
    trace = []
    while True:
        possible = feasible(n, wins, (e for e in left for _ in (0, 1)))
        if first is None and len({g[i] for i in possible}) == 1:
            sql0 = possible[0]
            stop = len(trace)
            first = clock() - start
        if len(possible) == 1:
            selected = possible[0]
            end = clock() - start
            assert first is not None and g[sql0] == g[selected] and first <= end
            return dict(
                priority=int(priority),
                G=2 * stop,
                R=2 * len(trace),
                offered=sql0,
                selected=selected,
                G_ns=first,
                R_ns=end,
                trace=trace,
            )
        cross = priority and any(g[a] != g[b] for a, b in left)
        order = sorted(range(n), key=losses.__getitem__)
        for a, b in combinations(order, 2):
            i, j = min(a, b), max(a, b)
            if (i, j) in left and (not cross or g[i] != g[j]):
                break
        else:
            raise AssertionError("unavailable comparison")
        left.remove((i, j))
        k = ask(i, j)
        assert k in (0, 1, 2)
        trace.append([i, j, k])
        wins[i] += k
        wins[j] += 2 - k
        losses[i] += 2 - k
        losses[j] += k


def compare_text(t, choices, i, j):
    a, b = choices[i], choices[j]
    return (
        HEAD
        + t["template"].format(
            t["schema"],
            t["question"],
            t["hint"],
            a["sql"],
            a["preview"],
            b["sql"],
            b["preview"],
        )
        + TAIL
    )


def ask_for(t, mat, tok, predict):
    texts = [mat["choices"][i] for i in mat["ids"]]

    def ask(i, j):
        prompts = [compare_text(t, texts, k, l) for k, l in ((i, j), (j, i))]
        inputs = [tok.encode(x, add_special_tokens=False).ids for x in prompts]
        assert max(map(len, inputs)) < 32768
        a, b = predict(inputs)
        assert math.isfinite(a) and math.isfinite(b)
        return int(a >= 0) + int(b < 0)

    return ask


def sample(t, theta, part, model, tok, torch):
    key = f"rg20-gen|{t['corpus']}|{t['qid']}|{theta}|{part}"
    seed = int.from_bytes(sha256(key.encode()).digest()[:4], "big")
    torch.manual_seed(seed)
    source = tok.encode(prompt(t), add_special_tokens=False).ids
    x = torch.tensor([source], device="cuda")
    with torch.inference_mode():
        y = model.generate(
            input_ids=x,
            attention_mask=torch.ones_like(x),
            do_sample=True,
            num_return_sequences=8,
            max_new_tokens=192,
            temperature=theta / 10,
            top_p=0.95,
            top_k=0,
            repetition_penalty=1.0,
            eos_token_id=[151645, 151643],
            pad_token_id=151643,
            num_beams=1,
            use_cache=True,
            return_dict_in_generate=False,
        )
    ids = y[:, len(source) :].tolist()
    n = [next((a + 1 for a, k in enumerate(z) if k in {151643, 151645}), len(z)) for z in ids]
    capped = [int(len(z) == 192 and not any(k in (151643, 151645) for k in z)) for z in ids]
    return tok.decode_batch(ids, skip_special_tokens=True), dict(
        seed=seed, nt=len(source), lengths=n, capped=capped
    )


def observe(t, theta, model, tok, predict, jtok, torch):
    """The separate eight-draw Spider sample in Section 6."""
    torch.cuda.synchronize()
    start = perf_counter_ns()
    raw, info = sample(t, theta, 0, model, tok, torch)
    torch.cuda.synchronize()
    sampled = perf_counter_ns()
    draws = [extract(x) for x in raw]
    mat = materialize(t["path"], draws)
    built = perf_counter_ns()
    ask = ask_for(t, mat, jtok, predict)
    passes = []
    if mat["ids"]:
        first = t["cross_first"] ^ (t["temp_first"] != theta)
        for priority in (first, 1 - first):
            torch.cuda.synchronize()
            passes.append(choose(mat["g"], ask, priority))
    matrix = {}
    for branch in passes:
        for i, j, k in branch["trace"]:
            matrix.setdefault((i, j), k)
    digits = []
    for i, j in combinations(range(len(mat["g"])), 2):
        k = matrix[i, j] if (i, j) in matrix else ask(i, j)
        digits.append(str(k))
    return dict(
        corpus=t["corpus"],
        qid=t["qid"],
        db=t["db"],
        theta=theta,
        **info,
        **mat,
        gen_ns=sampled - start,
        exec_ns=built - sampled,
        passes=passes,
        points="".join(digits),
    )


def bind_fit(adapter):
    # Allow new fits, but require the selected checkpoint of the primary seed.
    model_file = adapter / "adapter_model.safetensors"
    receipt = json.loads((adapter.parent / "done.json").read_bytes())
    h = sha(model_file)
    assert receipt["identity"]["seed"] == 20261219
    assert receipt["selected"]["sha256"] == h
    return h


def spider(args):
    import os

    import torch
    from causal import load_base, load_qwen
    from tokenizers import Tokenizer

    os.umask(0o077)
    torch.set_num_threads(2)
    assert sha(args.inputs / "input.json") == INPUT
    spec = json.loads((args.inputs / "input.json").read_bytes())
    assert all(
        sha(args.inputs / k) == v for k, v in spec["images"].items() if k.startswith("spider/")
    )
    args.dest.mkdir(parents=True, exist_ok=True)
    identity = bind_fit(args.adapter)
    gtok = Tokenizer.from_file(str(args.generator / "tokenizer.json"))
    jtok = Tokenizer.from_file(str(args.judge / "tokenizer.json"))
    model = load_base(args.generator, GEN_REV).eval()
    predict = load_qwen(SimpleNamespace(model=args.judge, revision=REV, adapter=args.adapter))
    for t in spec["items"]:
        if t["corpus"] != "spider":
            continue
        key = "spider/" + t["db"] + ".sqlite"
        t.update(path=args.inputs / key, schema=spec["schemas"][key], template=spec["template"])
        for theta in (t["temp_first"], 12 - t["temp_first"]):
            path = args.dest / ("spider-%04d-%s-08.json" % (t["qid"], theta))
            if path.exists():
                obj = json.loads(path.read_bytes())
                assert obj["identity"] == identity and obj["sha"] == stamp(obj["data"])
                continue
            row = observe(t, theta, model, gtok, predict, jtok, torch)
            write(
                path,
                dict(
                    identity=identity, sha=stamp(row), data=row, gpu=torch.cuda.get_device_name(0)
                ),
            )
            print(path.name, flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    ap = argparse.ArgumentParser(description="Spider eight-draw lists for Section 6")
    for k in ("inputs", "generator", "judge", "adapter", "dest"):
        ap.add_argument(k, type=Path)
    spider(ap.parse_args())
