"""Independent direct completion enumerator, using only deidentified numerical data."""
from collections import defaultdict
from itertools import combinations, product
import json
from pathlib import Path
import sys


def check(path):
    data=json.loads((path/'ledger.json').read_bytes());stats=json.loads((path/'paired.json').read_bytes());tests=0
    for row,z in zip(data,stats,strict=True):
        assert (row['q'],row['family'])==(z['q'],z['family'])
        s=row['slots']
        if not s:
            assert row['missing'] and z['x']==z['text_paid']==z['result_paid']==0;continue
        assert len(s)==4
        score={r['key']:r['score'] for r in row['verifications']}
        tiers={x['text']:x['tier'] for x in row['executions']}
        assert all(tiers[x['text']]==x['tier'] for x in s) and set(score)=={x['key'] for x in s}
        assert all(0<=v<=1 for v in score.values());assert len(score)==len({r['hash'] for r in row['verifications']})
        assert len(tiers)==len({x['sql_hash'] for x in row['executions']}) and sum(e['issued'] for e in row['executions'])==z['x']
        def oracle(scores):
            # Compare all slots directly, in original order, updating only on a strict improvement.
            best=None;idx=None
            for i,x in enumerate(s):
                rank=(x['tier'],scores[x['key']]);
                if best is None or rank>best:idx,best=i,rank
            return idx
        true=oracle(score);assert z['reference_slot']==true
        candidates=[x for x in s if x['tier']==max(tiers.values())]
        ordered=list(dict.fromkeys(x['key'] for x in candidates))
        captable=defaultdict(list)
        for count in range(len(ordered)+1):
            for subset in combinations(ordered,count):
                free=[k for k in ordered if k not in subset];poss={name:set() for name in ('text','result')}
                for combo in product(*[(0.,1.) for _ in free]):
                    sim=score.copy();sim.update(zip(free,combo));i=oracle(sim);tests+=1
                    for name in poss:poss[name].add(s[i][name])
                for name,options in poss.items():
                    if len(options)==1:
                        assert options=={s[true][name]};captable[name].append(subset)
        for name in ('text','result'):
            assert z[name+'_minimum']==min(len(v) for v in captable[name]);assert z[name+'_paid']==min(len(v) for v in captable[name] if v==tuple(ordered[:len(v)]));assert s[z[name+'_slot']][name]==s[true][name]
    print(json.dumps({'arrivals':len(data),'complete_binary_assignments':tests,'checks':'all passed'}))

if __name__=='__main__':check(Path(sys.argv[1]))
