"""Fresh Qwen sampling and same-device LEVER selection on a single host."""
from hashlib import sha1
import json
import math
from pathlib import Path
import re
from time import perf_counter_ns as clock

from batch_service import render, solve
from generation_preview import preview
from inputs import write_json
from policy import capture, sha
from scorer import DATA, checksum
from services import distribution, exhaustive, prove

SYSTEM = "Write exactly one executable SQLite SELECT answering the question. Return SQL alone, with no explanation or markdown."


def verify_qwen(path):
    path=Path(path)
    meta=json.loads((DATA/"qwen-files.json").read_text())
    for name,expected in meta["files"].items():
        p=path/name
        if "sha256" in expected:
            ok=checksum(p)==expected["sha256"]
        else:
            contents=p.read_bytes()
            ok=sha1(f"blob {len(contents)}\0".encode()+contents).hexdigest()==expected["git_sha1"]
        if not ok:
            raise ValueError(f"Incorrect Qwen checkpoint file {name}")
    return meta["revision"]


def clean_sql(raw):
    blocks=re.findall(r"```(?:sqlite|sql)?\s*\n?(.*?)```",raw,re.S|re.I)
    return (blocks[0] if len(blocks)==1 else raw).strip()


def select(q,arm,width,certs,conn,model):
    start=clock()
    m=render(q,model)
    rendered=clock()
    def get(key):
        value,work=capture(key[1],conn)
        return value,work["executed"]
    selected=solve(q,m,width,arm,dict(certs) if arm=="PG" else {},get,model.score)
    end=clock()
    return m,dict(arm=arm,B=width,select_ns=end-start,render_ns=rendered-start,**selected)


def generation(qs,conns,model,generator_path,out,smoke,online=None):
    gen=online
    assert gen is not None
    ddl={}
    for db,conn in conns.items():
        ddl[db]="\n".join(row[0].decode() for row in conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ) if row[0])
    measured=[]
    # Warm both resident models before opening the primary measurement interval.
    gen.draws({"id":-99,"question":"Return one."},"CREATE TABLE example(a INTEGER);",0)
    model.score([[5,4,1]]*4)
    write_json(out/"generator.json",dict(
        checkpoint="Qwen/Qwen2.5-Coder-7B-Instruct",revision=gen.revision,weights="BF16",
        backend=("vLLM 0.11.1 on the same GPU, one loopback chat request with n=5" if online
                 else "Transformers eager, five parallel sequences per generate call"),
        vllm_flags=({"gpu_memory_utilization":.55,"tensor_parallel_size":1,"prefix_caching":True,
                      "max_model_len":8192,"max_num_seqs":16,"logprobs_mode":"processed_logprobs"} if online else None),
        temperature=.7,top_p=.9,top_k=40,max_new_tokens=192,seed="e5-hf-v1/{release_id}/{first_slot}",
        prior="sum post-warper normalized chosen-content-token log probabilities; EOS and pad excluded",

    ))
    journal=model.journal
    for n in (5,):
        for rank,q in enumerate(qs):
            i=q["id"]
            old=journal.get("generation",[n,i])
            if old is not None:
                measured.append((n,old["record"]["inline_total_ns"]))
                continue
            db=q["db"]
            begin=clock()
            calls=gen.draws(q,ddl[db],0)
            sampled=clock()
            native={}
            certs={}
            programs=[]
            for c in calls:
                code=c["sql"]
                if code not in native:
                    native[code],certs[db,code],_=preview(code,conns[db])
                programs.append(dict(code=code,lower_code=code.lower(),gen_prob=c["prior"],exec_result=native[code]))
            row=dict(q,programs=programs)
            materialized=clock()
            arm=("R","S","U")[rank%3]
            width=(1,4)[rank//3%2]
            m,inline=select(row,arm,width,certs,conns[db],model)
            end=clock()
            services=[inline]
            refs={}
            for b in (1,4):
                target,scores=exhaustive(m,model,b)
                refs[b]=dict(winner=target,scores=scores)
                for a in ("R","S","U","PG"):
                    if (a,b)!=(arm,width):
                        _,alt=select(row,a,b,certs,conns[db],model)
                        services.append(alt)
            for r in services:
                ref=refs[r["B"]]
                r["exact"]=prove(q,m,r["slot"],ref["winner"],r["arm"],certs)
                assert all(block["scores"]==[ref["scores"][j] for j in block["inputs"]]
                           for block in r["batches"])
                r["linked_sum_ns"]=materialized-begin+r["select_ns"]
            samples=dict(id=i,db=db,N=n,first_reused=0,
                         draws=calls)
            record=dict(id=i,db=db,N=n,fresh_draws=n,gen_ns=sampled-begin,
                        preview_ns=materialized-sampled,preview_count=len(native),
                        preview_failure=sum(v=="ERROR" for v in native.values()),
                        inline_arm=arm,inline_width=width,inline_total_ns=end-begin,
                        literals=[sha(t.encode()) for t in m["texts"]],priors=m["priors"],
                        references=refs,services=services)
            journal.add("generation",[n,i],dict(record=record,samples=samples))
            measured.append((n,end-begin))
            print(f"generation pool {n}, question {i}, inline {(end-begin)/1e9:.3f} s",flush=True)
    journal.export("generation","services.jsonl",lambda x:[x["record"]])
    journal.export("generation","generated.jsonl",lambda x:[x["samples"]])
    return dict(primary_five=len(measured),fresh_draws=5*len(measured),
                primary_five_ms=distribution([ns/1e6 for n,ns in measured]))
