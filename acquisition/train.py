"""Two-epoch paired A/B LoRA. The trainer takes only a train/validation pack."""

import argparse
import hashlib
import json
import math
import os
import random
import time
from pathlib import Path

import numpy as np
import torch
from causal import MODELS, ROOT, ab_logits, check_logits, load_base, read_pack
from infer import emit, prior, record
from peft import LoraConfig, TaskType, get_peft_model
from torch.nn.functional import cross_entropy

SEED = 20261219
REVISION = MODELS["q7"]["revision"]
EPOCHS = 2
PAIRS = 16
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj"]


def build_plan(idx, epochs=EPOCHS):
    lengths = idx[::2, -1].copy()
    lengths = np.maximum(lengths, idx[1::2, -1])
    train = [int(x) for x in np.flatnonzero(idx[::2, 1] == 0)]
    valid = [int(x) for x in np.flatnonzero(idx[::2, 1] == 1)]
    assert set(train).isdisjoint(valid) and len(train) + len(valid) == len(idx) // 2
    valid.sort(key=lambda i: (-int(lengths[i]), i))
    plan = []
    for epoch in range(epochs):
        rng = random.Random(SEED + epoch)
        # Shuffle ties, pack by length and keep the short final update last.
        rng.shuffle(train)
        train.sort(key=lambda i: -int(lengths[i]))
        blocks = [train[i : i + PAIRS] for i in range(0, len(train), PAIRS)]
        tail = blocks.pop() if len(blocks[-1]) < PAIRS else None
        rng.shuffle(blocks)
        if tail:
            blocks.append(tail)
        assert sorted(x for batch in blocks for x in batch) == sorted(train)
        plan.extend((epoch + 1, block) for block in blocks)
    return plan, valid


def examples(idx, ids, batch):
    both = [idx[2 * i + j] for i in batch for j in (0, 1)]
    assert all(int(row[2]) == i % 2 for i, row in enumerate(both))
    return [ids[o : o + n] for _, _, _, o, n in both]


def rates(step, total):
    warm = math.ceil(0.05 * total)
    scale = (
        (step + 1) / warm
        if step < warm
        else 0.5 * (1 + math.cos(math.pi * (step - warm) / (total - warm)))
    )
    return 1e-4 * scale


def fit_model(base):
    base.requires_grad_(False)
    base.config.use_cache = False
    base.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    cfg = LoraConfig(
        r=16,
        lora_alpha=32,
        lora_dropout=0.0,
        target_modules=TARGETS,
        bias="none",
        task_type=TaskType.CAUSAL_LM,
    )
    model = get_peft_model(base, cfg)
    named = {n: p for n, p in model.named_parameters() if p.requires_grad}
    assert len(named) == len(TARGETS) * 2 * base.config.num_hidden_layers
    assert all("lora_" in n and p.dtype == torch.float32 for n, p in named.items())
    return model, named


def optimizer_for(named):
    return torch.optim.AdamW(list(named.values()), lr=1e-4, weight_decay=0.01, foreach=False)


