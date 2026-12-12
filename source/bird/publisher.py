"""Call the two locked upstream selector functions on captured per-slot results."""
import ast
import gzip
import hashlib
import json
from pathlib import Path
import random
import re


def sha(b):
    return hashlib.sha256(b).hexdigest()


def source_function(file, expected, name):
    raw=Path(file).read_bytes()
    assert sha(raw)==expected
    funcs=[v for v in ast.parse(raw).body if isinstance(v,ast.FunctionDef) and v.name==name]
    assert len(funcs)==1
    return compile(ast.Module(body=funcs,type_ignores=[]),file,"exec")


def main():
    draws=[r["pred_sqls"] for r in json.loads(Path("preds.json").read_bytes())]
    rows=[json.loads(l) for l in gzip.decompress(Path("tape.jsonl.gz").read_bytes()).splitlines()]
    pub=json.loads(Path("publisher.json").read_bytes())
    code=source_function("evaluate_bird.py","5ae11cdb48afe7ce1920c51fa549f5a5b0fe0c643248a189c56bd4e855ec771a","major_voting")
    fmt={"re":re}
    exec(source_function("evaluate_spider.py","a31432e9ed3d09a3dd5f57ed959cc6c09f4766522da6c98a4e52b5e4d12133b7","format_sql"),fmt)
    out={}
    for method in ("spider","bird"):
        execution=[]
        for q,(row,slots) in enumerate(zip(rows,draws,strict=True)):
            for j,(slot,text) in enumerate(zip(row["slots"],slots,strict=True)):
                assert sha(text.encode())==row["raw_hashes"][slot]
                assert sha(fmt["format_sql"](text).encode())==row["form_hashes"][slot]
                native=row["u"][slot][method]["native"]
                execution.append(dict(data_idx=q*8+j,sql=text,valid=int(native>=0),query_result=native))
        ns={"random":random.Random(42),"print":lambda *args:None}
        def deliver(*args,**kwargs):
            ns["execution_results"] = list(reversed(execution))  # callback order is irrelevant
        ns["execute_sqls_parallel"]=deliver
        exec(code,ns)
        result=ns["major_voting"]([],[],8,method=="bird")
        fn=fmt["format_sql"] if method=="spider" else (lambda text:text)
        returned=[fn(s) for s in result]
        out[method]=[sha(s.encode()) for s in returned]
        assert len(out[method])==len(rows)
        print(method,"publisher agreement",sum(s==fn(a) for s,a in zip(returned,pub,strict=True)))
    data=json.dumps(out,sort_keys=True,separators=(",",":")).encode()
    with Path("publisher-check.json.gz").open("wb") as fp,gzip.GzipFile(filename="",fileobj=fp,mode="wb",mtime=0) as z:
        z.write(data)

if __name__=="__main__":
    main()
