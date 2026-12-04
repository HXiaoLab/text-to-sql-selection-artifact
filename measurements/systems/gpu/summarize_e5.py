"""Recompute stage decomposition from request-linked generation and selection records."""
import argparse, json, math, statistics, struct
from collections import Counter
from pathlib import Path

def mean(v):
    return sum(v)/len(v)

def percentile(values, p):
    data=sorted(values)
    rank=(len(data)-1)*p
    high=math.ceil(rank)
    low=math.floor(rank)
    return data[low]+(rank-low)*(data[high]-data[low])

def distribution(values):
    return dict(mean=mean(values), p50=percentile(values,.5),p95=percentile(values,.95),p99=percentile(values,.99))

def decompose(records):
    keys=('total','generation','execution','verification','orchestration')
    result={'n':len(records),'mean':{k:mean([r[k] for r in records])/1e6 for k in keys}}
    ordered=sorted(records,key=lambda r:(r['total'],r['id']))
    for p in (.5,.95,.99):
        ix=(len(ordered)-1)*p
        a,b=ordered[math.floor(ix)],ordered[math.ceil(ix)]
        result['p'+str(round(100*p))] = {
            k:(a[k]+(ix-math.floor(ix))*(b[k]-a[k]))/1e6 for k in keys
        }|{'qid_lower':a['id'],'qid_upper':b['id']}
    for row in (result[k] for k in ('mean','p50','p95','p99')):
        assert math.isclose(sum(row[k] for k in keys[1:]),row['total'],rel_tol=1e-10)
    return result

def f32(x):
    return struct.unpack('f',struct.pack('f',x))[0]

def describe(data):
    bykey={(r['id'],r['N']):r for r in data}
    assert len(bykey)==112 and sum(n==5 for _,n in bykey)==100
    totals={}
    for n in (5,20):
        rows=[r for r in data if r['N']==n]
        times=[]; terms=Counter(); reroutes={}; agreement=Counter(); output_tokens=0; prompt_tokens=0; scored_tokens=0;cached_calls=0;cached_tokens=0
        for row in rows:
            q=row['id']; calls=row['calls']
            assert len(calls)==n and [c['slot'] for c in calls]==list(range(n))
            if n==20:
                assert calls[:5]==bykey[q,5]['calls'] and n==len(calls)
            for c in (calls if n==5 else calls[5:]):
                terms[c['finish']]+=1
                output_tokens+=c['n_out'];prompt_tokens+=c['n_in'];scored_tokens+=c['scored_tokens']
                hits=c['timings'].get('cache_n',0);cached_calls+=hits>0;cached_tokens+=hits
            for b in (1,4):
                expected=row['refs'][str(b)]
                winner=max(range(n),key=lambda j:(f32(f32(calls[j]['prior'] if row['priors_available'] else 0)+expected['scores'][j]),-j))
                assert winner==expected['winner']
            services=row['services']; assert len({(s['arm'],s['B']) for s in services})==8
            for s in services:
                assert s['agreement'] and (s['arm']!='R' or s['exact'])
                assert len(s['native_batch_scores'])==s['launches']
                assert sum(len(z['scores']) for z in s['native_batch_scores'])==s['forwards']
                for launch in s['native_batch_scores']:
                    assert launch['scores']==[row['refs'][str(s['B'])]['scores'][j] for j in launch['inputs']]
                ref=row['refs'][str(s['B'])]['winner']
                assert s['exact']==(calls[s['slot']]['literal']==calls[ref]['literal'])
                agreement[s['B'],s['arm']]+=s['exact']
                residual=s['select_ns']-s['verifier_ns']-s['acquisition_ns']
                assert residual>=0
                item={'id':q,'generation':row['gen_ns'],'execution':row['preview_exec_ns']+s['acquisition_ns'],'verification':s['verifier_ns']}
                item['total']=row['gen_ns']+row['preview_ns']+s['select_ns']
                item['orchestration']=item['total']-sum(item[k] for k in ('generation','execution','verification'))
                assert item['orchestration']>=0
                reroutes.setdefault((s['B'],s['arm']),[]).append((item,s))
                if (s['arm'],s['B'])==(row['inline'],row['inline_B']):
                    residual2=row['total_inline_ns']-item['total']
                    assert residual2>=0
                    times.append(item|{'total':row['total_inline_ns'],'orchestration':item['orchestration']+residual2})
        result={'questions':len(rows),'databases':len(set(r['db'] for r in rows)),'continuous':decompose(times),
                'generation_only_ms':distribution([r['gen_ns']/1e6 for r in rows]),
                'unique_preview_exec':sum(r['preview_count'] for r in rows),
                'failed_distinct_preview_exec':sum(r['preview_failure'] for r in rows),
                'questions_with_complete_token_priors':sum(r['priors_available'] for r in rows),
                'all_identical_text_questions':sum(r['preview_count']==1 for r in rows),'generator_prefix_cache_hit_calls':cached_calls,'generator_prefix_tokens_reused':cached_tokens,'finish_new_draws':dict(terms),'new_completion_tokens':output_tokens,'reported_chosen_token_logprobs':scored_tokens,'new_prompt_tokens_including_shared_prefix':prompt_tokens,'generated_tokens_per_wall_second':output_tokens*1e9/sum(r['gen_ns'] for r in rows),'selector_scenarios':{}}
        for key,group in sorted(reroutes.items()):
            records=[item for item,s in group];serv=[s for item,s in group]
            result['selector_scenarios'][str(key[0])+':'+key[1]]=dict(
                  paid_candidate_scores=sum(s['forwards'] for s in serv),
                  paid_executions=sum(s['sql'] for s in serv),
                  exact_sql_equal=agreement[key],
                  matched_stage_serial_composition_ms=decompose(records),
                  generation_and_native_preview_cached_service_ms=distribution([s['select_ns']/1e6 for s in serv]))
        cross=[]
        for r in rows:
            one=r['refs']['1'];four=r['refs']['4']
            cross.append(dict(scores=sum(a!=b for a,b in zip(one['scores'],four['scores'])),
                literal=r['calls'][one['winner']]['literal']!=r['calls'][four['winner']]['literal']))
        result['batch_1_vs_4_native']=dict(changed_slots=sum(x['scores'] for x in cross),
                                            changed_winner_texts=sum(x['literal'] for x in cross))
        if n==20:
            reconstructed=[]
            for item in times:
                first_five=bykey[item['id'],5]['gen_ns']
                reconstructed.append(item|{'generation':item['generation']+first_five,'total':item['total']+first_five})
            result['complete_20_draw_matched_composition_ms']=decompose(reconstructed)
            result['total_20_completed_tokens']=sum(c['n_out'] for r in rows for c in r['calls'])
        totals[str(n)]=result
    return totals

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('ledger',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    rows=list(map(json.loads,a.ledger.read_text().splitlines()))
    a.output.write_text(json.dumps(describe(rows),indent=2,sort_keys=True)+'\n')
