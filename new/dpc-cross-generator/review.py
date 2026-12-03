"""Replay both five-slot services and paired database-cluster uncertainty."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent.parent/'policies'))
import voting

def write(path,obj):
    path.write_bytes((json.dumps(obj,indent=2,sort_keys=True)+'\n').encode())

def row_record(row):
    u=row['u']
    assert len(row['slots'])==5
    raw_slots=row['slots']
    keys,weights,reps=voting.prepare(row,'lex')
    native=[u[i]['native'] for i in raw_slots]
    votes=Counter(k for k in native if k>=0)
    slot=next((j for j,g in enumerate(native) if g>=0 and votes[g]==max(votes.values())),-1)
    winner=raw_slots[slot] if slot>=0 else -1
    assert winner==row['native_rep'] and slot==row['audit']['slot']
    assert row['audit']['formatted_sha256']==row['delivery_hash']
    if winner>=0:
        assert u[winner]['formhash']==row['delivery_hash']
    freq=sorted(range(len(reps)),key=lambda i:(-weights[i],i))
    later=freq[0]>0
    gold_ok=row['audit']['gold_status']=='ok'
    flags=dict(
        raw_distinct=len(u),lex_distinct=len(keys),max_votes=max(weights),
        any_raw_repeat=len(u)<5,any_key_repeat=len(keys)<5,
        two_success_raw=sum(v['status']=='ok' for v in u)>=2,
        two_success_keys=sum(v['status']=='ok' for v in keys)>=2,
        two_native_classes=len(votes)>=2,all_failed=slot<0,
        any_raw_failure=any(v['status']!='ok' for v in u),
        any_fmt_failure=any(v['fstatus']!='ok' for v in u),
        raw_failed_slots=sum(u[i]['status']!='ok' for i in raw_slots),
        form_failed_slots=sum(u[i]['fstatus']!='ok' for i in raw_slots),
        ordered=row['ordered'],clock=row['clock'],unordered_limit=row['unordered_limit'],
        later_first_key=later,
        later_first_success=later and keys[freq[0]]['native']>=0,
        later_first_in_winning_group=later and winner>=0 and keys[freq[0]]['native']==u[winner]['native'],
        later_first_earlier_text=later and any(keys[j]['form']!=keys[freq[0]]['form'] for j in range(freq[0])),
        gold_observed=gold_ok,gold_selected=gold_ok and slot>=0 and u[winner]['gold'],
        gold_first=gold_ok and u[0]['gold'], gold_any=gold_ok and any(v['gold'] is True for v in u))
    cold_bills={}
    res=voting.compute(row,'lex')
    for cache in ('cold','first'):
        for order in ('freq','first'):
            plan=res[cache]['plans'][order]
            g,r=(plan['stops'][t] for t in ('g','r'))
            g_fee,g_rep,unpaid,gcheck=g
            r_fee,r_rep,_,rcheck=r
            assert g_fee<=r_fee and rcheck[1]
            if winner<0:
                assert g_rep==r_rep==-1
            else:
                assert u[r_rep]['formhash']==row['audit']['formatted_sha256']
                g_obs=u[g_rep]
                assert (g_obs['formhash']==u[winner]['formhash'] or
                        (g_obs['fstatus']=='ok' and g_obs['full']==u[winner]['full']
                         and not row['clock'] and not row['unordered_limit']))
            cold_bills[cache+'_'+order]=dict(G=g_fee,R=r_fee,extra=r_fee-g_fee,
                prepaid=res[cache]['build'],G_raw_rep=g_rep,R_raw_rep=r_rep,
                G_native_text=bool(gcheck[1]),R_native_slot=bool(rcheck[0]),
                G_unpaid_earlier_forms=unpaid,trace=plan['trace'])
    return dict(id=row['id'],db=row['db'],generator=row['generator'],
                flags=flags,bills=cold_bills,reference_slot=slot)

def percentile(values,p):
    values=sorted(values)
    z=(len(values)-1)*p
    lo=int(z)
    return values[lo]+(z-lo)*(values[min(lo+1,len(values)-1)]-values[lo])

def summarize(rows):
    a={g:sorted([r for r in rows if r['generator']==g],key=lambda r:r['id']) for g in ('dpc','omni')}
    assert [(r['id'],r['db']) for r in a['dpc']]==[(r['id'],r['db']) for r in a['omni']]
    assert [r['id'] for r in a['dpc']]==list(range(2147))
    dbs=sorted(set(r['db'] for r in rows))
    assert len(dbs)==40
    out={}
    for gen,part in a.items():
        features={k:sum(r['flags'][k] for r in part) for k in part[0]['flags']}
        distributions={k:dict(Counter(r['flags'][k] for r in part)) for k in ('raw_distinct','lex_distinct','max_votes')}
        outputs={}
        for ep in part[0]['bills']:
            bills=[r['bills'][ep] for r in part]
            affected=[r for r in part if r['bills'][ep]['extra']>0]
            counts=Counter(r['db'] for r in affected)
            bydb={}
            for db in dbs:
                bs=[r['bills'][ep] for r in part if r['db']==db]
                bydb[db]=dict(n=len(bs),G=sum(b['G'] for b in bs),R=sum(b['R'] for b in bs),
                              affected=sum(b['extra']>0 for b in bs),extra=sum(b['extra'] for b in bs))
            extra=sum(b['extra'] for b in bills)
            outputs[ep]=dict(G=sum(b['G'] for b in bills),R=sum(b['R'] for b in bills),
                extra=extra,prepaid=sum(b['prepaid'] for b in bills),
                per100=100*extra/len(part),affected=len(affected),affected_databases=len(counts),
                hist=dict(Counter(b['extra'] for b in bills)),bydb=bydb,
                actual_G_different=sum(not b['G_native_text'] for b in bills),
                actual_G_different_affected=sum(not r['bills'][ep]['G_native_text'] for r in affected),
                actual_R_different_slot=sum(not b['R_native_slot'] for b in bills),
                affected_earlier_unpaid_form=sum(r['bills'][ep]['G_unpaid_earlier_forms']>0 for r in affected),
                affected_later_first_key=sum(r['flags']['later_first_key'] for r in affected),
                affected_two_competing_results=sum(r['flags']['two_native_classes'] for r in affected))
        out[gen]=dict(n=len(part),databases=len(dbs),counts=features,distributions=distributions,endpoints=outputs)
    rng=random.Random(20261202)
    indexed=[{ep:[out[g]['endpoints'][ep]['bydb'][db]['extra'] for g in a] for ep in outputs} for db in dbs]
    n=[out['dpc']['endpoints']['cold_freq']['bydb'][db]['n'] for db in dbs]
    draws=defaultdict(list)
    for _ in range(10_000):
        ds=rng.choices(range(len(dbs)),k=len(dbs))
        denom=sum(n[i] for i in ds)
        for ep in outputs:
            left=100*sum(indexed[i][ep][0] for i in ds)/denom
            right=100*sum(indexed[i][ep][1] for i in ds)/denom
            for g,v in zip(('dpc','omni','dpc_minus_omni'),(left,right,left-right)):
                draws[g,ep].append(v)
    contrasts={}
    for ep in outputs:
        pairs=[(l['bills'][ep]['extra'],r['bills'][ep]['extra']) for l,r in zip(a['dpc'],a['omni'])]
        contrasts[ep]=dict(per100=100*sum(x-y for x,y in pairs)/len(pairs),
             only_dpc=sum(x>0 and y==0 for x,y in pairs),only_omni=sum(x==0 and y>0 for x,y in pairs),
             both=sum(x>0 and y>0 for x,y in pairs),equal=sum(x==y for x,y in pairs))
        for g in ('dpc','omni','dpc_minus_omni'):
            block=contrasts[ep] if g=='dpc_minus_omni' else out[g]['endpoints'][ep]
            block['ci95']=[percentile(draws[g,ep],p) for p in (.025,.975)]
    out['dpc_minus_omni']=contrasts
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    args.output.mkdir(exist_ok=True,parents=True)
    with gzip.open(HERE/'observations.jsonl.gz','rt') as f:
        rows=[row_record(json.loads(line)) for line in f]
    write(args.output/'summary.json',summarize(rows))
    with (args.output/'ledger.jsonl').open('wb') as f:
        for r in rows:
            f.write((json.dumps(r,sort_keys=True,separators=(',',':'))+'\n').encode())
    subprocess.run([sys.executable,str(HERE/'independent.py'),'--module',str(HERE),
                    '--ledger',str(args.output/'ledger.jsonl'),'--output',str(args.output/'independent.json')],
                   stdout=subprocess.DEVNULL,check=True)
    for name in ('summary.json','ledger.jsonl','independent.json'):
        digest=hashlib.sha256((args.output/name).read_bytes()).hexdigest()
        released=HERE/'expected.json'
        if released.exists():
            assert json.loads(released.read_bytes())[name]==digest
        print(name,digest)

if __name__=='__main__':
    main()
