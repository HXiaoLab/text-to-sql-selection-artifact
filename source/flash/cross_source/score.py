"""Rebuild the two cross-source banks with the published scoring inputs and fixed weights."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'external' / 'sampling'))
from model import Flash
from prepare import schema
from service import exhaustive


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',choices=['omni','luthor'])
    p.add_argument('checkpoint',type=Path)
    p.add_argument('pool',type=Path)
    p.add_argument('output',type=Path)
    args=p.parse_args()
    panel=json.loads((HERE/'slot-sha256.json').read_text())[args.source]
    seal={str(r['id']):r['hashes'] for r in panel}
    m=Flash(args.checkpoint)
    m.warm()
    used=set()
    with args.pool.open() as f,args.output.open('x') as out:
        for line in f:
            q=json.loads(line)
            if q['qid'] not in seal:
                continue
            assert [hashlib.sha256(s.encode()).hexdigest() for s in q['sqls']]==seal[q['qid']]
            used.add(q['qid'])
            def builder(con, item):
                return schema(Path(item["db_path"]),Path(item["description_dir"]))
            result=exhaustive(q,m,builder if args.source=="luthor" else None)
            print(json.dumps(result,separators=(',',':')),file=out,flush=True)
    assert used==set(seal)


if __name__=='__main__':main()
