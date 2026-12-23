"""Resumable, label-blind pair judgements. Keep each checkpoint on shared storage."""

import argparse
import csv
import io
import json
import math
import os
import time
from hashlib import sha256
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent

import classify as prior

BUDGET = prior.BUDGET
emit = prior.event


def commit(path, payload):
    temp = path.with_suffix(".tmp")
    with temp.open("wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)
    parent = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def record(path, obj):
    commit(path, (json.dumps(obj, sort_keys=True) + "\n").encode())


def restore(folder, plan, identity):
    """Trust only durable rows ending at a batch boundary. Reject corrupt prefixes."""
    folder.mkdir(parents=True, exist_ok=True)
    config = folder / "config.json"
    p = folder / "predictions.csv"
    marker = folder / "progress.json"
    if config.exists():
        if json.loads(config.read_text()) != identity:
            raise ValueError("Resume identity changed")
    elif p.exists() or marker.exists():
        raise ValueError("Unbound previous result")
    else:
        record(config, identity)
    if not marker.exists():
        if p.exists() and p.read_bytes().count(b"\n") > 1:
            raise ValueError("Missing progress file")
        commit(p, (",".join(prior.HEADER) + "\n").encode())
        record(marker, dict(done=0, tokens=0, size=p.stat().st_size, sha256=prior.sha(p)))
    m = json.loads(marker.read_text())
    prefix = p.read_bytes()[: m["size"]]
    if len(prefix) != m["size"] or sha256(prefix).hexdigest() != m["sha256"]:
        raise ValueError("Committed prefix failed verification")
    if p.stat().st_size != len(prefix):
        emit("torn_tail", bytes=p.stat().st_size - len(prefix))
        commit(p, prefix)
    count, tokens = prior.checked_previous(p, plan)
    if (count, tokens) != (m["done"], m["tokens"]):
        raise ValueError("Cursor and predictions disagree")
    bounds = np.cumsum([0] + [len(batch) for _, batch in plan])
    if count not in bounds:
        raise ValueError("Incomplete batch")
    return count, tokens, sha256(prefix)


def load_gemma(folder):
    import torch
    from safetensors import safe_open
    from transformers import AutoModelForSequenceClassification

    torch.manual_seed(20261217)
    model, info = AutoModelForSequenceClassification.from_pretrained(
        folder,
        device_map={"": 0},
        torch_dtype=torch.bfloat16,
        attn_implementation="eager",
        local_files_only=True,
        trust_remote_code=False,
        use_safetensors=True,
        output_loading_info=True,
    )
    assert not any(
        info.get(k) for k in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs")
    ), info
    assert model.config.id2label == {0: "A", 1: "B"} and model.config.pad_token_id == 0
    assert model.config.bos_token_id == 2 and model.config.attn_logit_softcapping == 50
    assert model.config._attn_implementation == "eager"
    assert all(p.device.type == "cuda" and p.dtype == torch.bfloat16 for p in model.parameters())
    with safe_open(folder / "model-00004-of-00004.safetensors", framework="pt", device="cpu") as f:
        assert torch.equal(
            model.score.weight.cpu().detach(), f.get_tensor("score.weight").bfloat16()
        )
    model.eval()
    emit("loaded", head=str(model.score.weight.dtype), mib=torch.cuda.memory_allocated() // 2**20)
    prior.smoke(model, folder)
    return lambda seqs: prior.select(model, seqs)


def run(args):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    started = time.monotonic()
    if args.kind == "g9":
        idx, ids = prior.inspect(args.pack)
        # inspect() verifies the token and index arrays independently of ZIP compression.
    else:
        from causal import read_pack

        idx, ids = read_pack(args.pack)
    plan = list(prior.batches(idx, args.max_tokens, args.max_attention))
    signature = dict(
        input=prior.sha(args.pack),
        code=prior.sha(Path(__file__)),
        prior=prior.sha(Path(prior.__file__)),
        model=args.revision,
        kind=args.kind,
        max_tokens=args.max_tokens,
        max_attention=args.max_attention,
    )
    if args.kind == "qwen":
        signature["causal"] = prior.sha(HERE / "causal.py")
        if args.adapter:
            signature["adapter"] = prior.sha(args.adapter / "adapter_model.safetensors")
            signature["adapter_config"] = prior.sha(args.adapter / "adapter_config.json")
    folder = args.output
    done, tokens, digest = restore(folder, plan, signature)
    path = folder / "predictions.csv"
    emit("validated", kind=args.kind, previous=done, target=BUDGET[args.until], batches=len(plan))
    if args.check or done >= BUDGET[args.until]:
        if done >= BUDGET[args.until]:
            emit("already_complete", calls=done, sha256=digest.hexdigest())
        return
    import torch
    import transformers

    torch.set_num_threads(2)
    assert torch.cuda.is_available() and torch.cuda.is_bf16_supported(including_emulation=False)
    emit(
        "runtime",
        torch=torch.__version__,
        transformers=transformers.__version__,
        gpu=torch.cuda.get_device_name(0),
        free_mib=torch.cuda.mem_get_info()[0] // 2**20,
    )
    if args.kind == "qwen":
        from causal import load_qwen

        select = load_qwen(args)
    else:
        select = load_gemma(args.model)
    init = time.monotonic()
    emit("begin", setup=round(init - started, 2), previous=done)
    first = done
    first_tokens = tokens
    last = done

    def predict(rows):
        try:
            return select([ids[o : o + n] for _, _, _, _, o, n in rows])
        except torch.cuda.OutOfMemoryError:
            if len(rows) == 1:
                raise
        torch.cuda.empty_cache()
        emit("split_batch", n=len(rows))
        h = len(rows) // 2
        return predict(rows[:h]) + predict(rows[h:])

    scanned = 0
    with path.open("ab") as f:
        for stage, batch in plan:
            if stage > args.until:
                break
            scanned += len(batch)
            if scanned <= first:
                continue
            assert scanned == done + len(batch)
            values = predict(batch)
            out = io.StringIO(newline="")
            writer = csv.writer(out, lineterminator="\n")
            for (q, i, j, _, _, n), gap in zip(batch, values, strict=True):
                assert math.isfinite(gap)
                writer.writerow((q, i, j, "A" if gap >= 0 else "B", gap, n))
                tokens += n
                done += 1
            payload = out.getvalue().encode("ascii")
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
            digest.update(payload)
            secs = time.monotonic() - init
            item = dict(
                done=done,
                tokens=tokens,
                size=f.tell(),
                sha256=digest.hexdigest(),
                attempt_start=first,
                tokens_s=round((tokens - first_tokens) / secs, 1),
                sec=round(secs, 2),
                peak_mib=torch.cuda.max_memory_allocated() // 2**20,
            )
            record(folder / "progress.json", item)
            if last == first or done - last >= 500 or done in BUDGET:
                emit("progress", **item)
                last = done
            if done in BUDGET:
                commit(folder / f"phase-{stage}.csv", path.read_bytes())
                emit("phase_done", stage=stage, done=done)
    assert prior.checked_previous(path, plan) == (done, tokens)
    assert done == BUDGET[args.until] and prior.sha(path) == digest.hexdigest()
    emit("complete", calls=done, sha256=digest.hexdigest())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k in ("model", "pack", "output"):
        ap.add_argument(k, type=Path)
    ap.add_argument("--kind", choices=("g9", "qwen"), required=True)
    ap.add_argument("--revision", required=True)
    ap.add_argument("--adapter", type=Path)
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--max-attention", type=int, default=8500000)
    ap.add_argument("--until", type=int, choices=(0, 1, 2), default=2)
    ap.add_argument("--check", action="store_true")
    run(ap.parse_args())
