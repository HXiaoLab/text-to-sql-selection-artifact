"""Replay the 160-question CUDA expansion and 32 historical MLX questions from numeric observations."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
from analyze import compute
from check import check
from roster import verify as verify_roster

def verify_payload():
    names=set()
    for row in (HERE/"SHA256SUMS").read_text(encoding="utf-8").splitlines():
        expected,member=row.split("  ",1)
        path=(HERE/member).resolve()
        if member in names or not path.is_relative_to(HERE):
            raise ValueError(f"invalid checksum member {member}")
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError(f"checksum mismatch for {member}")
        names.add(member)
    return len(names)

def equal(a,b,path):
    if isinstance(a,dict):
        if not isinstance(b,dict) or set(a)!=set(b):raise ValueError(f"key mismatch {path}")
        for k,v in a.items():equal(v,b[k],path+"/"+k)
    elif isinstance(a,(list,tuple)):
        if not isinstance(b,(list,tuple)) or len(a)!=len(b):raise ValueError(f"length mismatch {path}")
        for i,(x,y) in enumerate(zip(a,b)):equal(x,y,path+"/"+str(i))
    elif isinstance(a,float):
        if not math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-10):raise ValueError(f"numeric difference {path}")
    elif a!=b:raise ValueError(f"value mismatch {path}")

def load(p):
    return json.loads(p.read_bytes())

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    opts=parser.parse_args()
    if not __debug__:parser.error("require Python with assertions enabled")
    out=opts.output.resolve();out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):parser.error("choose a new or empty output directory")
    checksum_count=verify_payload();sample=verify_roster(HERE)
    summary,detail=compute(HERE)
    equal(load(HERE/"results.json"),summary,"results")
    equal(load(HERE/"decisions.json"),detail,"decisions")
    audit=check(HERE)
    equal(load(HERE/"independent.json"),audit,"audit")
    repeats=load(HERE/"regeneration-receipt.json")
    seals={row["id"]:row for file in [HERE/"generation-seal.json",HERE/"confirmation/generation-seal.json"]
           for row in load(file)}
    for q in repeats["rows"]:
        s=seals[q["id"]]
        assert [x==y for x,y in zip(q["sql_sha"],s["sql_sha"],strict=True)]==q["sql_matches"]
        assert [x==y for x,y in zip(q["completion_sha"],s["completion_sha"],strict=True)]==q["completion_matches"]
    assert repeats["sql_matches"]==sum(sum(q["sql_matches"]) for q in repeats["rows"])
    assert repeats["completion_matches"]==sum(sum(q["completion_matches"]) for q in repeats["rows"])
    receipt={"manifest_entries":checksum_count,"roster":sample,"new_draws":summary["all_CUDA_160"]["counts"]["draws"],
             "new_bills_and_deliveries":audit["bills_and_deliveries"],"repeat_SQL_count":repeats["sql_matches"],
             "repeat_completion_count":repeats["completion_matches"]}
    for name,value in [("summary.json",summary),("review.json",receipt),("independent.json",audit)]:
        (out/name).write_text(json.dumps(value,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(receipt,sort_keys=True))
if __name__=="__main__":main()
