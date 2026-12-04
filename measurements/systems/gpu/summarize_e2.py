"""Independently cost, re-score and check measured batches from portable numeric ledgers."""
import argparse,collections,csv,hashlib,json,math,random,statistics,struct
from pathlib import Path
from collections import defaultdict
def read(p):return [json.loads(l) for l in p.read_text().splitlines()]
def pct(v,q):
    x=sorted(v);i=(len(x)-1)*q;a=math.floor(i);b=math.ceil(i);return x[a]+(x[b]-x[a])*(i-a)
def stat(v):return dict(mean=statistics.mean(v),p50=pct(v,.5),p95=pct(v,.95),p99=pct(v,.99))
def f32(x):return struct.unpack('f',struct.pack('f',x))[0]
def earliest(ref,arm,order,scores):
    # Construct attainable winner assignments under the float32 score contract.
    # The very low score exposes tied rounded sums across shared-token SQLs.
    # These witnesses cross-check this panel, not a complete decision procedure.
    keys=ref['tokens'];p=ref['priors'];label=ref['literals'] if arm in ('PR','R') else ref['labels']
    by=defaultdict(list)
    for j,k in enumerate(keys):by[k].append(j)
    known={}
    for n in range(len(order)+1):
        possibilities=set()
        for unknown in [None,*[k for k in by if k not in known]]:
            opts=[(f32(p[j]+known[k]),-j,j) for k in known for j in by[k]]
            if unknown is None:
                if opts:possibilities.add(label[max(opts)[2]])
            else:
                for value in (0.,-2.**50):
                    candidates=opts+[(f32(p[j]+value),-j,j) for j in by[unknown]]
                    possibilities.add(label[max(candidates)[2]])
        if len(possibilities)==1:return n
        if n<len(order):known[keys[order[n]]]=scores[order[n]]
    raise ValueError('no exhaustive certificate')
def bootstrap(qs,delta):
    randomizer=random.Random(20261204);groups=defaultdict(list)
    for q,v in qs.items():groups[q[0]].append(v)
    db=sorted(groups); sums={d:sum(groups[d]) for d in db};ns={d:len(groups[d]) for d in db}
    sample=[]
    for _ in range(4000):
        draw=randomizer.choices(db,k=len(db))
        sample.append(sum(sums[d] for d in draw)/sum(ns[d] for d in draw))
    return [pct(sample,.025),pct(sample,.975)]
def price_ci(records):
    dbs=sorted(records)
    rng=random.Random(20261204)
    vals=[]
    for _ in range(4000):
        sample=rng.choices(dbs,k=len(dbs))
        den=sum(records[d][1] for d in sample)
        if den:vals.append(-sum(records[d][0] for d in sample)/den)
    return dict(finite=len(vals),sampled=4000,interval=[pct(vals,.025),pct(vals,.975)] if vals else None)
