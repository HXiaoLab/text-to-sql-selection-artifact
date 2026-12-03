"""Run from a staged, pinned original artifact on a CUDA worker."""
import argparse
from collections import Counter
from importlib.metadata import version
from itertools import product
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import sqlite3
import subprocess
import sys
import time
from zipfile import ZipFile

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM","false")
from policy import State, SQLText, acquire, cert_key, elapsed, f32, selected_partial, serial, sha, solve
from native_helpers import connection, prompt
from watch import beats, now, power_log, segment
import torch
from transformers import AutoTokenizer, T5ForConditionalGeneration

def file_digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle,"sha256").hexdigest()

def save_json(path, data):
    path.write_text(json.dumps(data,indent=2,sort_keys=True)+"\n",encoding="utf-8")

def startup(work, source):
    manifest=json.loads((source/"historical/lever-manifest.json").read_bytes())
    model_dir=work/"lever-model"
    model_sha="702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf"
    hashes=json.loads((source/"model-files.json").read_bytes())
    for filename,expected in {**hashes,"pytorch_model.bin":model_sha}.items():
        assert file_digest(model_dir/filename)==expected
    assert file_digest(work/"lever.zip")==manifest["files"]["lever.zip"]
    with ZipFile(work/"lever.zip") as archive:
        member=archive.read("spider/spider_codex_verification_dev.jsonl")
    assert sha(member)==manifest["member"]
    roster_path=source.parent/"panel.json"
    assert file_digest(roster_path)=="09c054365e8e3579d1aacdb6b0a3bfc374c1da82cc45a88e78723b09022b3ba0"
    roster=json.loads(roster_path.read_bytes())
    frame=member.splitlines()
    requests={}
    conns={}
    for r in sorted(roster,key=lambda q:q["id"]):
        qid,db=r["id"],r["db"]
        raw=json.loads(frame[qid])
        meta=raw["metadata"]
        assert meta["db_id"]==db
        requests[qid]=(db,meta["question"],[{k:p[k] for k in ("code","lower_code","exec_result","gen_prob")}
                                            for p in raw["generated_programs"]])
        if db not in conns:
            dbfile=work/"lever-db"/(db+".sqlite")
            assert file_digest(dbfile)==manifest["db_images"][db]
            conn=connection(dbfile)
            conn.text_factory=SQLText
            allowed={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE}
            conn.set_authorizer(lambda action,a,b,d,t:sqlite3.SQLITE_OK if action in allowed and
                                not (action==sqlite3.SQLITE_FUNCTION and str(b).lower() in {"load_extension","readfile","writefile"}) else sqlite3.SQLITE_DENY)
            conns[db]=conn
    torch.set_num_threads(3)
    torch.use_deterministic_algorithms(True)
    torch.backends.cuda.matmul.allow_tf32=False
    torch.backends.cudnn.allow_tf32=False
    assert "3070" in torch.cuda.get_device_name()
    started=time.perf_counter_ns()
    tok=AutoTokenizer.from_pretrained(model_dir,local_files_only=True,use_fast=True)
    model=T5ForConditionalGeneration.from_pretrained(model_dir,local_files_only=True).float().eval().to("cuda")
    no,yes=[tok.encode(s,add_special_tokens=False)[0] for s in ("no","yes")]
    assert (no,yes)==(150,4273)
    def one(ids):
        vector=torch.tensor([ids],device="cuda",dtype=torch.long)
        output=model(input_ids=vector,attention_mask=torch.ones_like(vector),
                     decoder_input_ids=torch.zeros((1,1),device="cuda",dtype=torch.long),use_cache=False)
        logp=output.logits[:,0,[no,yes]].float().log_softmax(-1)[0,1]
        torch.cuda.synchronize()
        return logp.item()
    warm=tok("Should this SQL answer be accepted?",return_tensors="pt").to("cuda")
    value=one(warm.input_ids[0].tolist())
    gold=model.generate(**warm,max_new_tokens=2,num_beams=1,do_sample=False,return_dict_in_generate=True,output_scores=True)
    delta=abs(gold.scores[0][:,[no,yes]].float().log_softmax(-1)[0,1].item()-value)
    assert delta<.001
    env=dict(checkpoint=model_sha,device=torch.cuda.get_device_name(),gpu_capability=list(torch.cuda.get_device_capability()),
             cuda=torch.version.cuda,sqlite=sqlite3.sqlite_version,python=platform.python_version(),torch=torch.__version__,
             libs={k:version(k) for k in ("transformers","tokenizers","pandas","numpy","sentencepiece","protobuf")},
             tf32=torch.backends.cuda.matmul.allow_tf32,cudnn_tf32=torch.backends.cudnn.allow_tf32,autocast=torch.is_autocast_enabled(),
             warmup_delta=delta,startup_ms=elapsed(started),driver=subprocess.check_output(
                 ["nvidia-smi","--query-gpu=driver_version","--format=csv,noheader"],text=True).strip())
    return requests,conns,manifest["db_images"],tok,one,env

