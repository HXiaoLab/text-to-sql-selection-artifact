"""Check every observed physical purchase, all three service arms, timings, and selection."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
from itertools import permutations
import json
from math import floor
from pathlib import Path
import random
from statistics import fmean

from sample import sample
from scoring import f32, shared
from source.watch import beats, segment

HERE = Path(__file__).resolve().parent
ARMS = ('Full','G','R')
PAIRS = [('Full','G'),('Full','R'),('R','G')]


def pct(x,p):
    xs=sorted(x)
    a=(len(xs)-1)*p
    k=floor(a)
    return xs[k]+(xs[min(k+1,len(xs)-1)]-xs[k])*(a-k)


def summarize(qs):
    index=defaultdict(list)
    for q in qs:
        index[q['db']].append(q)
    report={}
    for a,b in PAIRS:
        col=f'{a}_minus_{b}'
        delta=[q[a+'_ms']-q[b+'_ms'] for q in qs]
        blocks=[(sum(q[a+'_ms']-q[b+'_ms'] for q in rs),len(rs)) for _,rs in sorted(index.items())]
        rng=random.Random(20261202)
        draws=[]
        for _ in range(10000):
            rep=rng.choices(blocks,k=len(blocks))
            draws.append(sum(m for m,n in rep)/sum(n for m,n in rep))
        report[col]={'mean_ms':fmean(delta),'paired_cluster95_ms':[pct(draws,.025),pct(draws,.975)],
                     'median_ms':pct(delta,.5),'p95_ms':pct(delta,.95),'n_positive':sum(v>0 for v in delta),
                     'excess_forwards_both_repeats':sum(2*(q[a]-q[b]) for q in qs)}
    return report


def analyze(folder):
    roster=sample()
    assert roster==json.loads((HERE/'panel.json').read_text())
    prev=json.loads((HERE/'source/historical/lever-manifest.json').read_text())
    with gzip.open(HERE/'source/historical/lever-tape.jsonl.gz','rt') as f:
        history={q['id']:q for line in f if (q:=json.loads(line))}
    cache_changes=[]
    groups=defaultdict(list)
    for line in (folder/'services.jsonl').read_text().splitlines():
        r=json.loads(line)
        groups[r['id'],r['attempt']].append(r)
    power=json.loads((folder/'power.json').read_text())
    hb=beats(folder/'heartbeat.csv')
    env=json.loads((folder/'environment.json').read_text())
    assert '5080' in env['device'] and env['float_dtype']=='torch.float32'
    assert env['deterministic'] and not any(env[k] for k in ['cuda_autocast','cuda_matmul_tf32','cudnn_tf32'])
    bounds={(b['id'],b['attempt']):b for b in power['blocks']}
    assert set(groups)==set(bounds) and set(i for i,a in groups)==set(q['id'] for q in roster)
    qs,firsts=[],[]
    nums=Counter()
    status=Counter()
    noise=defaultdict(list)
    for pos,q in enumerate(roster):
        i=q['id']
        accepted=False
        attempts=sorted(a for key,a in groups if key==i)
        assert attempts==list(range(len(attempts))) and 1<=len(attempts)<=3
        for a in attempts:
            rd=groups[i,a]
            assert all(r['db']==q['db'] for r in rd)
            ref,*services=rd
            assert ref['kind']=='reference'
            h=ref['header']
            keys=[r['input'] for r in h]
            texts=[r['sql'] for r in h]
            outputs=[tuple(r['output']) for r in h]
            priors=[r['prior'] for r in h]
            vals=ref['logp']
            rank=sorted(range(len(h)),key=lambda j:-f32(priors[j]+vals[j]))
            assert rank==ref['ranking'] and rank[0]==ref['target']
            fulltrace=list({k:keys.index(k) for k in keys}.values())
            assert ref['V']==len(fulltrace)==len(ref['forward_ms'])
            assert all(vals[j]==vals[keys.index(k)] for j,k in enumerate(keys))
            schedule=list(permutations(ARMS))[pos%6]
            assert [r['arm'] for r in services]==list(schedule+schedule[::-1])
            lim=bounds[i,a]
            flags,gap=segment(hb,lim['begin'],lim['end'],power['windows']['events'])
            assert flags==lim['flags'] and (gap==lim['max_gap_s'] or gap is not None and abs(gap-lim['max_gap_s'])<1e-7)
            arm_rows=defaultdict(list)
            for j,r in enumerate(services):
                arm=r['arm']
                assert r['position']==j and r['kind']=='service' and r['X']==0
                assert lim['begin'][1]<=r['begin'][1]<=r['end'][1]<=lim['end'][1]
                assert r['ms']==(r['end'][1]-r['begin'][1])/1e6
                sel,trace=(rank[0],fulltrace) if arm=='Full' else shared(texts,outputs,priors,keys,vals.__getitem__,arm)
                assert (sel,trace)==(r['selected'],r['trace'])
                assert len(trace)==len(set(keys[k] for k in trace))==r['V']==len(r['forward_ms'])
                assert r['logp']==[vals[k] for k in trace] and r['delivered_sha']==texts[sel]
                assert r['same_literal']==(texts[sel]==texts[rank[0]])
                assert r['same_literal'] or arm=='G' and outputs[sel]==outputs[rank[0]]
                arm_rows[arm].append(r)
            row={'id':i,'db':q['db'],'attempt':a,'reference_ms':ref['ms'],'reference_V':ref['V'],
                 'slots':len(h),'same_GR_path':arm_rows['G'][0]['trace']==arm_rows['R'][0]['trace'],
                 'different_G_literal':not arm_rows['G'][0]['same_literal']}
            for arm,arr in arm_rows.items():
                assert len(arr)==2 and arr[0]['trace']==arr[1]['trace']
                row[arm]=arr[0]['V']
                row[arm+'_ms']=fmean(x['ms'] for x in arr)
            if a==0:firsts.append(row)
            assert not accepted
            if flags:continue
            accepted=True
            qs.append(row)
            old=history[i]
            old_outputs=[('raw',slot['sha']) if slot['status']!='ok' or slot['volatile'] or slot['unordered_limit']
                         else ('ok',slot['ord']) for slot in old['slots']]
            assert len(old_outputs)==len(outputs) and [z['sha'] for z in old['slots']]==texts
            nums['historical_winner_agreement']+=old['old_single']==rank[0]
            old_replay={}
            for arm in ('G','R'):
                selected,paid=shared(texts,old_outputs,priors,keys,vals.__getitem__,arm)
                old_replay[arm]={'selected':selected,'trace':paid}
                nums['historical_cache_path_or_slot_changes']+=(selected!=arm_rows[arm][0]['selected'] or paid!=arm_rows[arm][0]['trace'])
            for slot, (a_key,b_key) in enumerate(zip(old_outputs,outputs,strict=True)):
                assert (a_key==b_key)==h[slot]['historical_output_equal']
                if a_key!=b_key:
                    z=old['slots'][slot]
                    cache_changes.append(dict(id=i,db=q['db'],slot=slot,sql=texts[slot],prior_status=z['status'],
                                              prior_rows=z.get('nrows'),prior_width=z.get('arity'),current_status=h[slot]['status'],
                                              current_rows=h[slot]['rows'],current_class=b_key[0],prior_winner=old['old_single'],
                                              current_winner=rank[0],current_rank=rank.index(slot)+1,
                                              original_cache_replay=old_replay,measured={k:{'selected':v[0]['selected'],'trace':v[0]['trace']} for k,v in arm_rows.items()}))
            for arm,arr in arm_rows.items():
                noise[arm].append(abs(arr[0]['ms']-arr[1]['ms']))
            status.update(r['status'] for r in h)
            nums['historical_output_changes']+=sum(not r['historical_output_equal'] for r in h)
            nums['setup_sql_ms']+=ref['sql_cache_ms']
            nums['setup_tokenization_ms']+=ref['prepare_ms']
    assert qs
    summaries={db:{'questions':len(sub),
                   **{f'{a}_minus_{b}_ms':fmean(q[a+'_ms']-q[b+'_ms'] for q in sub) for a,b in PAIRS},
                   **{a+'_V':2*sum(q[a] for q in sub) for a in ARMS}}
               for db in sorted(prev['db_images']) if (sub:=[q for q in qs if q['db']==db])}
    return {'enrollment':{db:sum(q['db']==db for q in roster) for db in sorted(prev['db_images'])},
            'usable':len(qs),'timed_services':len(qs)*6,'archived_services':len(groups)*6,
            'historical_cache_changes':cache_changes,'sources':dict(status),'setup':dict(nums),'reference_V':sum(q['reference_V'] for q in qs),
            'reference_ms':sum(q['reference_ms'] for q in qs),'slots':sum(q['slots'] for q in qs),
            'arms':{a:{'V':2*sum(q[a] for q in qs),'mean_ms':fmean(q[a+'_ms'] for q in qs),
                       'repeat_abs_median_ms':pct(noise[a],.5),'repeat_abs_p95_ms':pct(noise[a],.95)} for a in ARMS},
            'contrasts':summarize(qs),'first_block_contrasts':summarize(firsts) if len(groups)>len(qs) else None,
            'different_G_literal':sum(q['different_G_literal'] for q in qs),
            'different_GR_path':sum(not q['same_GR_path'] for q in qs),'questions':qs,'per_database':summaries,
            'flagged_blocks':sum(bool(l['flags']) for l in bounds.values()),
            'windows_event_query_available':power['windows']['available'],'power_events':power['windows']['events'],
            'heartbeat_samples':len(hb),'max_bracketing_gap_s':max(l['max_gap_s'] for l in bounds.values() if l['max_gap_s'] is not None),
            'run_utc_ns':[power['start'][0],power['end'][0]],'environment':env}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path)
    opts=p.parse_args()
    opts.output.mkdir(parents=True,exist_ok=True)
    if any(opts.output.iterdir()):p.error('choose an empty output directory')
    for line in (HERE/'SHA256SUMS').read_text().splitlines():
        sha,name=line.split('  ',1)
        assert hashlib.sha256((HERE/name).read_bytes()).hexdigest()==sha
    report=analyze(HERE/'recorded')
    archived=json.loads((HERE/'recorded/report.json').read_text())
    # Hardware-independent integer/path decisions are exact. Permit tiny libm variance for statistics.
    def same(a,b):
        if isinstance(b,dict):return isinstance(a,dict) and set(a)==set(b) and all(same(a[k],v) for k,v in b.items())
        if isinstance(b,list):return isinstance(a,list) and len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
        if isinstance(b,float):return abs(a-b)<=1e-9+abs(b)*1e-12
        return a==b
    assert same(report,archived)
    (opts.output/'report.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')

if __name__=='__main__':main()
