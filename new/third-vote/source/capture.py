"""Only run on the CUDA worker after the entire generated SQL/completion bank is sealed."""
import argparse
from collections import Counter
import json
from pathlib import Path
from capture_native import acquire, connect, live_read, plan
from intake import save,sha
from lexical import lex

def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--n",type=int,choices=(48,),default=48);p.add_argument("--db",type=Path);args=p.parse_args();root=args.root
    sealed=json.loads((root/"generation-seal.json").read_bytes())
    fams=json.loads((root/"split.json").read_bytes())["selected"]
    selected=[{"id":q["i"],"cluster":i} for i,f in enumerate(fams) for q in f["questions"]]
    raw=[json.loads(line) for line in (root/"generated-private.jsonl").read_bytes().splitlines()]
    assert len(raw)==len(sealed)==len(selected)==args.n
    observed_seconds=0.
    from time import perf_counter
    out=[]
    for row,seal,sel in zip(raw,sealed,selected,strict=True):
        assert (row["id"],row["cluster"])==(seal["id"],seal["cluster"])==(sel["id"],sel["cluster"])
        con=connect(root/("db-"+str(row["cluster"])+".sqlite"))
        sql=row["sql"]
        assert len(sql)==8 and [sha(s) for s in sql]==seal["sql_sha"]
        assert [sha(s) for s in row["completions"]]==seal["completion_sha"]
        unique,weights,slots,u,dynamic,ordered=plan(sql,"TableQA-8")
        full,weak={},{}
        statuses=[];numeric=[]
        dense=[]
        keys={}
        key_members={}
        lexical_ids=[]
        for i,s in enumerate(unique):
            st=perf_counter();observe=live_read(con,s);observed_seconds+=perf_counter()-st
            acquire(u,i,observe,weak)
            v=u[i];statuses.append(observe[0]);numeric.append(any(type(x) in (int,float) for rr in observe[2] for x in rr))
            f=full.setdefault(v["full"],len(full)) if v["native"]>=0 else -1
            dense.append(f)
            seq=lex(s) if not dynamic else None
            k=("tokens",seq) if seq is not None else ("raw",s)
            j=keys.setdefault(k,len(keys))
            owner=key_members.setdefault(j,i)
            assert (u[owner]["native"],dense[owner],statuses[owner])==(v["native"],f,statuses[i])
            lexical_ids.append(j)
        out.append({"panel":"DuSQL-8","question":row["id"],"cluster":row["cluster"],
           "slots":slots,"status":statuses,"weak":[v["native"] for v in u],"full":dense,
           "nweak":[v["native_rows"] for v in u],"nrows":[v["rows"] for v in u],"width":[v["width"] for v in u],
           "shape":[v["shape"] for v in u],"order_sensitive":ordered,"dynamic":bool(dynamic),
           "numeric":numeric,"blank":[i for i,s in enumerate(unique) if not s.strip()],"lexical":lexical_ids})
        con.close()
    save(root/"execution.json",out)
    save(root/"third-cost.json",dict(execution_dispatches=sum(len(r["status"]) for r in out),execution_seconds=observed_seconds,sqlite=__import__("sqlite3").sqlite_version,sqlglot=__import__("sqlglot").__version__))
if __name__=="__main__":main()
