"""Reconstruct exact delivery costs from numeric evidence, including all screened arrivals."""
import argparse
from collections import Counter
from copy import deepcopy
from itertools import product, combinations
import json
from pathlib import Path
from random import Random

BASE=Path(__file__).resolve().parent
from certificates import solve

def percentile(sample,p):
    i=(len(sample)-1)*p; j=int(i); return sample[j]+(i-j)*(sample[min(j+1,len(sample)-1)]-sample[j])

def independent(row,record):
    """Enumerate binary completions for every information subset; rank by a direct loop."""
    slots=row['slots']; scores={e['key']:e['score'] for e in row['verifications']}
    tier=max(s['tier'] for s in slots); keys=list(dict.fromkeys(s['key'] for s in slots if s['tier']==tier))
    def top(v):
        best=0
        for i,s in enumerate(slots):
            b=slots[best]
            if (s['tier'],v[s['key']])>(b['tier'],v[b['key']]):best=i
        return best
    actual=top(scores); assert record['reference_slot']==actual
    valid_sets={'text':[],'result':[]}; count=0
    for n in range(len(keys)+1):
        for known in combinations(keys,n):
            free=[k for k in keys if k not in known]
            possible=set()
            for u in product((0.,1.),repeat=len(free)):
                v=dict(scores);v.update(zip(free,u));possible.add(top(v));count+=1
            for field in valid_sets:
                if len({slots[i][field] for i in possible})==1:
                    valid_sets[field].append(known)
                    assert all(slots[i][field]==slots[actual][field] for i in possible)
    for field,sets in valid_sets.items():
        assert min(map(len,sets))==record[field+'_minimum']
        assert min(len(k) for k in sets if k==tuple(keys[:len(k)]))==record[field+'_paid']
        assert slots[record[field+'_slot']][field]==slots[actual][field]
    return count

def interval(rows,metric,weights=None):
    groups={}
    for r in rows:groups.setdefault(r['family'],[]).append(r)
    data=[(sum(r[metric] for r in group)*((weights[db]/len(group)) if weights else 1),
           weights[db] if weights else len(group)) for db,group in sorted(groups.items())]
    def value(records):return 100*sum(x for x,n in records)/sum(n for x,n in records)
    rng=Random(61201);vals=sorted(value(rng.choices(data,k=len(data))) for _ in range(20000))
    return [value(data),percentile(vals,.025),percentile(vals,.975)]

def summarize(rows):
    counts={k:sum(r[k] for r in rows) for k in (
        'x','full_v','surviving_slots','surviving_texts','surviving_results','surviving_keys',
        'competing_texts','competing_results','same_result_different_text','mixed',
        'score_split','top_score_tie','winner_changed','answer_changed',
        'served_other_text','strict_served_other_text','positive_online','positive_min',
        'text_paid','result_paid','text_minimum','result_minimum','strict_result_paid','strict_result_minimum',
        'delta','delta_min','strict_delta','strict_delta_min','sql_seconds','validation_seconds','verifier_seconds')}
    counts['questions']=len(rows);counts['databases']=len({r['family'] for r in rows})
    counts['tiers']=dict(Counter(r['best_tier'] for r in rows))
    counts['same_top_score_all_distinct_keys']=sum(r['surviving_keys']>1 and not r['score_split'] for r in rows)
    counts['different_output_winner_in_competitive']=sum(r['competing_results'] and r['answer_changed'] for r in rows)
    counts['paired_premium_histogram']={m:dict(sorted(Counter(r[m] for r in rows).items())) for m in ('delta','strict_delta','delta_min','strict_delta_min')}
    return counts