def service(request,image,state,arm,tok,conn,one):
    started=time.perf_counter_ns()
    db,q,programs=request
    # Full key equality, with the actual supplied request and fixed deployment context.
    memo=(image,q,tuple((p["code"],p["lower_code"],serial(p["exec_result"]),p["gen_prob"]) for p in programs))
    if memo in state.outputs:
        delivery=state.outputs[memo]
        return dict(memo=True,ms=elapsed(started),literal=sha(delivery.encode()))
    texts=[p["code"] for p in programs]
    prompts=[prompt(q,p) for p in programs]
    tokens=[tuple(t) for t in tok(prompts,truncation=True,max_length=512)["input_ids"]]
    priors=[f32(p["gen_prob"]) for p in programs]
    keys=[cert_key(image,text) for text in texts]
    previews=[None if isinstance(p["exec_result"],str) else memo[2][j][2] for j,p in enumerate(programs)]
    cert_hits=sum(k in state.certs for k in dict.fromkeys(keys))
    sel,forwards,captures,hits,gates,literal=solve(arm,texts,previews,priors,tokens,keys,state,conn,one)
    delivery=texts[sel]
    state.outputs[memo]=delivery
    duration=elapsed(started)
    return dict(ms=duration,memo=False,slot=sel,literal=sha(delivery.encode()),literal_proof=literal,
                score_hits=hits,prior_key_hits=cert_hits,forwards=forwards,captures=captures,gates=gates)

def prepay(requests,images,conns,state_name):
    fresh=State()
    ledger=[]
    started=time.perf_counter_ns()
    if state_name!="empty":
        for qid,(db,q,programs) in requests.items():
            t0=time.perf_counter_ns()
            rows=[]
            for j,p in enumerate(programs):
                key=cert_key(images[db],p["code"])
                if key in fresh.certs or (state_name=="partial" and not selected_partial(key)):
                    continue
                rows.append(acquire(key,fresh,conns[db],j))
            ledger.append(dict(id=qid,items=rows,ms=elapsed(t0)))
    return fresh.certs,dict(state=state_name,ms=elapsed(started),rows=ledger,entries=len(fresh.certs))

def ref(requests,conns,tok,one,source,out):
    from native_helpers import collect, lines, packed, digest
    from policy import guard
    # Independent materialization/digest convention from the original artifact. Use raw
    # TEXT and BLOB discriminators so non-UTF-8 SQLite TEXT cannot alias binary data.
    class NativeText(bytes):
        def __repr__(self):
            return "TEXT("+super().__repr__()+")"
    signatures={q["id"]:q["tokens"] for q in lines(source/"historical/lever-tokens.jsonl.gz")}
    for c in conns.values():
        c.text_factory=NativeText
    with (out/"reference.jsonl").open("x",encoding="utf-8") as dest:
        for qid,(db,q,programs) in requests.items():
            tokens=[tuple(t) for t in tok([prompt(q,p) for p in programs],truncation=True,max_length=512)["input_ids"]]
            assert [digest(packed(ids)) for ids in tokens]==signatures[qid]
            scores={k:one(k) for k in dict.fromkeys(tokens)}
            results={}
            slots=[]
            for p,ids in zip(programs,tokens,strict=True):
                sql=p["code"]
                if sql not in results:
                    blocked=guard(sql)
                    results[sql]=({"status":blocked} if blocked else collect(sql,conns[db]))
                captured=results[sql]
                slots.append(dict(literal=sha(sql.encode()),status=captured["status"],result=captured.get("ord"),
                                  token=digest(packed(ids)),prior=f32(p["gen_prob"]),logp=scores[ids]))
            winner=max(range(len(slots)),key=lambda j:f32(slots[j]["prior"]+slots[j]["logp"]))
            print(json.dumps(dict(id=qid,db=db,slots=slots,winner=winner),separators=(",",":")),file=dest)
            dest.flush()

