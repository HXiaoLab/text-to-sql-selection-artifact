"""Offline audit, paired uncertainty and redacted return archive."""
import csv, json, random, statistics, zipfile, time, os, math, html
from collections import defaultdict, Counter
from pathlib import Path
from design import SIZES, MODES, expand, tasks, REF, N, hashes
from measure import completed, ARMS, trace, quantile, champions
from server import sha_file, outfile
from panel import digest, load_panel, smoke_panel, winner

def read(p):return json.loads(p.read_bytes())
def csvout(p,rows):
    if not rows:return
    with p.with_suffix('.tmp').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    p.with_suffix('.tmp').replace(p)
def chosen(root):
    return root/read(root/'complete.json')['attempt']
def summary(root,deep=False):
    if not (root/'complete.json').exists():return None
    return completed(root) if deep else read(chosen(root)/'result.json')

def status(out,models=SIZES,reps=N):
    rows=[]
    for m in models:
        for c in tasks(m,reps):
            d=summary(out/m/'cells'/c['name'])
            if d:rows.append({**c,**d})
    csvout(out/'cells.csv', rows)
    total=len(models)*reps*10
    lines=[]
    for m in models:
        for mode in MODES:
            for arm in ARMS:
                v=[d for d in rows if d['model']==m and d['mode']==mode and d['arm']==arm]
                fields=[m+'B',{'single':'One','dual':'Both'}[mode],arm,str(len(v))+'/'+str(reps)]
                for k in ('latency_ms_mean','latency_ms_p95','question_rate_drained','model_judgments','contract_mismatches'):
                    fields.append(f'{statistics.mean(z[k] for z in v):.2f}' if v else '—')
                lines.append('<tr>'+''.join('<td>'+x+'</td>' for x in fields)+'</tr>')
    doc="""<!doctype html><html lang=en><meta charset=utf-8><meta http-equiv=refresh content=45>
    <title>Copeland verification</title><style>body{background:#faf8f4;color:#29233a;font:16px system-ui;max-width:980px;margin:40px auto}
    table{font-variant-numeric:tabular-nums;width:100%;border-collapse:collapse;background:white}
    th,td{padding:9px;text-align:right;border-bottom:1px solid #ded7cf}tr:nth-child(5n){border-bottom:2px solid #59406c}
    th{background:#402b4e;color:white}progress{width:100%;accent-color:#884670}p{color:#60485e}</style>
    <h1>A100 · Selector verification</h1>"""
    doc+=f'<h2>{len(rows)} / {total} blocks</h2><progress value="{len(rows)}" max="{total}"></progress>'
    doc+='<p>Values are means over completed blocks. Disagreement with the frozen judgments does not imply a certificate violation. See paired.csv for paired results from complete rounds.</p>'
    doc+='<table><tr>'+''.join('<th>'+x+'</th>' for x in ['Model','Prompt orders','Policy','Progress','Mean ms','P95 ms','QPS','Calls','Disagreements'])+'</tr>'+''.join(lines)+'</table></html>'
    (out/'progress.html').write_text(doc,encoding='utf8')
    return rows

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

def paired(records):
    rows=[];raw=[]
    for (m,mode),blocks in records.items():
        runs=[s for s,v in blocks.items() if set(v)==set(ARMS)]
        if not runs:continue
        for a,b in [('source-R','source-G'),('cross-R','cross-G'),('source-G','cross-G'),('source-R','cross-R'),('full','cross-G'),('full','source-R')]:
            dl=[];dr=[];dg=[];bydb=defaultdict(list); counts=[];mismatch=[]
            for rep in runs:
                x=blocks[rep]; qids=sorted(x[a])
                d=[x[a][q]['latency_ms']-x[b][q]['latency_ms'] for q in qids]
                z=[statistics.mean(x[u][q]['latency_ms'] for q in qids) for u in (a,b)]
                saved=sum(x[a][q]['submitted']-x[b][q]['submitted'] for q in qids)
                for q,v in zip(qids,d):bydb[x[a][q]['db']].append(v)
                dl.append(statistics.mean(d));dr.append(z[0]);dg.append(z[1]);counts.append(saved)
                raw.append(dict(model=m,mode=mode,rep=rep,A=a,B=b,A_ms=z[0],B_ms=z[1],A_minus_B_ms=dl[-1],saving_pct_A=100*dl[-1]/z[0],calls_A_minus_B=saved))
            def ci(data):
                flat=[(sum(d),len(d)) for d in data]
                rng=random.Random(20261211)
                draws=[]
                for _ in range(10000):
                    picked=rng.choices(flat,k=len(flat))
                    draws.append(sum(x for x,n in picked)/sum(n for x,n in picked))
                return [quantile(draws,p) for p in (.025,.975)]
            rc=ci([[v] for v in dl]) if len(dl)>1 else ['',''];dc=ci(list(bydb.values()))
            rows.append(dict(model=m,mode=mode,A=a,B=b,complete_rounds=len(runs),mean_A_ms=statistics.mean(dr),mean_B_ms=statistics.mean(dg),
                sd_A_ms=statistics.stdev(dr) if len(dr)>1 else '',sd_B_ms=statistics.stdev(dg) if len(dg)>1 else '',
                mean_A_minus_B_ms=statistics.mean(dl),sd_diff_ms=statistics.stdev(dl) if len(dl)>1 else '',
                min_diff_ms=min(dl),max_diff_ms=max(dl),B_faster_rounds=sum(d>0 for d in dl),
                saving_pct_A=100*sum(dl)/sum(dr),mean_calls_saved=statistics.mean(counts),round_lo=rc[0],round_hi=rc[1],db_lo=dc[0],db_hi=dc[1]))
    return rows,raw

