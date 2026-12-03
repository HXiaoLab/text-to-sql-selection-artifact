"""Prospective real SQLite service and exact resource receipts. No source answers as inputs."""
import argparse
from collections import Counter
from contextlib import closing
import functools
import gzip
import json
from pathlib import Path
import sqlite3
from time import monotonic,perf_counter_ns
from bounds import CLOCK,ORDER,risky_limit,static,certificates
from frame import HERE,RT,dumps,sha,lines,MODEL,archive,save

FAIL_MARK='Error SQL qeury'

def inputs():
    base=lines(RT/'requests.jsonl')
    prompts={(r['db'],r['id']):r for r in base if r['panel']=='TableQA'}
    fresh=[]
    for r in (lines(RT/'generated.jsonl') if (RT/'generated.jsonl').exists() else []):
        prior=prompts[r['db'],r['id']]
        fresh.append(prior|dict(panel='TableQA-8',sql=r['sql']))
    alias=json.loads((HERE/'clusters.json').read_text())
    for r in base+fresh:
        if r['panel'].startswith('TableQA'):r['family']=alias[r['db']]
    return sorted(base+fresh,key=lambda r:sha('identity-cost-v1|clock|'+r['panel']+'|'+r['id']))

def write_gz(file,items):
    with file.open('wb') as out,gzip.GzipFile(filename='',fileobj=out,mode='wb',mtime=0) as z:
        for r in items:z.write((dumps(r)+'\n').encode())

def live_read(db,sql):
    deadline=monotonic()+10
    db.set_progress_handler(lambda:monotonic()>deadline,1000)
    try:
        c=db.execute(sql);rows=tuple(c.fetchall())
        return ('ok',len(c.description or ()),rows)
    except (ValueError,sqlite3.Error) as exc:
        message=str(exc)
        return ('timeout' if 'interrupt' in message else 'error',0,())
    finally:db.set_progress_handler(None,0)

def connect(path):
    con=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True,cached_statements=0)
    con.execute('PRAGMA query_only=ON');con.execute('PRAGMA trusted_schema=OFF')
    allow={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE}
    def authorize(action,a,b,db,src):
        if action not in allow or action==sqlite3.SQLITE_FUNCTION and b in ('load_extension','writefile','readfile'):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    con.set_authorizer(authorize);return con

def plan(sqls,panel):
    uniq=list(dict.fromkeys(sqls)); index={s:i for i,s in enumerate(uniq)}
    slots=[index[s] for s in sqls];w=[slots.count(i) for i in range(len(uniq))]
    # The TableQA publisher's grammar has no LIMIT, ORDER BY or clock functions.
    # A two-slot panel always follows its first slot. Neither stronger bounds nor
    # cross-text equivalence can improve its common earliest guaranteed stop.
    if panel=='TableQA':
        shapes=[(0,False,False)]*len(uniq);dynamic=False;ordered=False
    else:
        shapes=list(map(static,uniq));ordered=any(ORDER.search(s) for s in uniq)
        dynamic=any(CLOCK.search(s) or risky_limit(s) for s in uniq)
    u=[dict(form=i,lexical=i,shape=sh,safe=True,ordered=ordered) for i,sh in enumerate(shapes)]
    return uniq,w,slots,u,dynamic,ordered

def acquire(u,ix,obs,groups):
    st,width,rows=obs
    if st=='ok':
        weak=frozenset(rows);assert not u[ix]['shape'][0] or u[ix]['shape'][0]==width
        assert not u[ix]['shape'][1] or len(rows)<=1
        assert not u[ix]['shape'][2] or len(rows)==len(weak)
        native=groups.setdefault(weak,len(groups))
        full=(width,rows if u[ix]['ordered'] else frozenset(Counter(rows).items()))
    else:
        native=-1;full=None;weak=()
    u[ix].update(native=native,native_rows=len(weak),width=width,rows=len(rows),full=full)

def serve(sqls,panel,method,target,prepaid,reader,trail=False):
    # Called with raw candidate strings and the externally supplied application cache.
    uniq,w,slots,u,dynamic,ordered=plan(sqls,panel)
    priority=list(range(len(uniq)))
    freq=sorted(priority,key=lambda i:(-w[i],i))
    mask=0;groups={};reads=[];weak=None
    for i,s in enumerate(uniq):
        if s in prepaid:
            acquire(u,i,prepaid[s],groups);mask|=1<<i
    def ret(rep):
        text=FAIL_MARK if rep<0 else uniq[rep]
        return text,(rep,tuple(reads),mask)
    # If cached or freshly successful first of two equally weighted slots,
    # it wins all completions. A later unseen has insufficient votes to defeat it.
    if panel=='TableQA' and method!='full':
        for i,s in enumerate(uniq):
            if not mask&(1<<i):
                acquire(u,i,reader(s),groups);reads.append(i);mask|=1<<i
            if u[i]['native']>=0:return ret(i)
        return ret(-1)
    while True:
        if method=='full' and mask!=(1<<len(uniq))-1:
            rep=None
        else:
            weak,g,r=certificates(u,w,mask,dynamic)
            rep=g if target=='G' else r
        if rep is not None:return ret(rep)
        visits=priority if method in ('source','full') or method=='interleave' and weak is not None else freq
        i=next(i for i in visits if not mask&(1<<i))
        acquire(u,i,reader(uniq[i]),groups);reads.append(i);mask|=1<<i

def usd(start):
    return (perf_counter_ns()-start)/1e6

