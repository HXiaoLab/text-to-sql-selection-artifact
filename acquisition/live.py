"""One worker per assigned GPU. Generation and each complete request are sealed separately."""

import argparse
import fcntl
import gc
import gzip
import json
import math
import os
import random
from pathlib import Path
from time import monotonic, time
from time import perf_counter_ns as clock
from types import SimpleNamespace

from measure import complete, ordering, seed, timed
from pipeline20 import (
    GEN_REV,
    INPUT,
    REV,
    bind_fit,
    compare_text,
    extract,
    materialize,
    sample,
    stamp,
)
from snapshot20 import sha, write

CODE = Path(__file__).resolve().parent
N = {"q7": 343, "q14": 343, "q32": 343, "phi": 343, "g9": 1528, "fresh": 5136}
PROTOCOL = "front21-v1"


def envelope(path, obj):
    write(path, dict(signature=stamp(obj), data=obj))


def unwrap(path, key):
    obj = json.loads(path.read_bytes())
    assert stamp(obj["data"]) == obj["signature"]
    value = obj["data"]
    assert value["key"] == key and value["protocol"] == PROTOCOL
    return value


def native(text):
    start = "<|im_start|>system\n"
    end = "<|im_end|>\n<|im_start|>assistant\n"
    assert text.startswith(start) and text.endswith(end)
    system, user = text[len(start) : -len(end)].split("<|im_end|>\n<|im_start|>user\n", 1)
    return (
        "<|im_start|>system<|im_sep|>"
        + system
        + "<|im_end|><|im_start|>user<|im_sep|>"
        + user
        + "<|im_end|><|im_start|>assistant<|im_sep|>"
    )


