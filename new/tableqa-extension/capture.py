"""Only run on the CUDA worker after the entire generated SQL/completion bank is sealed."""
import argparse
from collections import Counter
import json
from pathlib import Path
from capture_native import acquire, connect, live_read, plan
from intake import save,sha
from lexical import lex

def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--n",type=int,choices=(32,64,96),default=96);p.add_argument("--db",type=Path);args=p.parse_args();root=args.root
    sealed=json.loads((root/"generation-seal.json").read_bytes())
    selected=json.loads((root/"selection.json").read_bytes())
    raw=[json.loads(line) for line in (root/"generated-private.jsonl").read_bytes().splitlines()]
    assert len(raw)==len(sealed)==len(selected)==args.n
    con=connect(args.db or root/"sources/db")
    out=[]
    for row,seal,sel in zip(raw,sealed,selected,strict=True):
        assert (row["id"],row["cluster"])==(seal["id"],seal["cluster"])==(sel["id"],sel["cluster"])
        sql=row["sql"]
        assert len(sql)==8 and [sha(s) for s in sql]==seal["sql_sha"]
        assert [sha(s) for s in row["completions"]]==seal["completion_sha"]
        unique,weights,slots,u,dynamic,ordered=plan(sql,"TableQA-8")
        full,weak={},{}
        statuses=[]
        dense=[]
        keys={}
        key_members={}
        lexical_ids=[]
        for i,s in enumerate(unique):
            observe=live_read(con,s)
            acquire(u,i,observe,weak)
            v=u[i];statuses.append(observe[0])
            f=full.setdefault(v["full"],len(full)) if v["native"]>=0 else -1
            dense.append(f)
            seq=lex(s) if not dynamic else None
            k=("tokens",seq) if seq is not None else ("raw",s)
            j=keys.setdefault(k,len(keys))
            owner=key_members.setdefault(j,i)
            assert (u[owner]["native"],dense[owner],statuses[owner])==(v["native"],f,statuses[i])
            lexical_ids.append(j)
        out.append({"panel":"TableQA-8","question":row["id"],"cluster":row["cluster"],
           "stratum":sel["stratum"],"slots":slots,"status":statuses,"weak":[v["native"] for v in u],"full":dense,
           "nweak":[v["native_rows"] for v in u],"nrows":[v["rows"] for v in u],"width":[v["width"] for v in u],
           "shape":[v["shape"] for v in u],"order_sensitive":ordered,"dynamic":bool(dynamic),
           "blank":[i for i,s in enumerate(unique) if not s.strip()],"lexical":lexical_ids})
    con.close()
    (root/f"new-{args.n}.jsonl").write_text("".join(json.dumps(r,sort_keys=True,separators=(",",":"))+"\n" for r in out),encoding="utf-8")
if __name__=="__main__":main()
