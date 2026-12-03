"""Worker. Validate published pools, execute candidates and enroll without verifier scores."""
import filecmp
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from execution import execute

def dump(path, obj):
    dest = Path(path)
    tmp = dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,sort_keys=True)+'\n',encoding='utf8')
    tmp.replace(dest)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def assess(q, db, slots, guarded):
    programs = list(dict.fromkeys(slots))
    conn = sqlite3.connect(Path('data',db+'.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
    conn.execute('PRAGMA query_only=ON')
    runs = []
    with TemporaryDirectory(dir='.') as d:
        base = Path(d)
        for tid,program in enumerate(programs):
            tier_digest_rows, secs = execute(conn,program,base/str(tid))
            tier, sha, n = tier_digest_rows
            res = tid
            for earlier in runs:
                if tier and sha == earlier['result_hash'] and filecmp.cmp(base/str(tid),base/str(earlier['text']),shallow=False):
                    res = earlier['result']
                    break
            rec = dict(text=tid,tier=tier,result=res,rows=n,result_hash=sha,seconds=secs,issued=True,sql_hash=digest(program.encode()))
            if guarded:
                history = []
                for reverse in (0,1):
                    conn.execute('PRAGMA reverse_unordered_selects='+str(reverse))
                    val,elapsed = execute(conn,program,base/('again'+str(reverse)))
                    history.append((val,elapsed))
                conn.execute('PRAGMA reverse_unordered_selects=OFF')
                same = tier > 0 and all(obs==tier_digest_rows for obs,_ in history) and all(filecmp.cmp(base/str(tid),base/('again'+str(i)),shallow=False) for i in (0,1))
                hazard = bool(re.search(r'\blimit\b|\b(?:current_date|current_time|current_timestamp)\b|\b(?:date|time|datetime|julianday|strftime|unixepoch|timediff|random|randomblob|last_insert_rowid|changes|total_changes|sqlite_version|sqlite_source_id)\s*\(',program,re.I))
                rec.update(stable=same,conservative=(n<=1 and same and not hazard),hazard=hazard,validation_seconds=sum(t for _,t in history))
            runs.append(rec)
    conn.close()
    ordered = [runs[programs.index(s)] for s in slots]
    top = max(e['tier'] for e in runs)
    competitive = top>0 and len({r['result'] for r in runs if r['tier']==top})>=2
    return dict(q=q,family=db,slots=[{k:e[k] for k in ('text','result','tier')} for e in ordered],executions=runs,competitive=competitive)

def main():
    with ZipFile('sources.zip') as z:
        raw = z.read('sampling.json')
        assert digest(raw)=='e810d558baaeb275d4065ef537f88eedeea50cc24ecc7ad22e7a90617f8f8c40'
        metadata=json.loads(z.read('metadata.json')); source=json.loads(raw); del raw
        assert len(metadata)==len(source)==2147
        for db in {r['db'] for r in metadata}:
            z.extract('data/'+db+'.sqlite')
    roster=json.loads(Path('roster.json').read_bytes())
    captured=[]; screen=[]; private=[]; stress=0
    for role,ids in [('natural',roster['natural']),('stress',roster['screen_order'])]:
        for q in ids:
            meta=metadata[q]; row=source[q]; txt=row['input_seq']; db=meta['db']
            assert db==roster['database_by_id'][str(q)] and txt.split('\nQuestion:\n')[1].split('\n\nInstructions:\n')[0]==meta['q']
            slots=row['pred_sqls']
            assert len(slots)==8 and all(isinstance(v,str) and v.strip() for v in slots)
            pre=assess(q,db,slots,guarded=(role=='natural'))
            if role=='stress':
                screen.append(dict(q=q,family=db,eligible=pre['competitive'],reads=len(pre['executions']),seconds=sum(e['seconds'] for e in pre['executions'])))
                if not pre['competitive']:
                    continue
                audited=assess(q,db,slots,guarded=True)
                for a,b in zip(pre['executions'],audited['executions'],strict=True):
                    # Diagnose change; original independently screened question remains enrolled.
                    b['match_screen']=(a['tier'],a['result_hash'])==(b['tier'],b['result_hash'])
                pre=audited
                stress+=1
            schema=re.search(r'Database Schema:\n(.*?)\nThis schema',txt,re.S)
            assert schema
            pre['role']=role;captured.append(pre)
            private.append(dict(q=q,question=meta['q'],schema=schema.group(1).strip(),programs=list(dict.fromkeys(slots))))
            if stress==40:break
    dump('capture.json',captured);dump('screen.json',screen);dump('private.json',private)
    print('enrolled',len(captured),'competitive supplement',stress,'screened',len(screen),'texts',sum(len(r['executions']) for r in captured),flush=True)
if __name__=='__main__':main()
