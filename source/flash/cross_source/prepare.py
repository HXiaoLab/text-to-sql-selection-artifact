"""Assemble the precommitted public projections, never emitting reference fields."""
import argparse
import csv
import hashlib
import io
import json
import sqlite3
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

HERE = RUNTIME = Path.cwd()
LUTHOR = '691ae35675eca8fc456fc0681315ba3b61b4c020'
LDB = 'IAMIbrahim/luthorsql-fresh-unseen'
FLASH = '1d4e636366ad30d0fe5bc68027ccbf6e59b51aba'


def digest(s):
    if isinstance(s, str):
        s = s.encode('utf-8')
    return hashlib.sha256(s).hexdigest()


def save(p, rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(''.join(json.dumps(r, ensure_ascii=False, separators=(',', ':'))+'\n' for r in rows))


def get(url, p):
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.is_file():
        with urllib.request.urlopen(url, timeout=180) as response:
            data = response.read()
        temp = p.with_suffix(p.suffix+'.part')
        temp.write_bytes(data)
        temp.replace(p)
    return p


def select(rows, source, keep_dbs):
    dbs = sorted(keep_dbs, key=lambda d: digest(f'fair-db-v1|{source}|{d}'))[:12]
    grouped = defaultdict(list)
    seen = set()
    for index, r in enumerate(rows):
        db, q = r['db_id'], r['question']
        if db not in dbs or (db, q) in seen:
            continue
        seen.add((db,q))
        grouped[db].append((digest(f'fair-joint-v1|{source}|{db}|{index}'), index))
    chosen = []
    for db, items in grouped.items():
        for rank, (h, i) in enumerate(sorted(items)[:4], start=1):
            chosen.append((rank, db, i, h))
    return sorted(chosen)


def connect(db):
    conn = sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1', uri=True)
    conn.text_factory = lambda b: b.decode('utf-8','replace')
    conn.execute('PRAGMA query_only=ON')
    conn.execute('PRAGMA trusted_schema=OFF')
    return conn


def schema(db, description_dir=None):
    blocks = []
    with closing(connect(db)) as con:
        tables = con.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*' ORDER BY name").fetchall()
        for table, ddl in tables:
            parts = [ddl]
            description = description_dir / (table+'.csv') if description_dir else None
            if description and description.exists():
                with description.open(encoding='utf-8-sig', newline='') as f:
                    rows = csv.DictReader(f)
                    info = [' | '.join(str(row.get(k,'') or '') for k in ['original_column_name','column_description','data_format','value_description']) for row in rows]
                parts.append('/* Column descriptions (name | description | data format | value description):\n'+'\n'.join(info)+'\n*/')
            quoted = '"'+table.replace('"','""')+'"'
            samples = con.execute('SELECT * FROM '+quoted+' LIMIT 3').fetchall()
            parts.append('/* 3 example rows:\n'+'\n'.join(map(repr,samples))+'\n*/')
            blocks.append('\n'.join(parts))
    return '\n\n'.join(blocks)


def luthor():
    root = RUNTIME/'luthor'
    base = f'https://huggingface.co/datasets/{LDB}/resolve/{LUTHOR}/'
    tree = json.loads(get(f'https://huggingface.co/api/datasets/{LDB}/tree/{LUTHOR}?recursive=true&limit=500',root/'inventory.json').read_bytes())
    paths = [e['path'] for e in tree if e['type']=='file' and (e['path'].startswith(('databases/','sources/')) or e['path'] in ('README.md','questions.jsonl'))]
    def fetch(path):
        return get(base+path, root/path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch,paths))
    for item in tree:
        path = item['path']
        if path in paths:
            data = (root/path).read_bytes()
            assert len(data) == item['size']
            if 'lfs' in item:
                assert digest(data) == item['lfs']['oid']
            else:
                assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==item['oid']
    # Only project fields allowed in the protocol; no reference-derived task selection.
    rows = [{k: rec[k] for k in ('id','db_id','question','evidence')} for rec in map(json.loads,(root/'questions.jsonl').read_text().splitlines())]
    dbs = {p.stem:p for p in (root/'databases').glob('*/*.sqlite')}
    card = get('https://huggingface.co/AlioLeuchtmann/flash-sqlite/raw/'+FLASH+'/README.md',root/'flash-card.md').read_text()
    template = card.split('### Prompt format\n\n```text\n',1)[1].split('```\n\n`{db_details}`',1)[0].rstrip('\n')
    details = {db:schema(p,p.parent/'database_description') for db,p in dbs.items()}
    for db, s in details.items():
        (dbs[db].parent/'db_details.txt').write_text(s)
    selected, manifest = [], []
    for rank, db, i, key in select(rows, 'luthor', dbs):
        row = rows[i]
        dbfile = dbs[db]
        prompt = template.format(db_details=details[db],question=row['question'],evidence=row['evidence'])
        qid = 'luthor:'+row['id']
        selected.append(dict(source='luthor',qid=qid,native_id=row['id'],db=db,rank=rank,index=i,db_path=str(dbfile),description_dir=str(dbfile.parent/'database_description'),schema_path=str(dbfile.parent/'db_details.txt'),question=row['question'],evidence=row['evidence'],prompt=prompt))
        manifest.append(dict(source='luthor',qid=qid,db=db,index=i,rank=rank,frame_key=key,question_sha=digest(row['question']),evidence_sha=digest(row['evidence']),schema_sha=digest(details[db]),prompt_sha=digest(prompt)))
    assert len(selected) == 32 and len(rows) == 227
    save(root/'inputs.jsonl',selected)
    save(HERE/'luthor-manifest.jsonl',manifest)
    summary = {'revision':LUTHOR,'frame_rows':len(rows),'frame_sha':digest((root/'questions.jsonl').read_bytes()),'files':{p:digest((root/p).read_bytes()) for p in sorted(paths)},'counts':dict(sorted(Counter(r['db_id'] for r in rows).items())),'unique_questions':len({(r['db_id'],r['question']) for r in rows}),'n_selected':len(selected)}
    (HERE/'luthor-frame.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
    print('wrote',root/'inputs.jsonl',len(selected))


if __name__ == '__main__':
    luthor()
