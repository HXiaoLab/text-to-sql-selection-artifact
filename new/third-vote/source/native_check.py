"""Worker-only second exhaustive acquisition and independent original-slot vote."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
from time import monotonic,perf_counter
from intake import save


def observation(db,sql,ordered):
    end=monotonic()+10;db.set_progress_handler(lambda:int(monotonic()>end),1000)
    try:
        c=db.execute(sql);width=len(c.description or ());rows=c.fetchall()
    except (ValueError,sqlite3.Error):
        return False,0,None,None
    finally:
        db.set_progress_handler(None,0)
    typed=[tuple((type(v).__name__,v) for v in row) for row in rows]
    return True,width,frozenset(rows),(width,tuple(typed) if ordered else frozenset(Counter(typed).items()))


def main():
    t=perf_counter();material=json.loads(Path('execution.json').read_bytes());raw=[json.loads(s) for s in Path('generated-private.jsonl').read_bytes().splitlines()];reports=[]
    for row,d in zip(raw,material,strict=True):
        db=sqlite3.connect(Path('db-'+str(row['cluster'])+'.sqlite').resolve().as_uri()+'?mode=ro&immutable=1',uri=True,cached_statements=0)
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        permitted=(sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE)
        db.set_authorizer(lambda action,a,b,*_:sqlite3.SQLITE_OK if action in permitted and not(action==sqlite3.SQLITE_FUNCTION and b in ('load_extension','writefile','readfile')) else sqlite3.SQLITE_DENY)
        unique=list(dict.fromkeys(row['sql']));obs=[observation(db,s,d['order_sensitive']) for s in unique];db.close()
        statuses=all(ok==(d['status'][i]=='ok') and (not ok or w==d['width'][i]) for i,(ok,w,_,_) in enumerate(obs))
        groups=all((obs[i][2]==obs[j][2])==(d['weak'][i]==d['weak'][j]) and (obs[i][3]==obs[j][3])==(d['full'][i]==d['full'][j]) for i in range(len(obs)) for j in range(i))
        winners=[]
        for mode in ('native','strict'):
            ids=[i for i in d['slots'] if obs[i][0] and (mode=='native' or obs[i][1]>0)]
            votes=Counter(obs[i][2] for i in ids)
            winners.append(max(ids,key=lambda i:votes[obs[i][2]]) if ids else -1)
        reports.append(dict(question=d['question'],status_width=statuses,pairwise_classes=groups,full_native_literal=winners[0],full_positive_width_literal=winners[1],reads=len(unique),dynamic=d['dynamic']))
    save('native-check.json',dict(rows=reports,seconds=perf_counter()-t,reads=sum(r['reads'] for r in reports)))
    print('second exhaustive question count',len(reports),'unstable class/status',sum(not(r['status_width'] and r['pairwise_classes']) for r in reports))


if __name__=='__main__':main()
