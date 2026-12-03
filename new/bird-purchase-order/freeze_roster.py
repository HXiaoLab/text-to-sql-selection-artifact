"""Construct the complete external census from source metadata and ordered draw hashes."""
from pathlib import Path
import argparse
import hashlib
import json
import re
from zip_source import archive

HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE / 'sources.json').read_bytes())

def sha(data):
    return hashlib.sha256(data).hexdigest()

def load_sources(cache):
    members = {'dev.json': ('data', 'data/bird/dev_20240627/dev.json'),
               'preds.json': ('pred', 'OmniSQL_eval_results/OmniSQL-7B_dev_bird/sampling_.json')}
    rows = []
    for name, (kind, member) in members.items():
        path = cache / name
        if not path.exists():
            with archive(kind, cache) as z:
                path.write_bytes(z.read(member))
        data = path.read_bytes()
        assert sha(data) == LOCK['files'][name]
        rows.append(json.loads(data))
    return rows

def enroll(cache):
    dev, predictions = load_sources(cache)
    prior = set(json.loads((HERE / 'prior600.json').read_text()))
    assert len(prior) == 600 and len(dev) == len(predictions) == 1534
    roster = []
    for i, (meta, row) in enumerate(zip(dev, predictions, strict=True)):
        assert meta['question_id'] == i
        question, evidence = meta['question'], meta['evidence']
        block = row['input_seq'].split('\nQuestion:\n')[1].split('\n\nInstructions:\n')[0]
        assert block == ((evidence + '\n') if evidence else '') + question
        schema = re.search(r'Database Schema:\n(.*?)\nThis schema',row['input_seq'],re.S).group(1).strip()
        draws = row['pred_sqls']
        assert len(draws) == 8 and all(isinstance(s,str) and s.strip() for s in draws)
        roster.append(dict(q=i,family=meta['db_id'],question_sha256=sha(question.encode()),evidence_sha256=sha(evidence.encode()),
                           schema_sha256=sha(schema.encode()),slots_sha256=[sha(s.encode()) for s in draws],prior600=i in prior))
    assert len({(r['family'],r['question_sha256']) for r in roster}) == 1533
    assert len({(r['family'],r['question_sha256'],r['evidence_sha256']) for r in roster}) == 1534
    return roster

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('cache',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    args.cache.mkdir(exist_ok=True,parents=True)
    args.output.write_text(''.join(json.dumps(r,sort_keys=True,separators=(',',':'))+'\n' for r in enroll(args.cache)))
