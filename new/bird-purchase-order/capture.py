"""Collect full typed outputs and guard evidence, then seal the score-blind trigger union."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
import filecmp
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import struct
from tempfile import TemporaryDirectory
import time
from zipfile import ZipFile

from execution import typed
from analyze import representatives, output_labels, purchase_order, ENDPOINTS

HAZARD = re.compile(r'\blimit\b|\b(?:current_date|current_time|current_timestamp)\b|\b(?:date|time|datetime|julianday|strftime|unixepoch|timediff|random|randomblob|last_insert_rowid|changes|total_changes|sqlite_version|sqlite_source_id)\s*\(',re.I)

def dump(path, obj):
    path=Path(path)
    tmp=path.with_name(path.name+'.tmp')
    with tmp.open('w',encoding='utf8') as out:
        json.dump(obj,out,sort_keys=True,ensure_ascii=True,separators=(',',':'))
        out.write('\n')
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def filehash(path):
    with Path(path).open('rb') as file:
        return hashlib.file_digest(file,'sha256').hexdigest()

def execute(conn,sql,path,intents):
    if time.time()+30 >= float(os.environ['CAPTURE_DEADLINE']): raise RuntimeError('capture time cap')
    with intents.open('a',encoding='ascii') as record:
        record.write('1\n');record.flush();os.fsync(record.fileno())
    start=time.monotonic()
    deadline=start+30
    conn.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
    try:
        cur=conn.execute(sql)
        if cur.description is None: raise ValueError('no result')
        h=hashlib.sha256()
        rows=0
        with path.open('wb') as f:
            def write(v):
                data=(json.dumps(v,ensure_ascii=True,separators=(',',':'))+'\n').encode()
                h.update(data);f.write(data)
            write(len(cur.description))
            for row in cur:
                if time.monotonic()>deadline: raise TimeoutError()
                write([typed(v) for v in row]);rows+=1
        obs=(2 if rows else 1,h.hexdigest(),rows)
        error=None
    except (sqlite3.Error,TimeoutError,ValueError) as e:
        obs=(0,None,0)
        error='timeout' if isinstance(e,TimeoutError) or getattr(e,'sqlite_errorname','')=='SQLITE_INTERRUPT' else getattr(e,'sqlite_errorname',type(e).__name__)
    finally:
        conn.set_progress_handler(None,0)
    return obs,time.monotonic()-start,error

def assess(args):
    q,family,draws=args
    dest=Path('capture-rows',f'{q}.json')
    if dest.exists():
        rec=json.loads(dest.read_bytes())
        assert [rec['executions'][s['text']]['sql_hash'] for s in rec['slots']]==[sha(v.encode()) for v in draws]
        return q
    attempts=Path('sql-intents',f'{q}.log')
    programs=list(dict.fromkeys(draws));runs=[]
    with closing(sqlite3.connect(Path('data',family+'.sqlite').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as conn, TemporaryDirectory(dir='scratch') as work:
        base=Path(work);conn.execute('PRAGMA query_only=ON')
        for tid,sql in enumerate(programs):
            orig=base/str(tid)
            obs,elapsed,error=execute(conn,sql,orig,attempts)
            tier,digest,rows=obs; group=tid
            if tier:
                for earlier in runs:
                    if digest==earlier['result_hash'] and filecmp.cmp(orig,base/str(earlier['text']),shallow=False):
                        group=earlier['result'];break
            hazard=bool(HAZARD.search(sql));eligible=tier>0 and rows<=1 and not hazard
            repeat=[];stable=None
            if eligible:
                stable=True
                for rev in (0,1):
                    conn.execute('PRAGMA reverse_unordered_selects='+str(rev))
                    again=base/('again'+str(rev))
                    outcome,sec,err=execute(conn,sql,again,attempts)
                    match=outcome==obs and filecmp.cmp(orig,again,shallow=False)
                    stable = stable and match
                    repeat.append(dict(reverse=rev,seconds=sec,error=err,matches=match,tier=outcome[0],result_hash=outcome[1],rows=outcome[2]))
                conn.execute('PRAGMA reverse_unordered_selects=OFF')
            runs.append(dict(text=tid,result=group,tier=tier,rows=rows,result_hash=digest,sql_hash=sha(sql.encode()),
                             seconds=elapsed,error=error,hazard=hazard,stable=stable,conservative=bool(eligible and stable),validation=repeat))
    indexed={v:i for i,v in enumerate(programs)}
    slots=[{k:runs[indexed[s]][k] for k in ('text','tier','result')} for s in draws]
    dump(dest,dict(q=q,role='external',family=family,slots=slots,executions=runs))
    return q

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=2)
    args=parser.parse_args()
    start=time.monotonic()
    for name in ('capture-rows','sql-intents','scratch'):
        Path(name).mkdir(exist_ok=True)
    active=Path('capture-session.json')
    prev=json.loads(active.read_bytes()) if active.exists() else {}
    elapsed=prev.get('active_seconds',0)
    # Until a final end is marked, conservatively include the elapsed interval from
    # the recorded previous start so an interrupted stage cannot silently reset the cap.
    if prev.get('active_start_utc'):
        elapsed+=max(0,time.time()-prev['active_start_utc'])
    dump(active,dict(active_seconds=elapsed,active_start_utc=time.time()))
    os.environ['CAPTURE_DEADLINE']=str(time.time()+36*3600-elapsed)
    with ZipFile('dbs.zip') as z:
        for info in z.infolist():
            if not Path(info.filename).exists(): z.extract(info)
    lock=json.loads(Path('sources.json').read_bytes())
    assert filehash('dev.json')==lock['files']['dev.json'] and filehash('preds.json')==lock['files']['preds.json']
    for family,meta in lock['images'].items(): assert filehash(Path('data',family+'.sqlite'))==meta['sha256']
    assert filehash('roster.jsonl')=='02b42c925f8e907e136e5bb3e116b893e5a817e7ed2d2f4f70c39f954bfbdf98'
    roster=[json.loads(l) for l in Path('roster.jsonl').read_text().splitlines()]
    source=json.loads(Path('preds.json').read_bytes());meta=json.loads(Path('dev.json').read_bytes())
    assert len(roster)==len(source)==len(meta)==1534
    # All worker inputs are verified and omit the annotated target.
    jobs=[]
    for row,p,m in zip(roster,source,meta,strict=True):
        assert row['q']==m['question_id'] and row['family']==m['db_id']
        assert row['slots_sha256']==[sha(sql.encode()) for sql in p['pred_sqls']]
        jobs.append((row['q'],row['family'],p['pred_sqls']))
    intent_count=sum(len(p.read_bytes().splitlines()) for p in Path('sql-intents').glob('*.log'))
    completed_reads=0
    for p in Path('capture-rows').glob('*.json'):
        completed_reads+=sum(1+len(r['validation']) for r in json.loads(p.read_bytes())['executions'])
    assert 0<=intent_count-completed_reads<=32, 'interrupted read retry cap'
    print('source verification done; running SQL capture',flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for n,q in enumerate(pool.map(assess,jobs),1):
            if n%50==0:print('captured',n,flush=True)
            if elapsed+time.monotonic()-start>=36*3600: raise RuntimeError('capture time cap')
    from transformers import AutoTokenizer
    tok=AutoTokenizer.from_pretrained(os.environ['GRADE_BASE'],local_files_only=True)
    assert filehash(Path(os.environ['GRADE_BASE'],'tokenizer.json'))=='9c5ae00e602b8860cbd784ba82a8aa14e8feecec692e7076590d014d7b7fdafa'
    capture=[];purchases=[];catalog=[]
    for r,p,m in zip(roster,source,meta,strict=True):
        q=r['q']; rec=json.loads(Path('capture-rows',f'{q}.json').read_bytes())
        schema=re.search(r'Database Schema:\n(.*?)\nThis schema',p['input_seq'],re.S).group(1).strip()
        assert sha(schema.encode())==r['schema_sha256']
        question,evidence=m['question'],m['evidence'];problem=question+evidence
        assert sha(question.encode())==r['question_sha256'] and sha(evidence.encode())==r['evidence_sha256']
        by_ids={};text_keys={};details={}
        for ti,sql in enumerate(dict.fromkeys(p['pred_sqls'])):
            prompt='Question: '+problem+'\n'+schema+'\n'+problem+'\nSQL: '+sql+'\nIs the SQL correct?'
            ids=tuple(tok(prompt).input_ids);key=by_ids.setdefault(ids,len(by_ids));text_keys[ti]=key
            if key not in details:
                dig=sha(struct.pack('<'+'I'*len(ids),*ids))
                details[key]=dict(key=key,hash=dig,tokens=len(ids),sql=sql)
        for s in rec['slots']: s['key']=text_keys[s['text']]
        rec['inputs']=[{k:v[k] for k in ('key','hash','tokens')} for v in details.values()]
        rec['prior600']=r['prior600']
        _,keys=representatives(rec)
        conditions={ep:purchase_order(output_labels(rec,keys,ep)) for ep in ENDPOINTS}
        catalog.append(dict(q=q,family=r['family'],source=list(keys),endpoints={ep:dict(singleton=one,order=order) for ep,(one,order) in conditions.items()}))
        if any(one is not None for one,_ in conditions.values()):
            purchases.append(dict(q=q,problem=problem,schema=schema,keys=[details[k] for k in keys]))
        capture.append(rec)
    dump('capture.json',capture);dump('purchases.json',purchases);dump('catalog.json',catalog)
    stats=dict(arrivals=len(capture),union_arrivals=len(purchases),eligible_purchases=sum(len(r['keys']) for r in purchases),
               sql_reads=sum(len(r['executions']) for r in capture),guard_reads=sum(len(v['validation']) for r in capture for v in r['executions']),
               physical_reads=sum(len(p.read_bytes().splitlines()) for p in Path('sql-intents').glob('*.log')),
               sqlite=sqlite3.sqlite_version,workers=args.workers,active_seconds=elapsed+time.monotonic()-start,
               capture_sha256=filehash('capture.json'),catalog_sha256=filehash('catalog.json'),purchases_sha256=filehash('purchases.json'),
               triggers={ep:sum(r['endpoints'][ep]['singleton'] is not None for r in catalog) for ep in ENDPOINTS})
    assert stats['physical_reads']-(stats['sql_reads']+stats['guard_reads'])<=32
    dump('capture-stage.json',stats)
    dump(active,dict(active_seconds=stats['active_seconds'],active_start_utc=None))
    print('blind census sealed',stats,flush=True)

if __name__=='__main__':main()
