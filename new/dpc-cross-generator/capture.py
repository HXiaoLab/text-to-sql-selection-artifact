"""Capture the common selector and an independent exhaustive oracle from publisher SQL."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'source' / 'omni'))
import observe

DIGEST = {
    'omni7.jsonl': 'a54cff6de47eda7601575194a22a40b20898c2b89d2f6ee6b606a6ebfa8f14ef',
    'dpc.json': 'd03e3cbf06a8b1a8d972b745cdb562853d463e54d3d21dfd0e3007eba5e2873d',
}

def render(sql):
    # Repeat the upstream renderer independently of the capture library.
    stripped = re.sub(r'/\*.*?\*/', '', sql.strip(), flags=re.S)
    stripped = re.sub(r'--.*$', '', stripped, flags=re.M)
    return stripped.translate({10: ' ', 9: ' '}).strip() or 'Error SQL'

def physical(db, sql):
    filename = Path('db', db + '.sqlite').resolve()
    with closing(sqlite3.connect(filename.as_uri() + '?mode=ro&immutable=1', uri=True)) as conn:
        conn.execute('PRAGMA query_only=ON')
        started = time.monotonic()
        count = 0
        def cancel():
            nonlocal count
            count += 1
            return count >= 20_000 or time.monotonic() - started > 10
        conn.set_progress_handler(cancel, 1000)
        try:
            cursor = conn.execute(sql)
            rows = cursor.fetchmany(100_001)
            if len(rows) > 100_000:
                return ('cap', 0, [])
            return ('ok', len(cursor.description or ()), rows)
        except (sqlite3.Error, ValueError) as exc:
            return ('limit' if 'interrupt' in str(exc) else 'error', 0, [])

def key(result, ordered):
    status,width,rows = result
    if status != 'ok':
        return None
    return (width, tuple(rows) if ordered else frozenset(Counter(rows).items()))

def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()

def audit(db, options, obs, gold, gold_ordered):
    raw = {}
    for sql in options:
        if sql not in raw:
            raw[sql] = physical(db, sql)
    success = [frozenset(raw[s][2]) if raw[s][0]=='ok' else None for s in options]
    valid = [i for i in range(len(options)) if success[i] is not None]
    slot = max(valid, key=lambda i: success.count(success[i])) if valid else -1
    rendered = render(options[slot]) if valid else 'Error SQL'
    assert fingerprint(rendered) == obs['delivery_hash']
    assert obs['native_rep'] == (obs['slots'][slot] if valid else -1)
    gold_key = key(gold, gold_ordered)
    outputs = {}
    for sql in raw:
        out = render(sql)
        if out not in outputs:
            outputs[out] = raw[out] if out in raw else physical(db, out)
    unique = list(raw)
    forms = [render(s) for s in unique]
    full = [key(outputs[f],obs['ordered']) for f in forms]
    native = [frozenset(raw[s][2]) if raw[s][0]=='ok' else None for s in unique]
    for i,u in enumerate(obs['u']):
        r=raw[unique[i]]
        assert (u['status'],u['width'],u['rows'],u['native_rows']) == (r[0],r[1],len(r[2]),len(set(r[2])))
        assert u['fstatus']==outputs[forms[i]][0]
        assert (u['native']<0) == (native[i] is None) and (u['full']<0)==(full[i] is None)
        for j,v in enumerate(obs['u']):
            assert (u['native']==v['native']) == (native[i]==native[j])
            assert (u['full']==v['full']) == (full[i]==full[j])
            assert (u['form']==v['form']) == (forms[i]==forms[j])
        u['gold'] = None if gold_key is None else key(outputs[forms[i]], gold_ordered) == gold_key
    obs['audit'] = dict(slot=slot, formatted_sha256=fingerprint(rendered), gold_status=gold[0],
                        gold_ordered=gold_ordered)
    return obs

def one(task):
    i,db,question,ref,dpc,omni = task
    gold=physical(db,ref)
    ordered=bool(re.search(r'\border\s+by\b',ref,re.I))
    result=[]
    for name,options in [('dpc',dpc),('omni',omni)]:
        row={'id':i,'db':db,'samples':options}
        obs=observe.observe(7,row,'')
        del obs['author_match'],obs['author_hash'],obs['size']
        obs['generator']=name
        obs['question_sha256']=fingerprint(question)
        result.append(audit(db,options,obs,gold,ordered))
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    for name,want in DIGEST.items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==want
    dpc=json.loads(Path('dpc.json').read_bytes())
    omni=[json.loads(line) for line in Path('omni7.jsonl').read_bytes().splitlines()]
    yale=json.loads(Path('test.json').read_bytes())
    assert len(omni)==len(yale)==2147 and set(dpc)==set(map(str,range(len(yale))))
    assert len({r['db_id'] for r in yale})==40
    tasks=[]
    for i,(y,o) in enumerate(zip(yale,omni)):
        assert (i,y['db_id'],y['question'])==(o['id'],o['db'],o['q'])
        cand=dpc[str(i)]
        assert len(cand)==5 and len(o['samples'])==8
        assert all(isinstance(s,str) for s in cand+o['samples'])
        tasks.append((i,o['db'],o['q'],y['query'],cand,o['samples'][:5]))
    rec=Path('observations')
    rec.mkdir(exist_ok=True)
    # Preserve successful work across a failed job. Only complete two-panel rows are reused.
    todo=[t for t in tasks if not (rec/f'{t[0]:04}.json').exists()]
    with ProcessPoolExecutor(args.workers) as pool:
        for pair in pool.map(one,todo,chunksize=3):
            i=pair[0]['id']
            path=rec/f'{i:04}.json'
            tmp=path.with_suffix('.tmp')
            tmp.write_text(json.dumps(pair),encoding='utf8')
            tmp.replace(path)
            if i%100==0:
                print(i,flush=True)
    def rows():
        for i in range(len(tasks)):
            yield from json.loads((rec/f'{i:04}.json').read_bytes())
    observe.writegz(Path('observations.jsonl.gz'),rows())
    print('DONE',sqlite3.sqlite_version,flush=True)

if __name__=='__main__':
    main()
