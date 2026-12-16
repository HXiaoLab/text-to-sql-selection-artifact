"""Paid GradeSQL invocations on the native decoder, one request at a time."""
import sys,random,time,math,tempfile,statistics,collections,itertools
from pathlib import Path
from common import HOME,put,get,read,check,writecsv,progress,job_id,bind
sys.path.insert(0,str(HOME/'grade'))
import grade
from server import outfile

ARMS=('Full','R','Entry','G')
def schedule(smoke):
    order=list(ARMS)
    rng=random.Random(20261212)
    rng.shuffle(order)
    # Williams design, balanced positions and immediate predecessors.
    for r in range(1 if smoke else 4):
        for pos,i in enumerate((0,1,3,2)):
            yield (r+1,pos+1,order[(i+r)%4])

def dataset(smoke):
    from expanded import iter_panel
    qs,_=grade.check_pack()
    db={}
    for p in iter_panel('ops'):
        q=qs[p.qid]
        assert [grade.digest(t.encode()) for t in p.texts]==[v[1] for v in q['items']]
        db[p.qid]=p.db
    if smoke:qs=[qs[i] for i in grade.SMOKE]
    return qs,db

def group(q,first,tier,k):
    return q['slots'][first[k]][2] if tier else k

def decide(q,arm,forward):
    tier,first=grade.leading(q)
    keys=list(first)
    known={}
    while True:
        if len(known)==len(keys):
            return max(keys,key=known.__getitem__)
        if arm!='Full':
            # Highest revealed score, then any not-yet-seen score could reach 1.
            # When no score has been read, every candidate can win.
            if not known:live=keys
            else:
                best=max(known,key=known.__getitem__)
                live=[best] if known[best]==1 else [best]+keys[len(known):]
            if len(live)==1:return live[0]
            if arm=='G' or (arm=='Entry' and not known):
                if len({group(q,first,tier,k) for k in live})==1:return live[0]
        k=keys[len(known)]
        known[k]=forward(k)

def validate(q,arm,row):
    tier,first=grade.leading(q)
    keys=list(first)
    seen={}
    for item in row['scores']:
        k=item['k']
        check(k==keys[len(seen)] and math.isfinite(item['v']) and 0<=item['v']<=1 and
              1<=item['length']<=10 and 0<=item['at']<=item['length'] and (item['at'] or item['v']==0.5) and
              0<=item['ns']<=row['elapsed_ns'] and item['hash']==q['items'][k][0], 'verifier receipt')
        seen[k]=item['v']
    check(row['q']==q['q'] and row['elapsed_ns']>0,'question or timing mismatch')
    def options(n):
        paid=dict(itertools.islice(seen.items(),n))
        return [k for k in keys if max(keys,key=lambda j:paid.get(j,float(j==k)))==k]
    def stop(n):
        if arm=='Full':return n==len(keys)
        opt=options(n)
        if arm=='R' or (arm=='Entry' and n):return len(opt)==1
        return len({group(q,first,tier,k) for k in opt})==1
    n=len(seen)
    check(stop(n) and (n==0 or not stop(n-1)) and row['pick']==options(n)[0],'unsafe or late stop')

def timed(q,arm,forward):
    obs=[]
    def ask(k):
        h=q['items'][k][0]
        v,at,length,sec=forward(grade.token_ids(q,k),h)
        obs.append(dict(k=k,v=v,at=at,length=length,ns=round(1e9*sec),hash=h))
        return v
    t=time.perf_counter_ns()
    pick=decide(q,arm,ask)
    elapsed=time.perf_counter_ns()-t
    row=dict(q=q['q'],scores=obs,pick=pick,elapsed_ns=elapsed)
    validate(q,arm,row)
    return row

def shuffled(qs,r):
    result=qs.copy()
    random.Random(20261212+r).shuffle(result)
    return result

def drive(out,qs,forward,session,smoke):
    for r,pos,arm in schedule(smoke):
        task=f'{r}-{pos}-{arm}'
        dst=out/'blocks'/(task+'.json')
        if dst.exists():
            checked(dst,qs,r,pos,arm)
            continue
        attempt=out/'attempts'/(task+'-'+job_id()+'.json')
        info=dict(session=session,task=task,start_ns=time.time_ns())
        outfile(attempt,dict(info,status='started'))
        start=time.monotonic()
        rows=[]
        for i,q in enumerate(shuffled(qs,r),1):
            rows.append(timed(q,arm,forward))
            if i%100==0 or i==len(qs):
                progress('GradeSQL '+task,i,len(qs),start)
        info.update(end_ns=time.time_ns())
        put(dst,dict(info,rows=rows))
        outfile(attempt,dict(info,status='complete'))

