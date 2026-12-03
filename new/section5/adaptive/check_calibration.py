"""Check BIRD post-hoc calibration decision paths directly against the score capture."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path

from check_replay import POLICIES, candidates, possible, read_json


def audit(source,run):
    capture = read_json(source/'bird-purchase-order/evidence/capture.json.gz')
    scores = {r['q']:{v['key']:v['score'] for v in r['verifications']}
              for r in read_json(source/'bird-purchase-order/evidence/scores.json')}
    path=run/'calibration-decisions.jsonl.gz'
    records = {}
    for line in gzip.open(path,'rt'):
        row=json.loads(line)
        key=row['q'],row['endpoint']
        assert key not in records
        records[key]=row
    summary=read_json(run/'calibration.json')
    calls=defaultdict(Counter)
    diffs=defaultdict(Counter)
    total=Counter()
    marginals=Counter()
    for q in capture:
        if q['q'] not in scores:
            continue
        s=scores[q['q']]
        original,labels=candidates(q)
        actual=[s[q['slots'][j]['key']] for j in original]
        winner=max(range(len(actual)),key=actual.__getitem__)
        marginals['all_zero']+=max(actual)==0
        marginals['all_one']+=min(actual)==1
        for v in actual:
            marginals['zero' if v==0 else 'one' if v==1 else 'interior']+=1
        for ep,values in labels.items():
            record=records.pop((q['q'],ep))
            assert record['family']==q['family']
            paths=record['policies']
            assert set(paths)==POLICIES
            for name,p in paths.items():
                observed=[None]*len(actual)
                for j in p['path']:
                    assert 0<=j<len(observed) and observed[j] is None
                    assert len({values[i] for i in possible(observed)})>1
                    observed[j]=actual[j]
                terminal=possible(observed)
                assert winner in terminal and p['chosen']==min(terminal)
                assert {values[i] for i in terminal}=={values[winner]}
                n=len(p['path'])
                total['certified_trajectories']+=1
                total['checked_nonterminal_prefixes']+=n
                calls[ep][name]+=n
                if name!='adaptive':
                    d=n-len(paths['adaptive']['path'])
                    k=diffs[ep,name]
                    k['gross_saved']+=max(d,0)
                    k['gross_added']+=max(-d,0)
                    k['better']+=d>0
                    k['worse']+=d<0
    assert not records
    diag=summary['primary_prior_diagnostics']['bird']
    assert [marginals[x] for x in ('zero','interior','one')]==diag['observed_zero_interior_one']
    for x in ('all_zero','all_one'):
        assert marginals[x]==diag['observed_'+x]
    for ep,b in summary['sensitivity'].items():
        assert calls[ep]==b['calls']
        for name,cmp in b['comparisons'].items():
            assert all(cmp[k]==v for k,v in diffs[ep,name].items())
    return dict(counters=total,calls=dict(calls),bird_observed_marginals=marginals,
                decisions_hash=hashlib.sha256(path.read_bytes()).hexdigest())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence',type=Path)
    parser.add_argument('run',type=Path)
    args=parser.parse_args()
    print(json.dumps(audit(args.evidence,args.run),indent=2,sort_keys=True))
