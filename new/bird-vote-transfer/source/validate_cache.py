"""Check every reused legacy digest on the capture engine and repair affected complete pools."""
import gzip
import json
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import capture as cap


def validate(job):
    q, family, draws, old, timings = job
    cached = cap.reusable(draws,old,timings)
    bad = []
    for s, expected in cached.items():
        raw = cap.execute(Path("db",family+".sqlite"),s,True)
        different = sorted(k for k in set(raw)|set(expected) if raw.get(k)!=expected.get(k))
        if different:
            bad.append([cap.sha(s.encode()),different])
    return q,len(cached),bad


def main():
    source=json.loads(Path("preds.json").read_bytes())
    rows=cap.jsonl("roster.jsonl")
    old={r["id"]:r["slots"] for r in cap.jsonl("cache.jsonl")}
    graded=json.loads(gzip.decompress(Path("capture.json.gz").read_bytes()))
    jobs=[]
    for q in sorted(old):
        draws=source[q]["pred_sqls"]
        assert [cap.sha(s.encode()) for s in draws]==rows[q]["slots_sha256"]
        times={v["sql_hash"]:v for v in graded[q]["executions"]}
        jobs.append((q,rows[q]["family"],draws,old[q],times))
    if "--repair" not in sys.argv:
        with ProcessPoolExecutor(2) as pool:
            rev=list(pool.map(validate,jobs))
        rep={"engine":sqlite3.sqlite_version,"checked":sum(n for _,n,_ in rev),
             "different":{str(q):bad for q,n,bad in rev if bad},
             "affected_queries":sum(len(bad) for q,n,bad in rev)}
        Path("cache-validation.json").write_text(json.dumps(rep,sort_keys=True,indent=2))
        print(rep["checked"],rep["affected_queries"])
    else:
        rep=json.loads(Path("cache-validation.json").read_bytes())
        pass1={}
        for q,db,draws,_,times in jobs:
            if str(q) in rep["different"]:
                path=Path("observations",str(q)+".json")
                oldpath=path.with_suffix(".prior")
                if not oldpath.exists():
                    path.rename(oldpath)
                pass1[str(q)]=json.loads(oldpath.read_bytes())["physical"]
                cap.capture((q,db,draws,[],times))
        rep["replaced_first_pass_physical"]=pass1
        Path("cache-validation.json").write_text(json.dumps(rep,sort_keys=True,indent=2))
        print("repaired",len(pass1))

if __name__=="__main__":
    main()