def audit(out,models=SIZES,reps=N,small=False):
    panel=load_panel()
    if small:panel=smoke_panel(panel)
    status(out,models,reps); obs=defaultdict(lambda:defaultdict(dict));n=0;parity=[]
    for m in models:
        if not (out/m/'cells').exists():continue
        modes={mode:expand(panel,m,mode) for mode in MODES}
        for t in tasks(m,reps):
            mode=t['mode'];d=out/m/'cells'/t['name']
            if not (d/'complete.json').is_file():continue
            rate=read(out/m/'rates.json')[mode]
            if not small:
                assert rate==REF[m]['offered'] if mode=='single' else rate==.9*completed(out/m/'cells'/'dual-calibration')['question_rate_drained']
            x=analyze(d,*modes[mode],t,rate)
            obs[m,mode][t['round']][t['arm']]=x;n+=1
        for mode in MODES:
            for rep,part in obs[m,mode].items():
                if len(part)!=5:continue
                for arm,x in part.items():
                    if arm=='full':continue
                    text=result=0
                    for q in panel:
                        i=x[q.qid]['selected'];j=part['full'][q.qid]['selected']
                        text+=i!=j;result+=q.labels[i]!=q.labels[j]
                    parity.append(dict(model=m,mode=mode,rep=rep,arm=arm,vs_live_full_text=text,vs_live_full_result=result,n=len(panel)))
    table,raw=paired(obs)
    for name,rows in [('paired',table),('rounds',raw),('live-full',parity)]:csvout(out/(name+'.csv'),rows)
    state=dict(checked=n,expected=len(models)*reps*10,complete=n==len(models)*reps*10,manifest=hashes())
    outfile(out/'audit.json',state)
    print(f"Self-check passed for {n}/{state['expected']} measurement blocks.",flush=True)
    return state

def archive(out):
    dest=out/'return.zip';tmp=out/'.partial.zip'; inventory=[]
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for p in sorted(out.rglob('*')):
            if not p.is_file() or p.is_symlink():continue
            rel=p.relative_to(out)
            if p.name=='events.jsonl':
                c=Counter()
                with p.open() as f:
                    for line in f:
                        try:c[json.loads(line)['event']]+=1
                        except json.JSONDecodeError:pass
                inventory.append(dict(record=rel.as_posix(),paid_submissions=c['submitted'],returns=c['received'],closed=bool((p.parent/'result.json').exists())))
            if rel.parts[0]=='grade':
                if len(rel.parts)==2 and p.name in ('identity.json','summary.json','check.json') or (len(rel.parts)==3 and rel.parts[1]=='questions' and p.stem.startswith('q') and p.stem[1:].isdigit() and p.suffix=='.json'):
                    z.write(p,rel.as_posix())
                continue
            if p.name in {'plan.json' ,'audit.json','identity.json','rates.json','cells.csv','progress.html','paired.csv','rounds.csv','live-full.csv','physical.json'} or (
              'cells' in rel.parts and p.name in {'complete.json','result.json','events.jsonl','trace.json'} and
              (p.name=='complete.json' or ((p.parent.parent/'complete.json').exists() and chosen(p.parent.parent)==p.parent))):
                z.write(p,rel.as_posix())
        z.writestr('attempts.json',json.dumps(inventory,sort_keys=True))
        z.writestr('return-status.json',json.dumps(dict(
            grade_questions=len(list((out/'grade'/'questions').glob('q*.json'))),
            grade_complete=(out/'grade'/'summary.json').exists(),
            paired_cells=sum(1 for _ in out.glob('*/cells/*-r*/complete.json')),
            profile=('smoke' if (out/'plan.json').exists() and read(out/'plan.json').get('small') else 'full'))))
        z.writestr('SHA256SUMS.json',(Path(__file__).parent/'SHA256SUMS.json').read_bytes())
    with zipfile.ZipFile(tmp) as z:assert z.testzip() is None
    tmp.replace(dest);print(f'Output archive · {dest}, {dest.stat().st_size/1e6:.1f} MB',flush=True)