def placement(key, path, shard):
    if not shard:
        return {"": 0}
    assert key == "q32"
    depth = json.loads((path / "config.json").read_bytes())["num_hidden_layers"]
    assert depth > 1
    # One BF16 decoder. Only activations pass from the first half to the second.
    return {
        "model.embed_tokens": 0,
        "model.rotary_emb": 0,
        "model.norm": 1,
        "lm_head": 1,
        **{f"model.layers.{i}": int(i >= depth // 2) for i in range(depth)},
    }


def judge(key, path, adapter, torch, shard=False):
    from causal import load_qwen
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(path / "tokenizer.json"))
    tok.no_padding()
    tok.no_truncation()
    if key in ("q7", "q14", "fresh"):
        if key == "fresh":
            bind_fit(adapter)
        rev = GEN_REV if key == "q14" else REV
        base_predict = load_qwen(
            SimpleNamespace(model=path, adapter=adapter if key == "fresh" else None, revision=rev)
        )
    else:
        import numpy as np
        from transformers import (
            AutoModelForCausalLM,
            AutoModelForSequenceClassification,
        )

        gemma = key == "g9"
        cls = AutoModelForSequenceClassification if gemma else AutoModelForCausalLM
        model, info = cls.from_pretrained(
            path,
            device_map=placement(key, path, shard),
            torch_dtype=torch.bfloat16,
            attn_implementation="eager" if gemma else "sdpa",
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
            output_loading_info=True,
        )
        assert not any(
            info.get(k)
            for k in (
                "missing_keys",
                "unexpected_keys",
                "mismatched_keys",
                "error_msgs",
            )
        ), info
        assert all(
            p.device.type == "cuda" and p.dtype == torch.bfloat16 for p in model.parameters()
        )
        if shard:
            assert {p.device.index for p in model.parameters()} == {0, 1}
            assert model.get_output_embeddings().weight.device.index == 1
            from bridge import install, verify_weights

            install(model, torch)
            verify_weights(model, path, torch)
        model.config.use_cache = False
        model.eval()
        if gemma:
            assert model.config.id2label == {0: "A", 1: "B"} and model.config.pad_token_id == 0
            assert (
                model.config.attn_logit_softcapping == 50
                and model.config._attn_implementation == "eager"
            )
        else:
            ab = [tok.encode(k, add_special_tokens=False).ids for k in ("A", "B")]
            assert all(len(x) == 1 for x in ab) and ab[0] != ab[1]
            ids = [x[0] for x in ab]
            print("two labels", ids, flush=True)

        def base_predict(seqs):
            lengths = list(map(len, seqs))
            x = np.full(
                (len(seqs), max(lengths)),
                0 if gemma else int(model.config.pad_token_id or 0),
                np.int64,
            )
            for k, s in enumerate(seqs):
                x[k, : len(s)] = s
            x = torch.from_numpy(x).to("cuda")
            with torch.inference_mode():
                if gemma:
                    out = model(
                        input_ids=x,
                        attention_mask=(x != 0).long(),
                        use_cache=False,
                        return_dict=True,
                    ).logits.float()
                else:
                    hidden = model.model(
                        input_ids=x, use_cache=False, return_dict=True
                    ).last_hidden_state
                    last = hidden[
                        torch.arange(len(seqs), device=hidden.device),
                        torch.as_tensor(lengths, device=hidden.device) - 1,
                    ]
                    out = model.get_output_embeddings()(last)[:, ids].float()
            return (out[:, 0] - out[:, 1]).tolist()

    def predict(seqs):
        n = len(seqs)
        longest = max(map(len, seqs))
        cap = 60000 if key in ("q32", "fresh") else 110000
        large = longest * n > cap or (key == "g9" and longest**2 * n > 120_000_000)
        if not large or n == 2:
            try:
                return base_predict(seqs), [n]
            except torch.cuda.OutOfMemoryError:
                if n <= 2:
                    raise
            gc.collect()
            torch.cuda.empty_cache()
        mid = 2 * (n // 4)
        a, x = predict(seqs[:mid])
        b, y = predict(seqs[mid:])
        return a + b, x + y

    def tokens(texts):
        z = [tok.encode(x, add_special_tokens=(key == "g9")).ids for x in texts]
        if key == "g9":
            assert all(x[0] == 2 and 0 not in x and len(x) <= 8192 for x in z)
        else:
            assert max(map(len, z)) < (32768 if key == "fresh" else 8192)
        return z

    return tokens, predict


def paths_for(panel, opts):
    if panel == "fresh":
        source = opts.images / "input.json"
        assert sha(source) == INPUT
        spec = json.loads(source.read_bytes())
        entries = []
        for z in spec["items"]:
            name = z["corpus"] + "/" + z["db"] + ".sqlite"
            unit = dict(
                **z,
                path=opts.images / name,
                schema=spec["schemas"][name],
                template=spec["template"],
            )
            for delta in (z["temp_first"], 12 - z["temp_first"]):
                entries.append((f"{z['corpus']}-{z['qid']:05}-{delta}", unit, delta))
        # Keep the registered ordering of the two temperatures within each question.
        entries.sort(key=lambda x: seed("allocation", x[0][:-2]))
        return entries
    from hashlib import sha256

    from prepare import PACKS

    data = gzip.decompress((opts.images / (panel + ".json.gz")).read_bytes())
    if sha256(data).hexdigest() != PACKS[panel]:
        raise ValueError("Timing input checksum mismatch for " + panel)
    raw = json.loads(data)
    entries = []
    for data in raw:
        if opts.key == "phi":
            data["texts"] = {
                key: [native(x) for x in values] for key, values in data["texts"].items()
            }
        entries.append((f"{panel}-{data['qid']:05}", data, 0))
    random.Random(seed("order", panel)).shuffle(entries)
    return entries


def generate(t, theta, model, gtok, torch):
    torch.cuda.synchronize()
    start = clock()
    raw, info = sample(t, theta, 0, model, gtok, torch)
    torch.cuda.synchronize()
    gen = clock()
    mat = materialize(t["path"], [extract(x) for x in raw])
    end = clock()
    return dict(**info, **mat, gen_ns=gen - start, exec_ns=end - gen)


def run(opts):
    import torch
    from causal import load_base
    from tokenizers import Tokenizer

    key = opts.key
    panel = "fresh" if key == "fresh" else "ops" if key == "g9" else "dpc"
    torch.set_num_threads(2)
    assert not opts.shard or key == "q32"
    assert opts.phase == "both" or key == "fresh"
    assert torch.cuda.device_count() == (2 if opts.shard else 1) and torch.cuda.is_bf16_supported(
        including_emulation=False
    )
    gpu = torch.cuda.get_device_name(0)
    job = str(opts.worker)
    runid = stamp(dict(job=job, key=key, clock=time()))[:16]
    meta = dict(device=gpu, torch=str(torch.__version__), launch=runid, worker=opts.worker)
    if opts.shard:
        assert torch.cuda.get_device_name(1) == gpu
        meta["two_card"] = True
        meta["bridge"] = "host"
    dest = opts.dest / ("gen" if opts.phase == "generate" else key)
    dest.mkdir(parents=True, exist_ok=True)
    (opts.dest / "gen").mkdir(exist_ok=True)
    if key == "fresh":
        h = bind_fit(opts.adapter)
        marker = opts.dest / "fit.sha256"
        if marker.exists():
            assert marker.read_text().strip() == h
        else:
            marker.write_text(h + "\n")
        spec = json.loads((opts.images / "input.json").read_bytes())
        assert sha(opts.images / "input.json") == INPUT
        assert all(sha(opts.images / f) == v for f, v in spec["images"].items())
    units = paths_for(panel, opts)
    opts.locks.mkdir(parents=True, exist_ok=True)
    assert len(units) == N[key] and len(set(t[0] for t in units)) == N[key]
    # Routing uses only request keys and device cohorts. Scores and times are never passed to the model.
    if panel == "fresh":
        with gzip.open(CODE.parent / "data/timing/requests.jsonl.gz", "rt") as archive:
            devices = {
                x["key"].split("|", 1)[1]: x["gpu"]
                for x in map(json.loads, archive)
                if x["panel"] == "fresh"
            }
        assert set(devices) == {u[0] for u in units}
        if opts.cohort:
            units = [u for u in units if devices[u[0]] == opts.cohort]
    if opts.identities:
        keep = set(json.loads(opts.identities.read_text()))
        units = [t for t in units if t[0] in keep]
        assert len(keep) == len(units)
    if opts.reverse:
        units.reverse()
    remaining = [u for u in units if not (dest / (u[0] + ".json")).is_file()]
    if not remaining:
        return
    print("begin", key, len(remaining), runid, gpu, flush=True)
    if opts.phase != "generate":
        tokens, predict = judge(key, opts.model, opts.adapter, torch, opts.shard)
    if key == "fresh" and opts.phase != "select":
        model = load_base(opts.generator, GEN_REV).eval()
        gtok = Tokenizer.from_file(str(opts.generator / "tokenizer.json"))
        dummy = dict(
            corpus="warmup",
            qid=0,
            question="How many rows are in table X?",
            hint="",
            schema='"X" ("id" INTEGER PK)',
            template=units[0][1]["template"],
        )
        sample(dummy, 3, 0, model, gtok, torch)
        trial = [[151644, 872, 198] + [100] * 510 + [151645, 198, 151644, 77091, 198]] * 2
    elif key == "fresh":
        trial = [[151644, 872, 198] + [100] * 510 + [151645, 198, 151644, 77091, 198]] * 2
    else:
        trial = tokens(next(pair for _, q, _ in units for pair in q["texts"].values()))
    if opts.phase != "generate":
        for size in (1, 1, 3, 1):
            warm_output, _ = predict(trial * size)
            assert len(warm_output) == len(trial) * size and all(map(math.isfinite, warm_output))
    if opts.shard:
        torch.cuda.synchronize(1)
    torch.cuda.synchronize()
    print("warm", key, "gpu MiB", torch.cuda.memory_allocated() // 2**20, flush=True)
    start = monotonic()
    done = 0
    for name, t, theta in remaining:
        if time() >= opts.deadline:
            raise TimeoutError("allocation nearly over")
        out = dest / (name + ".json")
        identity = key + "|" + name
        if out.exists():
            continue
        # The lock directory and checkpoints share the private run directory.
        with (opts.locks / identity).open("a") as fd:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            if out.exists():
                continue
            base = dict(
                protocol=PROTOCOL,
                key=identity,
                panel=panel,
                model=key,
                db=t["db"],
                qid=t["qid"],
                theta=theta,
            )
            if key == "fresh":
                base["corpus"] = t["corpus"]
                genpath = opts.dest / "gen" / (name + ".json")
                if not genpath.exists():
                    assert opts.phase != "select"
                    mat = generate(t, theta, model, gtok, torch)
                    envelope(genpath, dict(**base, **meta, **mat))
                if opts.phase == "generate":
                    done += 1
                    if done < 3 or done % 25 == 0:
                        print(
                            "generated",
                            key,
                            done,
                            round(monotonic() - start, 2),
                            time(),
                            flush=True,
                        )
                    continue
                mat = unwrap(genpath, identity)
                assert len(mat["raw"]) == 8 and mat["theta"] == theta and mat["qid"] == t["qid"]
                g = mat["g"]
                index = {v: i for i, v in enumerate(mat["ids"])}
                draw = [index[x] for x in mat["raw"] if x in index]
                texts = [mat["choices"][i] for i in mat["ids"]]

                def render(i, j):
                    return tokens([compare_text(t, texts, k, l) for k, l in ((i, j), (j, i))])

                base.update(gen_ns=mat["gen_ns"], exec_ns=mat["exec_ns"], generation=stamp(mat))
            else:
                g, draw = t["g"], t["draw"]

                def render(i, j):
                    return tokens(t["texts"][str(i) + str(j)])

            assert list(dict.fromkeys(draw)) == list(range(len(g)))
            passes = []
            orderkey = name
            if g:
                for rep in range(3):
                    for arm in ordering(panel, orderkey, rep):
                        if panel == "fresh":
                            if devices[name] == "r6000" and arm not in ("cop", "upper"):
                                continue
                            if arm == "batch" and (t["corpus"] != "bird" or theta != 9):
                                continue
                        torch.cuda.synchronize()
                        if opts.shard:
                            torch.cuda.synchronize(1)
                        rec = timed(g, draw, orderkey, rep, arm, render, predict)
                        passes.append(rec)
            digits, fill = complete(g, draw, orderkey, passes, render, predict)
            envelope(
                out,
                dict(
                    **base,
                    **meta,
                    g=g,
                    draw=draw,
                    points=digits,
                    validation_calls=fill,
                    passes=passes,
                ),
            )
            done += 1
            if done < 3 or done % 25 == 0:
                print(
                    "progress",
                    key,
                    done,
                    round(monotonic() - start, 2),
                    time(),
                    flush=True,
                )
    print("finished", key, done, round(monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", choices=N, required=True)
    for a in ("model", "dest", "images"):
        ap.add_argument("--" + a, type=Path, required=True)
    ap.add_argument("--generator", type=Path)
    ap.add_argument("--adapter", type=Path)
    ap.add_argument("--cohort", choices=("r6000", "a6000"))
    ap.add_argument("--reverse", action="store_true")
    ap.add_argument("--shard", action="store_true")
    ap.add_argument("--phase", choices=("generate", "select", "both"), default="both")
    ap.add_argument("--identities", type=Path)
    ap.add_argument("--deadline", type=int, default=2**62)
    ap.add_argument("--worker", type=int, default=0)
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    os.umask(0o077)
    args = ap.parse_args()
    if args.key == "fresh" and not (args.generator and args.adapter):
        ap.error("Fresh requires both --generator and --adapter")
    args.locks = args.dest / "locks"
    run(args)
