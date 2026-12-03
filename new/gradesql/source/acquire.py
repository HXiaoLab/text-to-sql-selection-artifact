"""SSH worker only. Acquire and verify published source bytes in the job's working directory."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
SPLIT = json.loads((HERE / 'split.json').read_text(encoding='utf8'))
DATA_ROOT = 'https://huggingface.co/datasets/Akanezora/TACO-Benchmark/resolve/' + SPLIT['revision'] + '/'
MODELS = {
    'generator': ('Qwen/Qwen2.5-Coder-1.5B-Instruct', '2e1fd397ee46e1388853d2af2c993145b0f1098a'),
    'base': ('seeklhy/OmniSQL-7B', 'af4eed67f561bbeea555c017dae4b38b93bac2eb'),
    'adapter': ('sisinflab-ai/GradeSQL-7B-ORM-Bird', 'd06ec4f838f86809a147339bebeb040b1e77056e'),
}


def write(path, obj):
    Path(path).write_text(json.dumps(obj, sort_keys=True, ensure_ascii=True) + '\n', encoding='utf8')


def get(url, dest, sha=None):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        tmp = dest.with_name(dest.name + '.tmp')
        for attempt in range(5):
            try:
                # Force a fresh redirect for signed large-file URLs on retries.
                req = Request(url + ('&' if '?' in url else '?') + f'download=true&attempt={int(time.time())}', headers={'User-Agent':'review-artifact/1'})
                with urlopen(req, timeout=90) as resp, tmp.open('wb') as out:
                    while chunk := resp.read(4 << 20):
                        out.write(chunk)
                tmp.replace(dest)
                break
            except (OSError, TimeoutError) as error:
                if attempt == 4:
                    raise
                print('transfer retry', dest.name, type(error).__name__, flush=True)
                time.sleep(2 ** attempt)
    if sha:
        with dest.open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != sha:
                raise ValueError('source hash mismatch ' + dest.name)
    return dest


def weights(which):
    repo, rev = MODELS[which]
    api = f'https://huggingface.co/api/models/{repo}/tree/{rev}?limit=1000'
    files = json.load(urlopen(api, timeout=60))
    for f in files:
        name = f['path']
        if not name.endswith(('.safetensors','.json','.txt','.jinja')) or '/' in name:
            continue
        src = f'https://huggingface.co/{repo}/resolve/{rev}/{quote(name)}'
        dest = get(src, Path('weights') / which / name, f.get('lfs', {}).get('oid'))
        assert dest.stat().st_size == f['size']
    print('weights verified', which, flush=True)


def ident(s):
    return '"' + s.replace('"', '""') + '"'


def words(s):
    return set(re.findall(r'[a-z0-9]+', s.lower()))


def family(pair):
    i, item = pair
    db = get(DATA_ROOT + quote(item['db']), f'data/{i}.db', item['sha256'])
    assert db.stat().st_size == item['bytes']
    conn = sqlite3.connect(db.resolve().as_uri()+'?mode=ro', uri=True)
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    lookup = {t.lower():t for t in tables}
    schema = {t:{r[1].lower():(r[1],r[2]) for r in conn.execute('PRAGMA table_info('+ident(t)+')')} for t in tables}
    rows = sum(conn.execute('SELECT COUNT(*) FROM ' + ident(t)).fetchone()[0] for t in tables)
    inputs = []
    for n, source in enumerate(item['selected']):
        ingest = get(DATA_ROOT + quote(source), f'data/{i}-{n}.json')
        record = json.loads(ingest.read_bytes())
        question = record.get('natural_language_query')
        if not isinstance(question,str) or not question.strip():
            inputs.append(dict(q=8*i+n,family=i,available=False));continue
        shortlist = record['tables']
        selected = sorted(shortlist, key=lambda k:(-len(words(k)&words(question)), k))[:6]
        ddl = []
        for k in selected:
            t=lookup.get(k.lower(), k)
            columns = [schema.get(t,{}).get(col.lower(),(col,'')) for col in shortlist[k][:20]]
            ddl.append('CREATE TABLE '+ident(t)+' ('+', '.join(ident(col)+' '+typ for col,typ in columns)+');')
        inputs.append(dict(q=8*i+n, family=i, available=True, question=question, ddl='\n'.join(ddl)))
    conn.close()
    print('verified DB and arrivals', i, len(tables), rows, len(inputs), flush=True)
    return dict(family=i, sha256=item['sha256'], tables=len(tables), rows=rows, bytes=item['bytes']), inputs


def data():
    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(family, enumerate(SPLIT['families'])))
    write('source.json', [meta for meta,_ in out]);write('private-input.json', [r for _,rs in out for r in rs])


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['data',*MODELS]);s=p.parse_args().stage
    st=time.monotonic()
    if s=='data': data()
    else: weights(s)
    write('setup-'+s+'.json', {'seconds':time.monotonic()-st})