def checkpoint(file, state, named, optimizer):
    tmp = file.with_suffix(".part")
    payload = {
        "meta": state,
        "adapter": {k: v.detach().cpu() for k, v in named.items()},
        "optimizer": optimizer.state_dict(),
        "cpu_rng": torch.get_rng_state(),
        "cuda_rng": torch.cuda.get_rng_state() if torch.cuda.is_available() else None,
    }
    with tmp.open("wb") as f:
        torch.save(payload, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, file)
    fd = os.open(file.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def reload(file, identity, named, optimizer):
    payload = torch.load(file, map_location="cpu", weights_only=True)
    state = payload["meta"]
    if state["identity"] != identity or set(named) != set(payload["adapter"]):
        raise ValueError("Checkpoint does not belong to this fit")
    with torch.no_grad():
        for n, p in named.items():
            p.copy_(payload["adapter"][n])
    optimizer.load_state_dict(payload["optimizer"])
    torch.set_rng_state(payload["cpu_rng"])
    if payload["cuda_rng"] is not None:
        torch.cuda.set_rng_state(payload["cuda_rng"])
    return state


def loss_for(model, idx, ids, batch):
    seqs = examples(idx, ids, batch)
    logits = ab_logits(model, seqs)
    targets = torch.arange(len(seqs), device=logits.device) % 2
    return cross_entropy(logits, targets, reduction="sum"), logits, targets


@torch.inference_mode()
def validation(model, idx, ids, valid):
    model.eval()
    correct = flips = n = 0
    ce = 0.0
    for j in range(0, len(valid), 3):
        block = valid[j : j + 3]
        loss, out, y = loss_for(model, idx, ids, block)
        guess = out.argmax(1)
        n += len(y)
        correct += int((guess == y).sum())
        flips += int((guess[::2] == guess[1::2]).sum())
        ce += float(loss)
    if n != 2 * len(valid) or not math.isfinite(ce):
        raise ValueError("Validation failed")
    return {"n": n, "correct": correct, "winner_changes": flips, "loss": ce / n}


def step_once(model, named, opt, idx, ids, batch, lr, max_pairs=2):
    model.train()
    opt.zero_grad(set_to_none=True)
    for g in opt.param_groups:
        g["lr"] = lr
    total = 0.0
    for start in range(0, len(batch), max_pairs):
        loss, _, _ = loss_for(model, idx, ids, batch[start : start + max_pairs])
        scaled = loss / (2 * len(batch))
        scaled.backward()
        total += float(scaled.detach())
    norm = float(torch.nn.utils.clip_grad_norm_(list(named.values()), 1.0, error_if_nonfinite=True))
    if not math.isfinite(total) or not math.isfinite(norm) or norm <= 0:
        raise FloatingPointError("No finite gradient")
    opt.step()
    return total, norm


def snapshot(model, folder, epoch, report):
    target = folder / f"epoch-{epoch}"
    if target.exists():
        # A preemption can fall between writing an epoch and its optimizer checkpoint.
        # The old snapshot is never trusted when recomputing that update.
        target = folder / f"epoch-{epoch}-attempt-{time.time_ns()}"
    tmp = target.with_suffix(".partial-" + str(time.time_ns()))
    model.save_pretrained(tmp, safe_serialization=True, save_embedding_layers=False)
    card = tmp / "README.md"
    if card.exists():
        card.unlink()
    record(tmp / "validation.json", report)
    digest = prior.sha(tmp / "adapter_model.safetensors")
    tmp.rename(target)
    return dict(epoch=epoch, folder=target.name, sha256=digest, **report)


def fit(args):
    assert (
        __debug__
        and torch.cuda.is_available()
        and torch.cuda.is_bf16_supported(including_emulation=False)
    )
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    assert args.pack.stem == "fit"
    idx, ids = read_pack(args.pack)
    plan, valid = build_plan(idx)
    assert len(plan) == 530 and len(valid) == 609
    identity = {
        "code": prior.sha(Path(__file__)),
        "causal": prior.sha(ROOT / "causal.py"),
        "data": prior.sha(args.pack),
        "revision": REVISION,
        "seed": SEED,
        "plan": hashlib.sha256(json.dumps(plan).encode()).hexdigest(),
    }
    ck = folder / "latest.pt"
    if (folder / "done.json").exists():
        end = json.loads((folder / "done.json").read_text())
        assert end["identity"] == identity and end["step"] == len(plan)
        assert (
            prior.sha(folder / "selected" / "adapter_model.safetensors")
            == end["selected"]["sha256"]
        )
        emit("fit_already_done", steps=end["step"])
        return
    base = load_base(args.model, REVISION)
    model, named = fit_model(base)
    opt = optimizer_for(named)
    emit(
        "fit_model",
        params=sum(p.numel() for p in named.values()),
        gpu=torch.cuda.get_device_name(0),
        trainable_tensors=len(named),
        plan_id=identity["plan"],
    )
    check_logits(
        model,
        [
            [151644, 872, 198, 105, 151645, 198, 151644, 77091, 198],
            [151644, 872, 198, 123, 1024, 89, 250, 30, 151645, 198, 151644, 77091, 198],
        ],
    )
    if ck.exists():
        state = reload(ck, identity, named, opt)
        emit("fit_resumed", step=state["step"])
    else:
        state = {
            "identity": identity,
            "step": 0,
            "presentations": 0,
            "epochs": [],
            "base": validation(model, idx, ids, valid),
        }
        checkpoint(ck, state, named, opt)
        emit("held_out", epoch=0, **state["base"])
    begin = time.monotonic()
    initial = state["step"]
    for i in range(initial, len(plan)):
        epoch, batch = plan[i]
        loss, gnorm = step_once(model, named, opt, idx, ids, batch, rates(i, len(plan)))
        state["step"] = i + 1
        state["presentations"] += 2 * len(batch)
        check_epoch = i + 1 == len(plan) or plan[i + 1][0] != epoch
        if check_epoch:
            report = validation(model, idx, ids, valid)
            desc = snapshot(model, folder, epoch, report)
            emit("held_out", **desc)
            state["epochs"].append(desc)
        if i == 0 or (i + 1) % 10 == 0 or check_epoch:
            checkpoint(ck, state, named, opt)
            progress = {
                "step": i + 1,
                "epoch": epoch,
                "initial": initial,
                "presentations": state["presentations"],
                "seconds": round(time.monotonic() - begin, 2),
                "loss": round(loss, 7),
                "grad_norm": round(gnorm, 6),
                "peak_mib": torch.cuda.max_memory_allocated() // 2**20,
            }
            record(folder / "progress.json", progress)
            emit("fit", **progress)
    assert [r["epoch"] for r in state["epochs"]] == [1, 2] and state["presentations"] == 16908
    chosen = min(state["epochs"], key=lambda r: (-r["correct"], r["loss"], r["epoch"]))
    target = folder / chosen["folder"]
    assert prior.sha(target / "adapter_model.safetensors") == chosen["sha256"]
    link = folder / "selected"
    if not link.exists():
        link.symlink_to(target.name, target_is_directory=True)
    if link.resolve() != target.resolve():
        raise ValueError("Selection disagrees with checkpoint")
    state["selected"] = chosen
    record(folder / "done.json", state)
    emit(
        "fit_complete",
        epoch=chosen["epoch"],
        steps=state["step"],
        sha256=chosen["sha256"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for k in ("model", "pack", "output"):
        parser.add_argument(k, type=Path)
    parser.add_argument("--seed", type=int, choices=(20261219, 33817, 79343), default=SEED)
    opts = parser.parse_args()
    SEED = opts.seed
    fit(opts)