def sign(obs,ordered):
    s,w,rows=obs
    if s!='ok':return s,w,None
    return s,w,rows if ordered else frozenset(Counter(rows).items())

def measure(row,con,published,timed=True):
    sqls=row['sql'];panel=row['panel'];uniq,w,slots,u,dynamic,ordered=plan(sqls,panel)
    cache={};build=[]
    for s in uniq:
        start=perf_counter_ns();cache[s]=live_read(con,s);build.append(usd(start))
    groups={};counts=Counter()
    for i,s in enumerate(uniq):acquire(u,i,cache[s],groups)
    for i in slots:
        n=u[i]['native']
        if n>=0:counts[n]+=1
    winner=max(counts,key=counts.get) if counts else -1
    rep=next((i for i,obs in enumerate(u) if obs['native']==winner),-1) if winner>=0 else -1
    original=FAIL_MARK if rep<0 else uniq[rep]
    dense={}
    for i in range(len(uniq)):
        dense.setdefault(u[i]['full'],len(dense))
    out=dict(panel=panel,id=row['id'],db=row['db'],family=row['family'],slots=slots,weights=w,
      form=list(map(sha,uniq)),shape=[e['shape'] for e in u],weak=[e['native'] for e in u],
      full=[dense[e['full']] if e['native']>=0 else -1 for e in u],width=[e['width'] for e in u],
      nrows=[e['rows'] for e in u],nweak=[e['native_rows'] for e in u],status=[cache[s][0] for s in uniq],
      full_sha=[sha(repr((cache[s][1],cache[s][2] if ordered else sorted(Counter(cache[s][2]).items(),key=repr)))) if cache[s][0]=='ok' else None for s in uniq],
      order_sensitive=ordered,dynamic=bool(dynamic),representative=rep,published_match=published==original if published is not None else None,
      first_vs_frequency=sorted(range(len(w)),key=lambda i:(-w[i],i))!=list(range(len(w))),
      build_ms=build,checks=0,V=0,forward_batches=0,counts={},clock={},oracle={})
    for cname,initial in [('cold',{}),('first',{uniq[0]:cache[uniq[0]]}),('all',cache)]:
        initial_mask=sum(1<<i for i,s in enumerate(uniq) if s in initial)
        minima=[len(uniq)]*2
        for mask in range(1<<len(uniq)):
            if initial_mask&mask!=initial_mask:continue
            _,g,r=certificates(u,w,mask,dynamic)
            for j,v in enumerate([g,r]):
                if v is not None:minima[j]=min(minima[j],(mask^initial_mask).bit_count())
        out['oracle'][cname]=minima
        for target in ('G','R'):
            suffix=cname+'-'+target
            for method in ('source','freq','interleave','full'):
                text,(i,reads,mask)=serve(sqls,panel,method,target,initial,cache.__getitem__)
                full_ok=(i==rep or (i>=0 and rep>=0 and u[i]['full']==u[rep]['full'] and not dynamic))
                assert (i==rep if target=='R' else full_ok),(row['id'],cname,method,target,rep,i)
                earlier=0 if i<0 else sum(not mask&(1<<j) for j in range(i))
                out['counts'][suffix+'-'+method]=[i,list(reads),earlier,full_ok]
            if not timed:continue
            # Balanced paired order, mirrored second block. Source repeats at the
            # two noise positions after the main blocks use exactly the same code.
            first_order='sffs' if int(sha(row['panel']+row['id']+suffix),16)%2 else 'fssf'
            second=first_order.translate(str.maketrans('sf','fs'))
            timing=[];order=first_order+second+'ss'
            for c in order:
                method='source' if c=='s' else 'freq'
                start=perf_counter_ns()
                text,actual=serve(sqls,panel,method,target,initial,lambda sql:live_read(con,sql))
                elapsed=usd(start)
                expected=out['counts'][suffix+'-'+method]
                # Retain all unstable/time-limited traces rather than silently dropping them.
                timing.append([round(elapsed,6),actual[0],len(actual[1])])
                if actual[0]!=expected[0] or list(actual[1])!=expected[1]:
                    out.setdefault('unstable_runs',[]).append([suffix,len(timing)-1,actual[0],list(actual[1])])
                out['checks']+=1
            out['clock'][suffix]=[order,timing]
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--clock',action='store_true',help='also buy and time every live service')
    timed=parser.parse_args().clock
    data=inputs()
    with archive('pred',RT) as z:
        votes=json.loads(z.read(MODEL+'sampling_-pred-major-voting-sqls.json'))
    with archive('data',RT) as z:
        official=json.loads(z.read('data/spider2_sqlite/test.json'))
    native=dict(zip((q['instance_id'] for q in official),votes,strict=True))
    ledger=RT/'measurements.jsonl'
    done={(r['panel'],r['id']) for r in lines(ledger)} if ledger.exists() else set()
    cons={}
    try:
        for j,row in enumerate(data):
            if (row['panel'],row['id']) in done:continue
            f=row['image']
            if f not in cons:cons[f]=connect(RT/f)
            out=measure(row,cons[f],native.get(row['id']) if row['panel']=='Spider2' else None, timed=timed)
            with ledger.open('a') as h:h.write(dumps(out)+'\n')
            if j%150==0:print(j+1,'/',len(data),flush=True)
    finally:
        for c in cons.values():c.close()
    write_gz(HERE/'measurements.jsonl.gz',lines(ledger))

if __name__=='__main__':main()
