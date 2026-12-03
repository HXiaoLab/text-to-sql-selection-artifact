"""Reconstruct the registered native vote, cold stop and database-cluster intervals."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from bill import bill, qtil


def contrast(values, families):
    fs=sorted(set(families))
    stats={f:[x for x,g in zip(values,families,strict=True) if f==g] for f in fs}
    totals=[sum(stats[f]) for f in fs]
    sizes=[len(stats[f]) for f in fs]
    def estimate(ids):
        return 100*sum(totals[j] for j in ids)/sum(sizes[j] for j in ids)
    center=estimate(range(len(fs)))
    if len(set(totals))==1 and len(set(sizes))==1:
        interval=[center,center]
    else:
        rnd=Random(61202);arr=[estimate(rnd.choices(range(len(fs)),k=len(fs))) for _ in range(20000)]
        interval=[qtil(arr,p) for p in (.025,.975)]
    loo=[estimate([k for k in range(len(fs)) if k!=j]) for j in range(len(fs))]
    return dict(per100=center,interval=interval,family_totals=totals,loo_range=[min(loo),max(loo)],
                positive=sum(v>0 for v in values),negative=sum(v<0 for v in values))


def run(recorded, source):
    load=lambda n:json.loads((recorded/n).read_bytes())
    qs=load('execution.json');gs=load('generation-seal.json');dbs=load('materialized.json')
    split=json.loads((source/'split.json').read_bytes())['selected']
    expected=[(q['i'],j) for j,f in enumerate(split) for q in f['questions']]
    assert len(expected)==len(qs)==len(gs)==48 and len({k for k,_ in expected})==48
    families=[q['cluster'] for q in qs]
    assert Counter(families)=={j:3 for j in range(16)}
    assert [(q['question'],q['cluster']) for q in qs]==expected
    assert [(g['id'],g['cluster']) for g in gs]==expected
    assert [(f['db'],len(f['tables'])) for f in split]==[(r['db'],r['tables']) for r in dbs]
    assert sum(r['rows'] for r in dbs)==315
    fk=load('db-check.json')
    assert len(fk)==len(dbs) and all(r['integrity_ok'] and r['actual_table_count']==d['tables'] for r,d in zip(fk,dbs,strict=True))
    hints=sum(r['fk_hints'] for r in fk);resolved_hints=sum(r['both_columns_resolve'] for r in fk)

    n=Counter();distribution=defaultdict(Counter);paths={};stats={}
    for q,g in zip(qs,gs,strict=True):
        raw=list(dict.fromkeys(g['sql_sha']));blank=sha256(b'').hexdigest();assert q['slots']==[raw.index(i) for i in g['sql_sha']]
        assert len(q['status'])==len(raw) and len(g['lengths'])==len(g['ended'])==len(g['sql_sha'])==8
        assert q['blank']==[i for i,x in enumerate(raw) if x==blank]
        valid=[i for i in range(len(raw)) if q['status'][i]=='ok' and q['width'][i]>0 and i not in q['blank']]
        unique_results=set(q['full'][i] for i in valid)
        weak=set(q['weak'][i] for i in valid)
        distribution['positive_width_distinct_sql'][len(valid)]+=1
        distribution['successful_full_classes'][len(unique_results)]+=1
        distribution['native_competing_positive_width_classes'][len(weak)]+=1
        n['draws']+=8;n['terminal_token_missing_slots']+=sum(not x for x in g['ended'])
        n['cap_and_empty_extraction']+=sum(not stopped and i in q['blank'] for stopped,i in zip(g['ended'],q['slots'],strict=True))
        n['empty_extractions']+=sum(i in q['blank'] for i in q['slots'])
        n['all_failed_or_no_deliverable']+=not valid
        n['valid_distinct_sql_sharing_complete_result']+=len(unique_results)<len(valid)
        n['competing_positive_width_native']+=len(weak)>1
        n['multiple_slot_frequencies']+=len(set(Counter(q['slots']).values()))>1
        n['shared_lexical_saves_distinct_key']+=len(set(q['lexical']))<len(raw)
        n['dynamic_guard']+=q['dynamic']
        n['input_tokens_per_prompt']+=g['token_count'];n['output_tokens']+=sum(g['lengths'])
    for key in ('literal','lexical'):
        for mode in ('native','strict_attempt','strict_free_blanks'):
            scenarios={}
            for order in ('source','freq'):
                label='/'.join((key,mode,order));r=[bill(q,key,mode,order) for q in qs];paths[label]=r;scenarios[order]=r
                g=[len(z['G']['reads']) for z in r];t=[len(z['R']['reads']) for z in r]
                stats[label]=dict(G=sum(g),R=sum(t),text_minus_result=contrast([b-a for a,b in zip(g,t)],families),
                    different_delivered_sql=sum(z['G']['choice']!=z['R']['choice'] for z in r),no_positive_vote=sum(z['reference']<0 for z in r))
            for arm in ('G','R'):
                src=[z[arm]['reads'] for z in scenarios['source']];freq=[z[arm]['reads'] for z in scenarios['freq']]
                d=[len(b)-len(a) for a,b in zip(src,freq)]
                # A different next paid order counts only on an actually shared prefix.
                divergence=sum(any(i!=j for i,j in zip(a,b)) for a,b in zip(src,freq))
                stats['/'.join((key,mode,arm,'freq-source'))]=dict(delta=contrast(d,families),different_next_paid=divergence,any_different_paid_trace=sum(a!=b for a,b in zip(src,freq)),different_length=sum(a!=0 for a in d))
    independent=load('native-check.json')
    assert len(independent['rows'])==len(qs) and independent['reads']==sum(len(q['status']) for q in qs)
    differences=[]
    for pos,r in enumerate(independent['rows']):
        assert r['question']==qs[pos]['question']
        ok=r['status_width'] and r['pairwise_classes']
        ok=ok and paths['literal/native/source'][pos]['reference']==r['full_native_literal']
        ok=ok and paths['literal/strict_free_blanks/source'][pos]['reference']==r['full_positive_width_literal']
        if not ok:differences.append(r['question'])
    return paths,dict(independent_differences=differences,independent_reads=independent['reads'],n=48,families=16,tables=63,rows=315,fk_hints=hints,fk_both_columns_resolve=resolved_hints,counts=n,distribution={k:dict(sorted(v.items())) for k,v in distribution.items()},cells=stats)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('evidence',type=Path);p.add_argument('source',type=Path);a=p.parse_args()
    traces,summary=run(a.evidence,a.source)
    for n,o in [('paths.json',traces),('summary.json',summary)]: (a.evidence/n).write_text(json.dumps(o,sort_keys=True,indent=2)+'\n',encoding='utf8')
