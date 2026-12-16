"""Per-cell logical certificate and accounting audit from the earlier A100 run."""
import csv, json, random, statistics, zipfile, time, os, math, html

from collections import defaultdict, Counter

from pathlib import Path

from design import SIZES, MODES, expand, tasks, REF, N, hashes

from measure import completed, ARMS, trace, quantile, champions

from server import sha_file, outfile

from panel import digest, load_panel, smoke_panel, winner

def read(p):return json.loads(p.read_bytes())

def chosen(root):
    return root/read(root/'complete.json')['attempt']

def analyze(root,qs,mat,oracle,t,rate):
    r=completed(root); path=chosen(root)
    assert r['arm']==t['arm'] and r['offered_qps']==rate and r['width']==2 and r['max_active_questions']==8
    assert r['name']==t['name'] and r['cache'] and r['repeat']==t['round']+1
    assert read(path/'trace.json')['visits']==trace(qs,r['repeat'],rate)
    rows={};sent={};got={};charge=0
    indexes={p['id']:p for q in qs for p in q.pairs}
    for event in map(json.loads,(path/'events.jsonl').open()):
        tag=event['event']
        if tag in ('submitted','received'):
            pid,=event['pair_ids'];p=indexes[pid]
            if tag=='submitted':
                assert pid not in sent and event['prompt_sha256']==[p['prompt_sha256']]
                sent[pid]=event['time_ns']
            else:
                assert pid in sent and pid not in got and event['winners']==[p[event['labels'][0].lower()]]
                got[pid]=event['winners'][0]
        if tag=='delivered':
            assert event['question'] not in rows and 'delivered_sql' not in event
            rows[event['question']]=event
    assert len(sent)==len(got)==r['model_judgments'] and len(rows)==len(qs)
    for q in qs:
        x=rows[q.qid]; ps=q.pairs; idx={p['id']:i for i,p in enumerate(ps)}
        order=list(idx)
        if t['arm'].startswith('cross'):order.sort(key=lambda k:q.labels[indexes[k]['i']]==q.labels[indexes[k]['j']])
        paid=x['submitted'];seen=x['observed_before_delivery']
        assert set(idx)&set(sent)==set(order[:paid]) and len(set(idx)&set(sent))==paid
        assert paid-len(seen)==x['outstanding'] and len({z['pair'] for z in seen})==len(seen)
        if t['mode']=='dual':
            assert paid==len(seen) and paid%2==0
            assert all(set(order[i:i+2])=={z['pair'] for z in seen[i:i+2]} for i in range(0,paid,2))
        st=[0]*len(ps)
        def ready(opts,k):
            if t['arm']=='full':return k==len(ps)
            return len(opts)==1 or (t['arm'].endswith('G') and len({q.labels[i] for i in opts})==1)
        for k,z in enumerate(seen):
            if t['mode']=='single' or k%2==0:assert not ready(champions(len(q.texts),tuple(st)),k)
            i=idx[z['pair']];p=ps[i];w=z['winner']
            assert got[p['id']]==w and z['received_ns']<=x['delivery_ns']
            st[i]=1 if p['i']==w else -1
        opts=champions(len(q.texts),tuple(st))
        assert ready(opts,len(seen)) and list(opts)==x['possible'] and opts[0]==x['selected']
        assert x['sql_sha256']==digest(q.texts[opts[0]].encode())
        assert x['matrix_champion']==oracle[q.qid] and x['same_literal']==(opts[0]==oracle[q.qid])
        assert x['same_result']==(q.labels[opts[0]]==q.labels[oracle[q.qid]])
        assert abs((x['delivery_ns']-(x['planned_ns'] if rate else x['admitted_ns']))/1e6-x['latency_ms'])<1e-8
        charge+=paid
    assert charge==len(sent) and abs(statistics.mean(x['latency_ms'] for x in rows.values())-r['latency_ms_mean'])<1e-7
    assert r['contract_mismatches']==sum(not x['same_result' if t['arm'].endswith('G') else 'same_literal'] for x in rows.values())
    assert r['observed_judgment_drift']==sum(mat[k]['winner']!=w for k,w in got.items())
    assert r['paid_beyond_decision']==sum(x['outstanding'] for x in rows.values())
    assert r['matching_result']==sum(x['same_result'] for x in rows.values()) and r['matching_literal']==sum(x['same_literal'] for x in rows.values())
    return rows