def main(args):
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    with torch.inference_mode(),torch.autocast(device_type="cuda",enabled=False):
        requests,conns,images,tok,one,env=startup(args.work,args.source)
        save_json(out/"environment.json",env)
        states=("empty","partial","all")
        pairs=list(product(states,("R","C","S","U")))
        ticker=subprocess.Popen([sys.executable,str(args.source/"watch.py"),str(out/"heartbeat.csv"),str(out/"stop")])
        gpu=subprocess.Popen([sys.executable,str(Path(__file__).with_name("telemetry.py")),str(out/"gpu.jsonl"),str(out/"stop"),str(os.getpid())])
        try:
            for rep in range(2):
                for attempt in range(2):
                    tag=f"r{rep}a{attempt}"
                    while not (out/"heartbeat.csv").exists() or (out/"heartbeat.csv").stat().st_size==0: time.sleep(.1)
                    begin=now()
                    contexts={}
                    builds=[]
                    for s in states:
                        certs,build=prepay(requests,images,conns,s)
                        builds.append(build)
                        for arm in ("R","C","S","U"):
                            contexts[s,arm]=State(certs=dict(certs))
                    save_json(out/(tag+"-build.json"),builds)
                    with (out/(tag+"-services.jsonl")).open("x",encoding="utf-8") as writer:
                        for idx,(qid,request) in enumerate(requests.items()):
                            db=request[0]
                            order=pairs[:]
                            random.Random(20261202+qid).shuffle(order)
                            if rep: order.reverse()
                            for pos,(s,arm) in enumerate(order):
                                state=contexts[s,arm]
                                params=(arm,tok,conns[db],one)
                                initial=service(request,images[db],state,*params)
                                memo=service(request,images[db],state,*params)
                                revisit=service(request,images[db],State(certs=dict(state.certs)),*params)
                                assert not initial["memo"] and memo["memo"] and not revisit["memo"]
                                row=dict(id=qid,db=db,state=s,arm=arm,position=pos,initial=initial,memo=memo,revisit=revisit)
                                print(json.dumps(row,separators=(",",":")),file=writer)
                            writer.flush()
                            if idx%10==9: print(tag,idx+1,flush=True)
                    end=now()
                    time.sleep(.65)
                    events=power_log(begin[0])
                    flags,gap=segment(beats(out/"heartbeat.csv"),begin,end,events["events"])
                    samples=[json.loads(s) for s in (out/"gpu.jsonl").read_bytes().splitlines() if s]
                    bad=[row for row in samples if begin[0]<=row["utc_ns"]<=end[0] and row["other_compute"]]
                    if bad: flags.append("other_compute")
                    save_json(out/(tag+"-integrity.json"),dict(begin=begin,end=end,flags=flags,gap=gap,power=events,other_compute_samples=len(bad)))
                    if not flags: break
            ref(requests,conns,tok,one,args.source,out)
        finally:
            (out/"stop").touch()
            ticker.wait(timeout=12)
            gpu.wait(timeout=12)
            for conn in conns.values(): conn.close()
    print("COMPLETE",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for k in ("work","source","output"):
        parser.add_argument("--"+k,required=True,type=Path)
    main(parser.parse_args())