def run(out,smoke):
    qs,_=dataset(smoke)
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='entry-') as scratch:
        forward,_=grade.open_model(Path(scratch),out)
        import torch
        for q in (qs[:3] if smoke else [qs[i] for i in grade.SMOKE]):
            timed(q,'Full',forward)
        torch.cuda.synchronize()
        drive(out,qs,forward,job_id(),smoke)

def checked(path,qs,r,pos,arm):
    block=get(path)
    check(block['task']==f'{r}-{pos}-{arm}','block mismatch')
    for q,row in zip(shuffled(qs,r),block['rows'],strict=True):
        validate(q,arm,row)
    return block

def verify(out,smoke=False):
    ident=read(out/'identity.json')
    grade.validate_device(ident['environment'])
    check(ident['code_sha256']==grade.code_hash() and ident['input_sha256']==grade.PACK_HASH
          and ident['environment_sha256']==grade.digest(grade.dumps(ident['environment']))
          and ident['config_sha256']==grade.CONFIG and ident['base_sha256']==grade.BASE and ident['adapter_sha256']==grade.ADAPTER,'GradeSQL identity')
    qs,db=dataset(smoke)
    return tables(out,qs,db,smoke)

def tables(out,qs,db,smoke):
    cells=[]; rows=[]; by={}
    for r,pos,arm in schedule(smoke):
        block=checked(out/'blocks'/f'{r}-{pos}-{arm}.json',qs,r,pos,arm)
        data=block['rows']
        ms=sorted(z['elapsed_ns']/1e6 for z in data)
        for q,z in zip(shuffled(qs,r),data,strict=True):
            k=z['pick']
            tier,idx=grade.leading(q)
            row=dict(round=r,position=pos,arm=arm,session=block['session'],q=z['q'],db=db[z['q']],
                     elapsed_ms=z['elapsed_ns']/1e6,scores=len(z['scores']),winner=k,
                     group=group(q,idx,tier,k))
            by[r,arm,z['q']]=row
            rows.append(row)
        cells.append(dict(round=r,position=pos,arm=arm,session=block['session'],questions=len(qs),
                          scores=sum(len(z['scores']) for z in data),mean_ms=statistics.fmean(ms),
                          p50=statistics.median(ms),p95=ms[math.ceil(.95*len(ms))-1],p99=ms[math.ceil(.99*len(ms))-1]))
    for z in rows:
        ref=by[z['round'],'Full',z['q']]
        z.update(sql_changed=int(z['winner']!=ref['winner']),group_changed=int(z['group']!=ref['group']))
    paired=[]
    for r in range(1,2 if smoke else 5):
        for a,b in [('Full','R'),('R','Entry'),('Entry','G'),('R','G')]:
            v=[(db[q['q']],by[r,a,q['q']]['elapsed_ms']-by[r,b,q['q']]['elapsed_ms']) for q in qs]
            omitted=[statistics.fmean(d for c,d in v if c!=skip) for skip in set(c for c,d in v)
                     if any(c!=skip for c,d in v)]
            paired.append(dict(round=r,A=a,B=b,A_minus_B_ms=statistics.fmean(d for _,d in v),
                               omitted_min=min(omitted,default=None),omitted_max=max(omitted,default=None)))
    for name,content in [('cells',cells),('questions',rows),('paired',paired)]:
        writecsv(out/(name+'.csv'),content)
    return dict(blocks=len(cells),deliveries=len(rows),scores=sum(z['scores'] for z in rows))

def selfcheck():
    qs,db=dataset(False)
    assert len(set(db.values()))==11
    for q in qs:
        tier,first=grade.leading(q)
        vals={k:int(q['items'][k][0][:5],16)%3/2 for k in first}
        ref=grade.cert(q,vals)
        for arm in ARMS:
            seen=[]
            def score(k):
                seen.append(k)
                return vals[k]
            pick=decide(q,arm,score)
            key='full' if arm=='Full' else ('R' if arm=='Entry' and ref['G'] else 'G' if arm=='Entry' else arm)
            assert len(seen)==ref[key] and first[pick]==ref['reference_slot' if arm=='Full' else key+'_slot']
    assert len({(a,pos) for _,pos,a in schedule(False)})==16
    with tempfile.TemporaryDirectory() as tmp:
        small=[qs[i] for i in grade.SMOKE]
        drive(Path(tmp),small,lambda ids,h:(0.5,0,10,0.),'fixture',True)
        assert tables(Path(tmp),small,db,True)['deliveries']==12
    print('GradeSQL · 全部 1534 题合成边界与四策略通过')