def report(root):
    refs={(r['id'],r['B']):r for r in read(root/'reference.jsonl')}
    services=read(root/'services.jsonl');sat=read(root/'saturation.jsonl');con=read(root/'concurrency.jsonl')
    assert len(refs)==500 and len(services)==5000 and len(con)==48
    cells=defaultdict(list);items=defaultdict(dict);diff={};cross={};prior_checks=collections.Counter();off=[]
    for (qid,b),r in refs.items():
        k=r['tokens'];assert len(set(k))==len(r['order'])
        assert r['winner']==max(range(len(k)),key=lambda j:(f32(r['priors'][j]+r['scores'][j]),-j))
    for r in services:
        q,b,a,rep=r['id'],r['B'],r['arm'],r['rep']; ref=refs[q,b]; slots=[j for z in r['batches'] for j in z['inputs']]
        counts=len(slots);launches=len(r['batches']);purchased_labels=[ref['tokens'][j] for j in slots];expected=[ref['tokens'][j] for j in ref['order'][:counts]]
        assert purchased_labels==expected
        assert all(len(z['inputs'])==b for z in r['batches'][:-1]) and all(0<len(z['inputs'])<=b for z in r['batches'])
        for z in r['batches']:
            assert z['scores']==[ref['scores'][j] for j in z['inputs']]
        w=ref['winner'];sel=r['slot']
        l='literals' if a in ('R','PR') else 'labels'
        assert ref[l][w]==ref[l][sel] and r['exact']==(ref['literals'][sel]==ref['literals'][w])
        if a in ('PG','PR','R','U'):
            lo=earliest(ref,a,ref['order'],ref['scores'])
            if lo!=r['earliest_sequential']:off.append([q,b,a,lo,r['earliest_sequential']])
        assert counts-r['earliest_sequential']==r['overshoot']
        assert 0<=r['terminal_overshoot']<b and r['terminal_overshoot']<=counts
        e=r['elapsed_ns'];g=r['forward_ns'];exe=r['exec_ns']
        assert e>=g+exe and g==sum(z['forward_ns'] for z in r['batches'])
        t=dict(id=q,db=r['db'],elapsed_ms=e/1e6,orchestration_ms=(e-g-exe)/1e6,verifier_ms=g/1e6,sql_ms=exe/1e6,
               candidates=counts,launches=launches,earliest=r['earliest_sequential'],signed_over=r['overshoot'],trailing=r['terminal_overshoot'],sql=len(r['sql']),padded_tokens=sum(z['pad_tokens'] for z in r['batches']))
        cells[b,a].append(t); assert (rep,q) not in items[b,a];items[b,a][rep,q]=t
    pricing={};summaries=[]
    for (b,a),rows in sorted(cells.items()):
        row={'B':b,'arm':a}
        for k in ('candidates','launches','earliest','signed_over','trailing','sql','padded_tokens'):
            row[k+'_per_100']=sum(r[k] for r in rows)/2
        for k in ('elapsed_ms','verifier_ms','sql_ms','orchestration_ms'):row[k]=stat([r[k] for r in rows])
        summaries.append(row)
    for b in (1,2,4,8,16):
        for a,bb in [('PR','PG'),('U','S'),('U','R'),('S','R')]:
            x,y=items[b,a],items[b,bb];assert x.keys()==y.keys()
            vals=defaultdict(list)
            for k in x:
                vals[x[k]['db'],k[1]].append(x[k]['elapsed_ms']-y[k]['elapsed_ms'])
            ds=statistics.mean(x[k]['sql']-y[k]['sql'] for k in x)
            dm=statistics.mean(x[k]['elapsed_ms']-y[k]['elapsed_ms'] for k in x)
            ci=bootstrap({k:statistics.mean(v) for k,v in vals.items()},None)
            pby=defaultdict(lambda:[0,0])
            for k,z in x.items():
                bucket=pby[z['db']];bucket[0]+=z['elapsed_ms']-y[k]['elapsed_ms'];bucket[1]+=z['sql']-y[k]['sql']
            pricing[f'{b}:{a}-{bb}']={'critical_ms_db_bootstrap':price_ci(pby) if ds!=0 else None,'mean_delta_ms':dm,'db_ci95':ci,'mean_delta_exec':ds,'added_ms_per_exec_at_tie':(-dm/ds if ds!=0 else None)}
        delta=[];changed_score=changed_text=changed_slot=changed_label=0
        for (q,bb),r in refs.items():
            if bb!=b:continue
            t=refs[q,1];d=[abs(r['scores'][j]-t['scores'][j]) for j in r['order']]
            delta+=d;changed_score+=sum(v!=0 for v in d)
            changed_slot+=r['winner']!=t['winner'];changed_text+=r['literals'][r['winner']]!=t['literals'][t['winner']]
            changed_label+=r['labels'][r['winner']]!=t['labels'][t['winner']]
        cross[b]=dict(unique_inputs=len(delta),changed_scores=changed_score,abs_delta=stat(delta),max_delta=max(delta),changed_winner_slot=changed_slot,changed_winner_text=changed_text,changed_winner_result=changed_label)
    satcells=[]
    for b in (1,2,4,8,16):
        allb=[r for r in sat if r['B']==b];n=sum(r['n'] for r in allb);t=sum(r['elapsed_ns'] for r in allb)/1e6;assert n==2880
        per=[r['elapsed_ns']/r['n']/1e6 for r in allb for _ in range(r['n'])]
        satcells.append(dict(B=b,candidates=n,launches=len(allb),ms_per_candidate=t/n,per_candidate_distribution=stat(per),candidates_per_s=n*1000/t,padded_tokens=sum(r['pad_tokens'] for r in allb)))
    concells=[]
    for (c,b,a) in sorted({(r['concurrency'],r['B'],r['arm']) for r in con}):
        sr=[r for r in con if (r['concurrency'],r['B'],r['arm'])==(c,b,a)];n=sum(len(r['rows']) for r in sr)
        assert n==200
        dt=sum(r['makespan_ns'] for r in sr);ts=[x[2]/1e6 for r in sr for x in r['rows']]
        for rr in sr:
            for q,j,*_ in rr['rows']:
                ref=refs[q,b];label='labels' if a=='PG' else 'literals';assert ref[label][j]==ref[label][ref['winner']]
        concells.append(dict(clients=c,B=b,arm=a,requests=n,qps=n*1e9/dt,response_ms=stat(ts),forwards=sum(x[3] for r in sr for x in r['rows'])/2,synchronized_service_fraction=sum(x[4] for r in sr for x in r['rows'])/dt))
    return dict(services=summaries,pricing=pricing,saturated=satcells,concurrency=concells,numeric=cross,independent_bound_mismatches=off)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('records',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    a.out.write_text(json.dumps(report(a.records),indent=2,sort_keys=True,allow_nan=False)+'\n')
