"""Fresh CUDA scorer measurement using original input/model files in --work and packaged fingerprints."""
import argparse
import os
os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path
import platform
import re
import sqlite3
import sys
from time import perf_counter_ns
from zipfile import ZipFile

at_entry = perf_counter_ns()
HERE = Path(__file__).resolve().parent
UP = HERE / "historical"
sys.path.insert(0, str(HERE.parent))
import torch
from transformers import AutoTokenizer, T5ForConditionalGeneration
from native_helpers import connection, digest, lines, packed, collect, unordered_limit, prompt
from scoring import f32, shared

STATE_SHA = "702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf"
VOLATILE = re.compile(r"""\b(?:current_(?:date|time|timestamp)|random(?:blob)?)\b|['"]now['"]""", re.I)


def ms(start):
    return (perf_counter_ns() - start) / 1e6


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(filename, obj):
    (RESULT / filename).write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def prepare():
    seal = json.loads((UP / "lever-manifest.json").read_bytes())
    old = {q["id"] for q in json.loads((UP / "lever-clock-manifest.json").read_bytes())}
    tape = lines(UP / "lever-tape.jsonl.gz")
    signatures = {q["id"]: q["tokens"] for q in lines(UP / "lever-tokens.jsonl.gz")}
    ranked = defaultdict(list)
    for q in tape:
        if q["id"] not in old:
            h = digest(f"contract-lever-cuda-v1|{q['db']}|{q['id']}")
            ranked[q["db"]].append((h, q["id"]))
    panel = sorted(e for group in ranked.values() for e in sorted(group)[:4])
    assert 51 <= len(panel) <= 80 and len(ranked) == 20 and len(old) == 20
    idx = {q["id"]: q for q in tape}
    anon = {db: i for i, db in enumerate(sorted(ranked))}
    save("panel.json", [{"hash": h, "id": i, "db": anon[idx[i]["db"]]} for h, i in panel])
    assert file_sha(ROOT / "lever.zip") == seal["files"]["lever.zip"]
    archive = "spider/spider_codex_verification_dev.jsonl"
    with ZipFile(ROOT / "lever.zip") as zin:
        source = zin.read(archive)
    assert hashlib.sha256(source).hexdigest() == seal["member"]
    rows = source.splitlines()
    conns = {}
    for db in ranked:
        p = ROOT / "lever-db" / (db + ".sqlite")
        assert file_sha(p) == seal["db_images"][db]
        cn = connection(p)
        allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
        cn.set_authorizer(lambda act, a, b, d, t: sqlite3.SQLITE_OK if act in allowed and not (
            act == sqlite3.SQLITE_FUNCTION and str(b).lower() in {"load_extension","readfile","writefile"}
        ) else sqlite3.SQLITE_DENY)
        conns[db] = cn
    return panel, idx, anon, rows, signatures, conns


def input_row(qid, archive, hist, cn, tokenizer, expected_tokens):
    parsed = json.loads(archive)
    assert parsed["metadata"]["db_id"] == hist["db"]
    programs = parsed["generated_programs"]
    started = perf_counter_ns()
    full = [prompt(parsed["metadata"]["question"], p) for p in programs]
    tokens = tokenizer(full, truncation=True, max_length=512)["input_ids"]
    prep = ms(started)
    fingerprints = [digest(packed(x)) for x in tokens]
    assert fingerprints == expected_tokens
    texts = [p["code"] for p in programs]
    priors = [f32(p["gen_prob"]) for p in programs]
    assert all(digest(t) == s["sha"] and p["gen_prob"] == s["prior"]
               for t, p, s in zip(texts, programs, hist["slots"], strict=True))
    begin = perf_counter_ns()
    cache = {}
    for text in texts:
        if text not in cache:
            cache[text] = collect(text, cn)
    classes = []
    header = []
    for p, t, s, signature in zip(programs, texts, hist["slots"], fingerprints, strict=True):
        captured = cache[t]
        opaque = captured["status"] != "ok" or bool(VOLATILE.search(t)) or unordered_limit(t)
        expected = s["status"] != "ok" or s["volatile"] or s["unordered_limit"]
        key = ("raw", digest(t)) if opaque else ("ok", captured["ord"])
        old_key = ("raw", s["sha"]) if expected else ("ok", s["ord"])
        classes.append(key)
        header.append({
            "sql": s["sha"], "input": signature, "output": key,
            "status": captured["status"], "rows": captured.get("nrows"), "prior": f32(p["gen_prob"]),
            "historical_output_equal": key == old_key,
        })
    return texts, priors, tokens, classes, header, prep, ms(begin), len(cache)


