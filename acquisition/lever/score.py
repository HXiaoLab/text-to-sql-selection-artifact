"""LEVER individual verifier scores and token equivalence classes for Spider."""

import argparse
import hashlib
import json
import os
import time
import zipfile
from pathlib import Path

import pandas as pd
import torch
from transformers import AutoTokenizer, T5ForConditionalGeneration

DEV = "spider/spider_codex_verification_dev.jsonl"


def verify(path, expected):
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == expected, path


def released(LEVER):
    verify(LEVER, "6ac87f614a49b2c5d295f74459b100491a6d59c98dc6d44e7a02a042a4fd8ae7")
    with zipfile.ZipFile(LEVER) as z, z.open(DEV) as f:
        for index, line in enumerate(f):
            yield index, json.loads(line)


def prompt(q, p):
    raw = p["exec_result"]
    result = (
        raw
        if isinstance(raw, str)
        else pd.DataFrame.from_dict(raw, orient="tight").to_string(index=False)[:5000]
    )
    return (
        f"-- question: {q}\n-- SQL:\n{p['lower_code']}\n-- exec result:\n/*\n{result}\n*/".replace(
            "\n", "|"
        )
    )


def main(device, model_dir, archive, output):
    verify(
        model_dir / "pytorch_model.bin",
        "702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf",
    )
    torch.set_num_threads(3)
    tok = AutoTokenizer.from_pretrained(model_dir, use_fast=True)
    model = T5ForConditionalGeneration.from_pretrained(model_dir).eval().to(device)
    assert [tok.encode(x, add_special_tokens=False) for x in ["no", "yes"]] == [[150], [4273]]
    all_indices = set(range(1032))
    scores = []
    started = time.perf_counter()
    forwards = inputs = 0
    generate_error = 0.0
    with torch.inference_mode():
        for i, r in released(archive):
            if i not in all_indices:
                continue
            db, q = r["metadata"]["db_id"], r["metadata"]["question"]
            programs = r["generated_programs"]
            prompts = [prompt(q, p) for p in programs]
            tokens = tok(prompts, truncation=True, max_length=512)["input_ids"]
            inputs += sum(map(len, tokens))
            order = sorted(range(len(prompts)), key=lambda j: len(tokens[j]))
            logits = [None] * len(prompts)
            for start in range(0, len(order), 12):
                batch = order[start : start + 12]
                x = tok.pad(
                    {"input_ids": [tokens[j] for j in batch]}, padding=True, return_tensors="pt"
                ).to(device)
                y = model(
                    **x,
                    decoder_input_ids=torch.zeros((len(batch), 1), dtype=torch.long, device=device),
                    use_cache=False,
                )
                v = y.logits[:, 0, [150, 4273]].float().log_softmax(-1)[:, 1]
                if forwards == 0:
                    gen = model.generate(
                        **x,
                        max_new_tokens=2,
                        num_beams=1,
                        do_sample=False,
                        return_dict_in_generate=True,
                        output_scores=True,
                    )
                    test = gen.scores[0][:, [150, 4273]].float().log_softmax(-1)[:, 1]
                    generate_error = (v - test).abs().max().item()
                    assert generate_error < 0.001, generate_error
                forwards += 1
                for idx, val in zip(batch, v.cpu().tolist()):
                    logits[idx] = val
            classes = {}
            ids = [classes.setdefault(tuple(t), len(classes)) for t in tokens]
            scores.append(dict(id=i, db=db, tokens=ids, logs=logits))
            if len(scores) % 10 == 0:
                print("native", len(scores), round(time.perf_counter() - started), flush=True)
    assert len(scores) == len(all_indices)
    assert sum(len(r["logs"]) for r in scores) == 19358
    with output.open("x") as f:
        for row in scores:
            print(json.dumps(row, allow_nan=False), file=f)
    print("input tokens", inputs, "forward passes", forwards)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("model_dir", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--device", default="mps")
    main(**vars(p.parse_args()))
