"""Choose an accession list before any new reference or service is measured."""
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'source' / 'historical'

def sample():
    with gzip.open(SOURCE/'lever-tape.jsonl.gz','rt') as f:
        frame = [(r['id'],r['db']) for line in f if (r:=json.loads(line))]
    old = {q['id'] for q in json.loads((SOURCE/'lever-clock-manifest.json').read_text())}
    cuda = {q['id'] for q in json.loads((SOURCE/'old-cuda-panel.json').read_text())}
    assert len(frame)==len(set(i for i,db in frame))==1032 and len(old)==20 and len(cuda)==79 and not old & cuda
    by_db = defaultdict(list)
    for i,db in frame:
        by_db[db]
        if i not in old|cuda:
            rank=hashlib.sha256(f'contract-lever-5080-v1|{db}|{i}'.encode()).hexdigest()
            by_db[db].append((rank, db, i))
    chosen, leftovers = [], []
    for rows in by_db.values():
        ordered=sorted(rows)
        chosen.extend(ordered[:5])
        leftovers.extend(ordered[5:])
    chosen.extend(sorted(leftovers)[:100-len(chosen)])
    assert len(chosen)==100 and len(by_db)==20
    return [{'rank':k,'db':db,'id':i} for k,db,i in sorted(chosen)]

if __name__=='__main__':
    print(json.dumps(sample(),sort_keys=True,indent=2))