def main():
    RESULT.mkdir(exist_ok=True)
    model_dir = ROOT / "lever-model"
    assert file_sha(model_dir / "pytorch_model.bin") == STATE_SHA
    panel, idx, anon, rows, signatures, conns = prepare()
    torch.set_num_threads(3)
    torch.use_deterministic_algorithms(True)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    assert torch.cuda.is_available()
    started = perf_counter_ns()
    tok = AutoTokenizer.from_pretrained(model_dir, use_fast=True, local_files_only=True)
    model = T5ForConditionalGeneration.from_pretrained(model_dir, local_files_only=True).float().eval().to("cuda")
    torch.cuda.synchronize()
    startup = ms(started)
    no, yes = [tok.encode(s, add_special_tokens=False)[0] for s in ("no", "yes")]
    assert (no, yes) == (150, 4273)
    def one(tokens):
        vector = torch.tensor([tokens], dtype=torch.long, device="cuda")
        pred = model(input_ids=vector, attention_mask=torch.ones_like(vector),
                     decoder_input_ids=torch.zeros((1, 1), dtype=torch.long, device="cuda"), use_cache=False)
        val = pred.logits[:, 0, [no, yes]].float().log_softmax(-1)[0, 1]
        torch.cuda.synchronize()
        return float(val.item())
    with torch.inference_mode():
        started = perf_counter_ns()
        warm = tok("Should this SQL answer be accepted?", return_tensors="pt").to("cuda")
        z = one(warm.input_ids[0].cpu().tolist())
        gen = model.generate(**warm, max_new_tokens=2, num_beams=1, do_sample=False,
                             return_dict_in_generate=True, output_scores=True)
        check = float(gen.scores[0][:, [no, yes]].float().log_softmax(-1)[0, 1].item())
        torch.cuda.synchronize()
        warm_ms = ms(started)
        assert abs(check - z) < .001
        env = {"checkpoint":STATE_SHA, "device":torch.cuda.get_device_name(), "torch":torch.__version__,
               "cuda":torch.version.cuda,"python":platform.python_version(),"os":platform.system(),
               "sqlite":sqlite3.sqlite_version,"versions":{k:version(k) for k in
               ("transformers","tokenizers","sentencepiece","pandas","numpy")}, "startup_ms":startup,
               "warmup_ms":warm_ms,"warmup_delta":abs(check-z),"initialization_ms":ms(at_entry)}
        save("environment.json", env)
        # Complete setup outside every service timer, with the same cache privileges per arm.
        pre_start = perf_counter_ns()
        inputs = {}
        for h, i in panel:
            q = idx[i]
            inputs[i] = input_row(i, rows[i], q, conns[q["db"]], tok, signatures[i])
        for cn in conns.values():
            cn.close()
        env["all_question_preparation_ms"] = ms(pre_start)
        save("environment.json", env)
        with (RESULT / "services.jsonl").open("w", encoding="utf-8", newline="\n") as out:
            for pos, (_, i) in enumerate(panel):
                texts, priors, tokens, answers, header, prep, sql_ms, nx = inputs[i]
                keys = [tuple(t) for t in tokens]
                exhaustive = {}
                times = []
                torch.cuda.synchronize()
                started = perf_counter_ns()
                for k in keys:
                    if k not in exhaustive:
                        tic = perf_counter_ns()
                        exhaustive[k] = one(k)
                        times.append(ms(tic))
                scores = torch.tensor(priors, dtype=torch.float32) + torch.tensor([exhaustive[k] for k in keys], dtype=torch.float32)
                target = int(torch.argmax(scores).item())
                torch.cuda.synchronize()
                exhaustive_ms = ms(started)
                ref = {"kind":"exhaustive", "id":i, "db":anon[idx[i]["db"]], "target":target,
                       "historical":idx[i]["old_single"], "ms":exhaustive_ms,
                       "header":header, "logp":[exhaustive[k] for k in keys], "forward_ms":times,
                       "V":len(exhaustive),"prepare_ms":prep,"sql_cache_ms":sql_ms,"sql_unique":nx}
                print(packed(ref), file=out, flush=True)
                for rep, arm in enumerate("GRRG" if pos % 2 == 0 else "RGGR"):
                    torch.cuda.synchronize()
                    tic = perf_counter_ns()
                    fresh_priors = [f32(p) for p in priors]
                    fresh_keys = [tuple(t) for t in tokens]
                    bought = []
                    forward_ms = []
                    def purchase(j):
                        start = perf_counter_ns()
                        value = one(tokens[j])
                        bought.append(value)
                        forward_ms.append(ms(start))
                        return value
                    slot, trace = shared(texts, answers, fresh_priors, fresh_keys, purchase, arm)
                    delivery = texts[slot]
                    torch.cuda.synchronize()
                    duration = ms(tic)
                    assert all(value == exhaustive[keys[j]] for value, j in zip(bought, trace, strict=True))
                    same_literal = delivery == texts[target]
                    assert same_literal or (arm == "G" and answers[slot] == answers[target])
                    rec = {"kind":"clock", "id":i,"db":anon[idx[i]["db"]],"order":rep,"arm":arm,
                           "ms":duration,"V":len(trace),"X":0,"selected":slot,"trace":trace,
                           "logp":bought,"forward_ms":forward_ms,"same_literal":same_literal}
                    print(packed(rec), file=out, flush=True)
        env["runner_ms"] = ms(at_entry)
        save("environment.json", env)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--work", required=True, type=Path, help="private CUDA-host directory with lever.zip, lever-db and lever-model")
    args.add_argument("--output", required=True, type=Path, help="new or empty measurement output directory")
    options = args.parse_args()
    ROOT = options.work.resolve()
    RESULT = options.output.resolve()
    RESULT.mkdir(exist_ok=True, parents=True)
    if any(RESULT.iterdir()):
        args.error("choose a new or empty output directory")
    if not __debug__:
        args.error("use Python with assertions enabled")
    main()