def main(directory):
    load=lambda n:json.loads((directory/n).read_bytes())
    roster=json.loads((BASE/'roster.json').read_bytes());ledger=load('ledger.json');screen=load('screen.json')
    natural=[r['q'] for r in ledger if r['role']=='natural'];stress=[r['q'] for r in ledger if r['role']=='stress']
    assert natural==roster['natural'] and stress==[r['q'] for r in screen if r['eligible']]
    assert [r['q'] for r in screen]==roster['screen_order'][:len(screen)] and (len(stress)==40 or len(screen)==len(roster['screen_order']))
    assert not(set(natural)&set(stress));tested=0;details=[]
    for row in ledger:
        assert len(row['slots'])==8 and row['family']==roster['database_by_id'][str(row['q'])]
        runs=row['executions'];scorelist=row['verifications'];slot=row['slots']
        assert len({e['sql_hash'] for e in runs})==len(runs) and len({x['hash'] for x in scorelist})==len(scorelist)
        assert {v['key'] for v in scorelist}=={s['key'] for s in slot}
        assert all((s['tier'],s['result'])==(runs[s['text']]['tier'],runs[s['text']]['result']) for s in slot)
        assert all(0<=v['score']<=1 for v in scorelist)
        costs=solve(row);tested+=independent(row,costs)
        guarded=deepcopy(row)
        for s in guarded['slots']:
            if not runs[s['text']]['conservative']:s['result']=100+s['text']
        conservative=solve(guarded);tested+=independent(guarded,conservative)
        assert conservative['text_paid']==costs['text_paid']
        tier=costs['best_tier']; top=[s for s in slot if s['tier']==tier]
        earliest=next(i for i,s in enumerate(slot) if s['tier']==tier);winner=costs['reference_slot']
        actual_scores={v['key']:v['score'] for v in scorelist};sv=[actual_scores[key] for key in dict.fromkeys(s['key'] for s in top)]
        outputs={s['result'] for s in top}; unique_texts={s['text'] for s in top};shared=tier>0 and len(unique_texts)>len(outputs)
        mark=dict(role=row['role'],surviving_slots=len(top),competing_texts=len(unique_texts)>1 and tier>0,competing_results=len(outputs)>1 and tier>0,same_result_different_text=shared,mixed=shared and len(outputs)>1,score_split=len(set(sv))>1,top_score_tie=sv.count(max(sv))>1,winner_changed=winner!=earliest,answer_changed=slot[winner]['result']!=slot[earliest]['result'],
                  served_other_text=slot[costs['result_slot']]['text']!=slot[winner]['text'],strict_served_other_text=slot[conservative['result_slot']]['text']!=slot[winner]['text'],
                  strict_result_paid=conservative['result_paid'],strict_result_minimum=conservative['result_minimum'],
                  delta=costs['text_paid']-costs['result_paid'],delta_min=costs['text_minimum']-costs['result_minimum'],
                  strict_delta=costs['text_paid']-conservative['result_paid'],strict_delta_min=costs['text_minimum']-conservative['result_minimum'],
                  sql_seconds=sum(e['seconds'] for e in runs),validation_seconds=sum(e['validation_seconds'] for e in runs),verifier_seconds=sum(v['seconds'] for v in scorelist))
        mark.update(positive_online=mark['delta']>0,positive_min=mark['delta_min']>0)
        details.append({**costs,**mark})
    summary={}
    for role in ('natural','stress'):
        rows=[r for r in details if r['role']==role];s=summarize(rows)
        s['intervals']={k:interval(rows,k) for k in ('delta','delta_min','strict_delta','strict_delta_min')}
        if role=='natural':s['source_weighted']={k:interval(rows,k,roster['population_by_db']) for k in ('delta','delta_min','strict_delta','strict_delta_min')}
        s['by_top_tier_pattern']={name:summarize(inside) for name,inside in [(key,[r for r in rows if (('mixed' if r['mixed'] else 'different' if r['competing_results'] else 'same') if r['competing_texts'] else 'uncontested_or_failed')==key]) for key in ('mixed','different','same','uncontested_or_failed')] if inside}
        s['by_database']={db:summarize([r for r in rows if r['family']==db]) for db in sorted({r['family'] for r in rows})}
        summary[role]=s
    # Deterministic illustrative receipts; every group and zero-premium request remains in paired.json.
    illustrative={}
    pools_by_id={r['q']:r for r in ledger}
    for label,predicate in [
        ('guarded_mixed_split',lambda r:r['mixed'] and r['score_split'] and r['strict_delta']>0),
        ('materialized_mixed_split',lambda r:r['mixed'] and r['score_split'] and r['delta']>0),
        ('competing_zero_premium',lambda r:r['competing_results'] and r['delta']==0),
    ]:
        eligible=[r for r in details if predicate(r)]
        if not eligible:
            illustrative[label]=None
            continue
        first=min(eligible,key=lambda r:(r['role']!='natural',r['q']))
        row=pools_by_id[first['q']]
        scores={v['key']:v['score'] for v in row['verifications']}
        illustrative[label]={'q':row['q'],'family':row['family'],'role':row['role'],
            'text_paid':first['text_paid'],'result_paid':first['result_paid'],
            'strict_result_paid':first['strict_result_paid'],'native_slot':first['reference_slot'],
            'result_slot':first['result_slot'],'eligible_requests':len(eligible),
            'slots':[{'position':i,**slot,'score':scores[slot['key']],
                     'rows':row['executions'][slot['text']]['rows'],
                     'guarded':row['executions'][slot['text']]['conservative']} for i,slot in enumerate(row['slots'])]}
    summary['examples']=illustrative
    allv=[v for r in ledger for v in r['verifications']]
    repeats=[v for v in allv if 'repeat_score' in v]
    assert len(repeats)==2 and all((v['score'],v['decision_position'])==(v['repeat_score'],v['repeat_position']) for v in repeats)
    summary['audit']={'endpoint_assignments_across_subsets_both_scopes':tested,'screen_reads':sum(r['reads'] for r in screen),'screen_count':len(screen),'screen_seconds':sum(r['seconds'] for r in screen),'strict_validation_reads':sum(2*len(r['executions']) for r in ledger),'screen_read_mismatches':sum(not e.get('match_screen',True) for r in ledger for e in r['executions']),'input_tokens':sum(v['tokens'] for v in allv),'decode_tokens':sum(v['decoded_length'] for v in allv),'no_decision':sum(v['decision_position']==0 for v in allv),'score_0':sum(v['score']==0 for v in allv),'score_1':sum(v['score']==1 for v in allv),'full_decode_repeats':len(repeats),'repeat_seconds':sum(v['repeat_seconds'] for v in repeats),'across_request_identical_inputs':len(allv)-len({v['hash'] for v in allv})}
    for fname,obj in [('paired.json',details),('summary.json',summary)]:
        (directory/fname).write_text(json.dumps(obj,sort_keys=True,indent=2)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);main(p.parse_args().directory)
