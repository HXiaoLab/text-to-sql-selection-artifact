from pathlib import Path
import json,hashlib,shutil,zipfile
from urllib.request import urlopen
DPC = "f75c759e58cc5b2b2a0d9b5227e38536e9a248ad"
EVAL = "e97acc546ecbee8fa27fa8dbf025ef61493a876c"
CAND = "Qwen2.5-Coder-7B-Instruct_SPIDER_Test.json"
GDRIVE = "https://drive.usercontent.google.com/download?export=download&confirm=t&id="
SPIDER_URL = GDRIVE + "1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J"
SUITE_URL = GDRIVE + "1mkCx2GOFIqNesD4y8TDAO1yX1QZORP5w"
CAND_URL = f"https://raw.githubusercontent.com/HKUSTDial/DPC/{DPC}/results/candidates/{CAND}"
SOURCE_SHA = "00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b"
CAND_SHA = "d03e3cbf06a8b1a8d972b745cdb562853d463e54d3d21dfd0e3007eba5e2873d"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def acquire(url, dest, expected=None):
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".partial")
        with urlopen(url, timeout=120) as src, tmp.open("wb") as out:
            shutil.copyfileobj(src, out)
        tmp.replace(dest)
    with dest.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if expected and digest != expected:
        raise ValueError(f"Fingerprint mismatch for {dest.name}")
    return {"url": url, "sha256": digest, "bytes": dest.stat().st_size}



def main():
    target=Path.cwd()
    yale=target/'spider_data.zip'
    acquire(SPIDER_URL,yale,SOURCE_SHA)
    acquire(CAND_URL,target/CAND,CAND_SHA)
    candidates=json.loads((target/CAND).read_bytes())
    with zipfile.ZipFile(yale) as z:
        qs=json.loads(z.read('spider_data/test.json'))
        for db in sorted({q['db_id'] for q in qs}):
            assert Path(db).name==db
            dest=target/'original'/db/(db+'.sqlite')
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(z.read(f'spider_data/test_database/{db}/{db}.sqlite'))
    with (target/'policy.jsonl').open('w') as f:
        for i,q in enumerate(qs):
            r=dict(qid=i,db_id=q['db_id'],question=q['question'],candidates=candidates[str(i)])
            print(json.dumps(r,ensure_ascii=False,separators=(',',':')),file=f)
if __name__=='__main__':main()
