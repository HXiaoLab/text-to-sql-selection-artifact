"""Fresh full-panel singleton vs native length-ordered 12-slot scoring, with per-question receipts."""
import argparse
import gzip
import json
import hashlib
import math
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lever'))
from policy import f32
def inputs():
    path=Path(__file__).with_name('lever-full.jsonl.gz')
    with gzip.open(path,'rt') as f: rows=list(map(json.loads,f))
    if len({q['q'] for q in rows})!=1032 or sum(len(q['tokens']) for q in rows)!=19358:
        raise ValueError('Full LEVER panel inventory changed')
    for q in rows:
        n=len(q['tokens'])
        if any(len(q[k])!=n for k in ('batches','texts','priors','legacy','labels')):
            raise ValueError('Unmatched LEVER slot inventory')
        order=sorted(range(n),key=lambda i:len(q['tokens'][i]))
        if any(q['batches'][i]!=j//12 for j,i in enumerate(order)):
            raise ValueError('Original 12-slot length-sorted group changed')
    return rows
def run(args):
    from scorer import Scorer
    rows=inputs();model=Scorer(args.model)
    assert len(rows)==1032
    if args.profile=='smoke':rows=rows[:3]
    args.output.mkdir(parents=True,exist_ok=True)
    changes={k:0 for k in ('text','result','historical_text','historical_result')};pairs=0
    for n,q in enumerate(rows,1):
        path=args.output/f"q{q['q']}.json"; seq=q['tokens']
        if path.exists():r=json.loads(path.read_text())
        else:
            scores=[]; costs=[];raw={}
            for native in (False,True):
                target=[None]*len(seq);runs=[]
                batches=sorted(set(q['batches'])) if native else range(len(seq))
                for b in batches:
                    slots=[i for i,j in enumerate(q['batches']) if j==b] if native else [b]
                    if native:slots.sort(key=lambda i:(len(seq[i]),i))
                    values,ns,_,pad=model.score([seq[i] for i in slots])
                    for i,val in zip(slots,values,strict=True):target[i]=val
                    runs.append(dict(slots=slots,ns=ns,pad=pad))
                scores.append(target);costs.append(runs)
            for kind,values in zip(('singleton','native','legacy'),scores+[q['legacy']],strict=True):
                if not all(math.isfinite(v) and v<=0 for v in values):
                    raise ValueError('Invalid exhaustive LEVER log probability')
                win=max(range(len(values)),key=lambda i:(f32(f32(q['priors'][i])+f32(values[i])),-i))
                raw[kind]=dict(slot=win,text=q['texts'][win],result=q['labels'][win],logp=values)
            r=dict(q=q['q'],db=q['db'],values=raw,launches=costs)
            tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(r,separators=(',',':')));tmp.replace(path)
        for k in ('text','result'):
            v=r['values'];changes[k]+=v['native'][k]!=v['singleton'][k];changes['historical_'+k]+=v['native'][k]!=v['legacy'][k]
        pairs+=len(seq)
        if n%12==0 or n==len(rows):print(f'Full LEVER [{n}/{len(rows)}] questions',flush=True)
    (args.output/'summary.json').write_text(json.dumps(dict(questions=len(rows),databases=len({q["db"] for q in rows}),slots=pairs,drift=changes),indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);p.add_argument('--model',required=True,type=Path);p.add_argument('--profile',choices=['smoke','full'],required=True);run(p.parse_args())
