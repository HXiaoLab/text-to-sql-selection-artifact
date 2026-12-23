"""Collect the four GradeSQL passes. Keep and validate complete blocks."""

import argparse
import gzip
import itertools
import json
import math
import os
import random
import struct
import sys
import tempfile
import time
from hashlib import sha256
from pathlib import Path


def check(ok, message):
    if not ok:
        raise ValueError(message)


PACK_HASH = "ae4d7fca8b8dd0ebf1d3dbb1811fbe5c8bc5376ab6e1347fbba8f7073d88a909"
BASE = "dbdd444b3233a3decb600547c8d3cda0e0118c7cfe8085b68a05c519b0e80b01"
ADAPTER = "18464fc6679d9a52a5f6a0252ead20e9f613a7947f60b2f2dabf65e64980c636"
CONFIG = "50e21e1921cd6ae2a487522ff20bf355b02590d4782105a96740acedff331644"
YES, NO = 7414, 2308
SMOKE = (158, 442, 1121)
COUNT = 1534
EXPECTED = 7895


def digest(data):
    return sha256(data).hexdigest()


def dumps(x):
    return json.dumps(
        x, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()


def atomic(p, x):
    temp = p.with_suffix(".tmp")
    with temp.open("wb") as f:
        f.write(dumps(x) + b"\n")
        f.flush()
        os.fsync(f.fileno())
    temp.replace(p)


def bind(p, x):
    if p.is_file():
        if json.loads(p.read_bytes()) != x:
            raise ValueError("Saved inputs or settings differ. Choose a new output directory.")
    else:
        atomic(p, x)


def token_ids(q, k):
    return q["prefix"] + q["items"][k][2]


def seed(h):
    return int(h[:8], 16) % 2147483647


def leading(q):
    tier = max(s[1] for s in q["slots"])
    first = {}
    for j, (k, t, y) in enumerate(q["slots"]):
        if t == tier:
            first.setdefault(k, j)
    return tier, first


def check_pack(path):
    raw = gzip.decompress(path.read_bytes())
    assert digest(raw) == PACK_HASH
    data = json.loads(raw)
    assert (data["yes"], data["no"]) == (YES, NO)
    qs = data["rows"]
    assert len(qs) == COUNT
    n = top = longest = 0
    for i, q in enumerate(qs):
        assert q["q"] == i and len(q["slots"]) == 8
        klist = list(dict.fromkeys(s[0] for s in q["slots"]))
        assert klist == list(range(len(q["items"])))
        assert len(set(tuple(s) for s in q["slots"])) == len(klist)
        assert len({x[0] for x in q["items"]}) == len({x[1] for x in q["items"]}) == len(klist)
        for k, (h, sql, suffix) in enumerate(q["items"]):
            ids = token_ids(q, k)
            assert digest(struct.pack(f"<{len(ids)}I", *ids)) == h and len(sql) == 64
            longest = max(longest, len(ids))
            n += 1
        tier, first = leading(q)
        assert tier in (0, 1, 2)
        top += len(first)
    assert (n, top, longest) == (8458, EXPECTED, 5484)
    return qs, dict(
        questions=COUNT,
        slots=8 * COUNT,
        verified_input_keys=n,
        target_scores=top,
        max_prompt_tokens=longest,
        input_sha256=PACK_HASH,
    )


def open_model(scratch, out, base, adapter):
    import hashlib
    import importlib.metadata

    import torch
    from loader import load
    from native_scalar import score
    from transformers import AutoTokenizer, BatchEncoding

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required.")
    device = dict(
        device=torch.cuda.get_device_name(0),
        visible_devices=torch.cuda.device_count(),
        memory_bytes=torch.cuda.get_device_properties(0).total_memory,
        compute_capability=list(torch.cuda.get_device_capability(0)),
    )
    check(device["visible_devices"] == 1, "Make one GPU visible")
    for p, h in (
        (base / "model.safetensors", BASE),
        (adapter / "adapter_model.safetensors", ADAPTER),
        (adapter / "adapter_config.json", CONFIG),
    ):
        with p.open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == h
    tok = AutoTokenizer.from_pretrained(base, local_files_only=True)
    assert [tok.convert_tokens_to_ids(t) for t in ("ĠYes", "ĠNo")] == [YES, NO]
    model, placement = load(base, adapter, scratch)
    assert model.dtype == torch.float16 and all(v == 0 for v in placement.values())
    versions = {
        k: importlib.metadata.version(k)
        for k in ("torch", "transformers", "tokenizers", "peft", "accelerate", "safetensors")
    }
    decoding = {
        k: getattr(model.generation_config, k)
        for k in (
            "bos_token_id",
            "eos_token_id",
            "pad_token_id",
            "do_sample",
            "temperature",
            "top_k",
            "top_p",
            "repetition_penalty",
        )
    }
    record = dict(
        versions=versions,
        python=list(sys.version_info[:3]),
        cuda=torch.version.cuda,
        **device,
        precision=16,
        decoding=decoding,
    )
    ident = dict(
        code_sha256=digest(
            b"".join(
                Path(__file__).with_name(n).read_bytes()
                for n in ("collect.py", "loader.py", "native_scalar.py")
            )
        ),
        input_sha256=PACK_HASH,
        base_sha256=BASE,
        adapter_sha256=ADAPTER,
        config_sha256=CONFIG,
        environment_sha256=digest(dumps(record)),
        environment=record,
    )
    bind(out / "identity.json", ident)

    def forward(ids, h):
        x = torch.tensor([ids], dtype=torch.long, device="cuda")
        inp = BatchEncoding({"input_ids": x, "attention_mask": torch.ones_like(x)})
        return score(model, inp, YES, NO, seed(h))

    return forward, ident


ARMS = ("Full", "R", "Entry", "G")


def schedule(smoke):
    order = list(ARMS)
    rng = random.Random(20261212)
    rng.shuffle(order)
    # Williams design, balanced positions and immediate predecessors.
    for r in range(1 if smoke else 4):
        for pos, i in enumerate((0, 1, 3, 2)):
            yield (r + 1, pos + 1, order[(i + r) % 4])


def group(q, first, tier, k):
    return q["slots"][first[k]][2] if tier else k


def decide(q, arm, forward):
    tier, first = leading(q)
    keys = list(first)
    known = {}
    while True:
        if len(known) == len(keys):
            return max(keys, key=known.__getitem__)
        if arm != "Full":
            # Highest revealed score, then any not-yet-seen score could reach 1.
            # When no score has been read, every candidate can win.
            if not known:
                live = keys
            else:
                best = max(known, key=known.__getitem__)
                live = [best] if known[best] == 1 else [best] + keys[len(known) :]
            if len(live) == 1:
                return live[0]
            if arm == "G" or (arm == "Entry" and not known):
                if len({group(q, first, tier, k) for k in live}) == 1:
                    return live[0]
        k = keys[len(known)]
        known[k] = forward(k)


def validate(q, arm, row):
    tier, first = leading(q)
    keys = list(first)
    seen = {}
    for item in row["scores"]:
        k = item["k"]
        check(
            k == keys[len(seen)]
            and math.isfinite(item["v"])
            and 0 <= item["v"] <= 1
            and 1 <= item["length"] <= 10
            and 0 <= item["at"] <= item["length"]
            and (item["at"] or item["v"] == 0.5)
            and 0 <= item["ns"] <= row["elapsed_ns"]
            and item["hash"] == q["items"][k][0],
            "verifier receipt",
        )
        seen[k] = item["v"]
    check(row["q"] == q["q"] and row["elapsed_ns"] > 0, "question or timing mismatch")

    def options(n):
        paid = dict(itertools.islice(seen.items(), n))
        return [k for k in keys if max(keys, key=lambda j: paid.get(j, float(j == k))) == k]

    def stop(n):
        if arm == "Full":
            return n == len(keys)
        opt = options(n)
        if arm == "R" or (arm == "Entry" and n):
            return len(opt) == 1
        return len({group(q, first, tier, k) for k in opt}) == 1

    n = len(seen)
    check(
        stop(n) and (n == 0 or not stop(n - 1)) and row["pick"] == options(n)[0],
        "unsafe or late stop",
    )


def timed(q, arm, forward):
    obs = []

    def ask(k):
        h = q["items"][k][0]
        v, at, length, sec = forward(token_ids(q, k), h)
        obs.append(dict(k=k, v=v, at=at, length=length, ns=round(1e9 * sec), hash=h))
        return v

    t = time.perf_counter_ns()
    pick = decide(q, arm, ask)
    elapsed = time.perf_counter_ns() - t
    row = dict(q=q["q"], scores=obs, pick=pick, elapsed_ns=elapsed)
    validate(q, arm, row)
    return row


def shuffled(qs, r):
    result = qs.copy()
    random.Random(20261212 + r).shuffle(result)
    return result


def main(inputs, out, base, adapter, check_only):
    qs, stats = check_pack(inputs)
    print(stats, flush=True)
    if check_only:
        return
    if not (base and adapter):
        raise ValueError("Supply --base and --adapter.")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        forward, _ = open_model(Path(scratch), out, base, adapter)
        import torch

        for j in SMOKE:
            timed(qs[j], "Full", forward)
        torch.cuda.synchronize()
        for r, pos, arm in schedule(False):
            path = out / f"{r}-{pos}-{arm}.json"
            order = shuffled(qs, r)
            if path.exists():
                rows = json.loads(path.read_bytes())
                for q, row in zip(order, rows, strict=True):
                    validate(q, arm, row)
            else:
                rows = [timed(q, arm, forward) for q in order]
                atomic(path, rows)
            print(path.name, len(rows), flush=True)
    # Drop the per-token clocks, leaving the fields used by the offline replay.
    with gzip.open(out / "grade.jsonl.gz", "wt") as stream:
        for r, pos, arm in schedule(False):
            for row in json.loads((out / f"{r}-{pos}-{arm}.json").read_bytes()):
                v = [
                    row["q"],
                    r,
                    arm,
                    row["elapsed_ns"],
                    row["pick"],
                    [[x["k"], x["v"]] for x in row["scores"]],
                ]
                print(json.dumps(v, separators=(",", ":")), file=stream)


if __name__ == "__main__":
    os.umask(0o077)
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--base", type=Path)
    p.add_argument("--adapter", type=Path)
    p.add_argument("--check-only", action="store_true")
    main(**vars(p.parse_args()))
