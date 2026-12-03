"""Unchanged shared routines from contract-secondver/analyze.py for standalone review."""
from itertools import combinations, product


def solve(q):
    if q.get('missing'):
        return dict(q=q['q'],family=q['family'],missing=True,**dict.fromkeys(('x','full_v','surviving_keys','success_classes','valid_sql','distinct_texts','surviving_results','surviving_texts','shared_complete','text_paid','result_paid','text_minimum','result_minimum'),0),best_tier=-1,reference_slot=None,text_slot=None,result_slot=None)
    slots=q['slots']; seen={r['key']:r['score'] for r in q['verifications']};tier=max(s['tier'] for s in slots)
    valid=[i for i,s in enumerate(slots) if s['tier']==tier]
    keys=list(dict.fromkeys(slots[i]['key'] for i in valid))
    def winner(val):return max(valid,key=lambda i:(val[slots[i]['key']],-i))
    ref=winner(seen)
    # Shared input keys imply a monotone winner per coordinate: earliest eligible slot wins its internal tie.
    def feasible(known):
        out=set();mini={k:seen[k] if k in known else 0. for k in keys}
        for k in keys:
            vals=mini.copy();vals[k]=seen[k] if k in known else 1.;out.add(winner(vals))
        # An independent exhaustive vertex enumeration also tests the actual unread scalar as an interior point.
        unk=[k for k in keys if k not in known]
        expected={winner({**mini,**dict(zip(unk,u))}) for u in product(*[(0.,seen[k],1.) for k in unk])}
        assert out==expected and ref in out
        return out
    record=dict(q=q['q'], family=q['family'], x=sum(e['issued'] for e in q['executions']),full_v=len(seen),surviving_keys=len(keys),
                success_classes=len({s['result'] for s in slots if s['tier']>0}),
                valid_sql=len({s['text'] for s in slots if s['tier']>0}), distinct_texts=len({s['text'] for s in slots}),
                surviving_results=len({slots[i]['result'] for i in valid}),surviving_texts=len({slots[i]['text'] for i in valid}),
                shared_complete=any(len({s['text'] for s in slots if s['tier']>0 and s['result']==r})>1 for r in {s['result'] for s in slots}),
                best_tier=tier,reference_slot=ref)
    subsets={frozenset(K):feasible(set(K)) for n in range(len(keys)+1) for K in combinations(keys,n)}
    for key in ('text','result'):
        cert={K for K,W in subsets.items() if len({slots[i][key] for i in W})==1}
        n=next(i for i in range(len(keys)+1) if frozenset(keys[:i]) in cert)
        g=min(subsets[frozenset(keys[:n])]);assert slots[ref][key]==slots[g][key]
        record[key+'_paid']=n;record[key+'_minimum']=min(map(len,cert));record[key+'_slot']=g
    assert record['text_paid']>=record['result_paid'] and record['text_minimum']>=record['result_minimum']
    return record
