"""Reconstruct paid calls from an anonymous exhaustive oracle. No model inputs needed."""
from collections import Counter, defaultdict
from itertools import combinations, product
import argparse
import json
from pathlib import Path
from random import Random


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


def percentile(xs,p):
    i=(len(xs)-1)*p;j=int(i);return xs[j]+(xs[min(j+1,len(xs)-1)]-xs[j])*(i-j)


def summarize(records,ledger):
    groups=defaultdict(list)
    for r in records:groups[r['family']].append(r)
    def dist(name):return dict(sorted(Counter(r[name] for r in records).items()))
    def total(name):return sum(r[name] for r in records)
    ans={k:total(k) for k in ('x','full_v','result_paid','text_paid','result_minimum','text_minimum','surviving_keys','shared_complete')}
    ans['extract_failure_slots']=sum(sum(not q['executions'][s['text']]['issued'] for s in q['slots']) for q in ledger);ans['n']=len(records);ans['families']=len(groups);ans['missing_source_text']=sum(bool(r.get('missing')) for r in records)
    for v in ('best_tier','valid_sql','success_classes','surviving_texts','surviving_results','distinct_texts'):ans[v+'_distribution']=dist(v)
    ans['surviving_all_one_text']=sum(r['surviving_texts']==1 for r in records)
    ans['competing_surviving_positive_results']=sum(r['best_tier']>0 and r['surviving_results']>1 for r in records)
    ans['issued_execution_texts']=sum(sum(e['issued'] for e in q['executions']) for q in ledger)
    ans['rejected_unique_empty_texts']=sum(sum(not e['issued'] for e in q['executions']) for q in ledger)
    ans['distinct_surviving_texts_one_result']=sum(r['surviving_texts']>1 and r['surviving_results']==1 for r in records)
    fs=sorted(groups);ans['per_family']=[]
    for f in fs:
        rs=groups[f];ans['per_family'].append(dict(family=f,n=len(rs),**{k:sum(r[k] for r in rs) for k in ('x','full_v','text_paid','result_paid','text_minimum','result_minimum','shared_complete')}))
    for method in ('paid','minimum'):
        arr=[sum(r['text_'+method]-r['result_'+method] for r in groups[f]) for f in fs];sizes=[len(groups[f]) for f in fs]
        rng=Random(61201);rep=[]
        for _ in range(20000):
            bs=rng.choices(range(len(fs)),k=len(fs));rep.append(100*sum(arr[i] for i in bs)/sum(sizes[i] for i in bs))
        rep.sort();ans[method+'_delta_v_per_100']=[100*sum(arr)/len(records),percentile(rep,.025),percentile(rep,.975)]
        ans[method+'_positive_pools']=sum(r['text_'+method]>r['result_'+method] for r in records)
    vs=[v for q in ledger for v in q['verifications']];ans['scores_at_zero']=sum(v['score']==0 for v in vs);ans['scores_at_one']=sum(v['score']==1 for v in vs);ans['scores_no_decision']=sum(v['decision_position']==0 for v in vs);ans['cross_question_key_reuses']=sum(v['prior_question'] is not None for v in vs)
    ans['modeled_max_decoding']=sum(v['decoded_length'] for v in vs);ans['oracle_forward_seconds']=sum(v['seconds'] for v in vs);ans['oracle_input_tokens']=sum(v['tokens'] for v in vs);ans['sql_seconds']=sum(v['seconds'] for q in ledger for v in q['executions']);ans['full_decode_checks']=sum('repeat_score' in v for v in vs)
    assert all(v['score']==v['repeat_score'] and v['decision_position']==v['repeat_position'] for v in vs if 'repeat_score' in v)
    return ans


def main():
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);o=p.parse_args().directory
    ledger=json.loads((o/'ledger.json').read_bytes());assert [r['q'] for r in ledger]==list(range(64)) and all(len(r['slots'])==(0 if r.get('missing') else 4) for r in ledger)
    rows=[solve(r) for r in ledger];summary=summarize(rows,ledger)
    for name,obj in [('paired.json',rows),('summary.json',summary)]: (o/name).write_text(json.dumps(obj,indent=2,sort_keys=True)+'\n',encoding='utf8')
    print(json.dumps(summary,sort_keys=True))

if __name__=='__main__':main()
