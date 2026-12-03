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
from time import perf_counter_ns, sleep
import subprocess
from itertools import permutations
from watch import now, beats, segment, power_log
from zipfile import ZipFile

at_entry = perf_counter_ns()
HERE = Path(__file__).resolve().parent
UP = HERE / "historical"
sys.path.insert(0, str(HERE.parent))
import torch
from transformers import AutoTokenizer, T5ForConditionalGeneration
from native_helpers import connection, digest, lines, packed, collect, unordered_limit, prompt
from scoring import f32, shared
from sample import sample

STATE_SHA = "702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf"
VOLATILE = re.compile(r"""\b(?:current_(?:date|time|timestamp)|random(?:blob)?)\b|['"]now['"]""", re.I)


def ms(start):
    return (perf_counter_ns() - start) / 1e6


def device_power():
    fields="pstate,power.draw,power.limit,temperature.gpu,clocks.current.graphics,clocks.current.memory"
    try:
        values=subprocess.check_output(["nvidia-smi","--query-gpu="+fields,"--format=csv,noheader,nounits"],
                                       text=True,timeout=10).strip().splitlines()
        return [dict(zip(fields.split(","),line.split(", "),strict=True)) for line in values]
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        return {"unavailable":type(exc).__name__}


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(filename, obj):
    (RESULT / filename).write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def prepare():
    seal = json.loads((UP / "lever-manifest.json").read_bytes())
    tape = lines(UP / "lever-tape.jsonl.gz")
    signatures = {q["id"]: q["tokens"] for q in lines(UP / "lever-tokens.jsonl.gz")}
    roster = sample()
    assert roster == json.loads((HERE.parent/"panel.json").read_text())
    panel = [(q["rank"],q["id"]) for q in roster]
    ranked = sorted(seal["db_images"])
    idx = {q["id"]:q for q in tape}
    anon = {db:db for db in ranked}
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
    assert torch.cuda.is_available() and "5080" in torch.cuda.get_device_name()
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
    with torch.inference_mode(), torch.autocast(device_type="cuda",enabled=False):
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
               "gpu_capability":list(torch.cuda.get_device_capability()),"engine":"eager singleton teacher-forced",
               "float_dtype":str(next(model.parameters()).dtype),"cuda_autocast":torch.is_autocast_enabled(),
               "cuda_matmul_tf32":torch.backends.cuda.matmul.allow_tf32,"cudnn_tf32":torch.backends.cudnn.allow_tf32,
               "deterministic":torch.are_deterministic_algorithms_enabled(),"score_coordinates":[no,yes],
               "sqlite_deadline_seconds":2,"token_limit":512,"restored_inputs":"exact token and SQL fingerprints",
               "driver":subprocess.check_output(["nvidia-smi","--query-gpu=driver_version","--format=csv,noheader"],text=True).strip(),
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
        def block(pos, qid, attempt):
            texts, priors, tokens, answers, header, prep, sql_ms, nx = inputs[qid]
            keys = [tuple(t) for t in tokens]
            block_start=now()
            db=idx[qid]['db']
            ref_scores={}
            ref_ms=[]
            torch.cuda.synchronize()
            start=perf_counter_ns()
            for k in keys:
                if k not in ref_scores:
                    t0=perf_counter_ns()
                    ref_scores[k]=one(k)
                    ref_ms.append(ms(t0))
            scores=[f32(p+ref_scores[k]) for p,k in zip(priors,keys,strict=True)]
            ranking=sorted(range(len(keys)),key=lambda j:-scores[j])
            target=ranking[0]
            torch.cuda.synchronize()
            ref=dict(kind='reference',id=qid,db=db,attempt=attempt,ms=ms(start),target=target,ranking=ranking,
                     header=header,logp=[ref_scores[k] for k in keys],forward_ms=ref_ms,V=len(ref_scores),
                     prepare_ms=prep,sql_cache_ms=sql_ms,sql_unique=nx)
            rows=[ref]
            sequence=list(permutations(('Full','G','R')))[pos%6]
            for rep,arm in enumerate(sequence+sequence[::-1]):
                torch.cuda.synchronize()
                begin=now()
                ps=[f32(p) for p in priors]
                ks=[tuple(t) for t in tokens]
                bought, elapsed, trace=[],[],[]
                def purchase(j):
                    t0=perf_counter_ns()
                    value=one(tokens[j])
                    elapsed.append(ms(t0))
                    bought.append(value)
                    return value
                if arm=='Full':
                    paid={}
                    for j,k in enumerate(ks):
                        if k not in paid:
                            paid[k]=purchase(j)
                            trace.append(j)
                    sel=max(range(len(ks)),key=lambda j:f32(ps[j]+paid[ks[j]]))
                else:
                    sel,trace=shared(texts,answers,ps,ks,purchase,arm)
                delivery=texts[sel]
                torch.cuda.synchronize()
                end=now()
                assert all(val==ref_scores[keys[j]] for val,j in zip(bought,trace,strict=True))
                assert delivery==texts[target] or arm=='G' and answers[sel]==answers[target]
                rows.append(dict(kind='service',arm=arm,id=qid,db=db,attempt=attempt,position=rep,
                                 ms=(end[1]-begin[1])/1e6,begin=begin,end=end,selected=sel,delivered_sha=digest(delivery),
                                 same_literal=delivery==texts[target],V=len(trace),X=0,trace=trace,logp=bought,forward_ms=elapsed))
            return rows, dict(id=qid,attempt=attempt,begin=block_start,end=now())
        hp=RESULT/'heartbeat.csv'
        done=RESULT/'heartbeat.stop'
        proc=subprocess.Popen([sys.executable,str(HERE/'watch.py'),str(hp),str(done)])
        pending=list(enumerate(i for _,i in panel))
        all_bounds=[]
        env["gpu_before_timed_blocks"]=device_power()
        start_run=now()
        try:
            for _ in range(50):
                if hp.exists() and hp.stat().st_size>0: break
                sleep(.1)
            if not hp.exists(): raise RuntimeError('heartbeat unavailable')
            with (RESULT/'services.jsonl').open('x',encoding='utf-8',newline='\n') as out:
                for attempt in range(3):
                    bounds=[]
                    for pos,qid in pending:
                        rec,lim=block(pos,qid,attempt)
                        for row in rec: print(packed(row),file=out)
                        out.flush()
                        bounds.append(lim)
                    sleep(1)
                    hb=beats(hp)
                    power=power_log(start_run[0])
                    for lim in bounds:
                        lim['flags'],lim['max_gap_s']=segment(hb,lim['begin'],lim['end'],power['events'])
                    all_bounds.extend(bounds)
                    retry={l['id'] for l in bounds if l['flags']}
                    save('power.json',dict(start=start_run,end=now(),windows=power,blocks=all_bounds))
                    pending=[(pos,i) for pos,i in pending if i in retry]
                    if not pending:break
        finally:
            done.touch()
            proc.wait(timeout=3)
            done.unlink()
        env["gpu_after_timed_blocks"]=device_power()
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
