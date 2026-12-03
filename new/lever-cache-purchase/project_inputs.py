"""Release only source coordinates needed to verify prepay and preview eligibility."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

def sha(data): return hashlib.sha256(data).hexdigest()

def serial(value): return json.dumps(value,separators=(",",":"),ensure_ascii=True).encode()

def main(archive,recipe,target):
    manifest=json.loads((recipe/"source/historical/lever-manifest.json").read_bytes())
    with ZipFile(archive) as z: member=z.read("spider/spider_codex_verification_dev.jsonl")
    assert sha(member)==manifest["member"]
    enrolled={r["id"]:r["db"] for r in json.loads((recipe/"panel.json").read_bytes())}
    output=[]
    for i,line in enumerate(member.splitlines()):
        if i not in enrolled: continue
        raw=json.loads(line)
        db=raw["metadata"]["db_id"]
        assert db==enrolled[i]
        slots=[]
        for p in raw["generated_programs"]:
            preview=p["exec_result"]
            key=["immutable-ordered-v1",manifest["db_images"][db],p["code"]]
            slots.append(dict(literal=sha(p["code"].encode()),
                              partial=hashlib.sha256(b"jan-payback-v1"+serial(key)).digest()[0]<128,
                              view=None if isinstance(preview,str) else sha(serial(preview)),
                              view_rows=None if isinstance(preview,str) else len(preview["data"])))
        output.append(dict(id=i,db=db,question=sha(raw["metadata"]["question"].encode()),slots=slots))
    target.write_bytes(serial(output)+b"\n")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for k in ("archive","recipe","output"):parser.add_argument(k,type=Path)
    opt=parser.parse_args()
    main(opt.archive,opt.recipe,opt.output)
