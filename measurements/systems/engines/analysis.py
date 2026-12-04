"""Offline validation and held-out engine pricing, using only numeric and hashed ledgers."""
import argparse,collections,csv,gzip,itertools,json,math
from pathlib import Path
import numpy as np
ARMS=('R','S','U')
def read(p):return json.loads(gzip.decompress(p.read_bytes()) if p.name.endswith('.gz') else p.read_bytes())
def stats(v):
    a=np.asarray(v,dtype=float)
    return dict(n=len(a),mean=float(np.mean(a)),p50=float(np.quantile(a,.5)),p95=float(np.quantile(a,.95)),p99=float(np.quantile(a,.99)))
def unique(c):return {k:v for k,v in c.items() if k in ['status','arity','rows','ordered']}
def store(path,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r));path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def boot(x,db,seed=20261204):
    x=np.asarray(x); groups=sorted(set(db));db=np.asarray(db);rng=np.random.default_rng(seed)
    draws=rng.integers(len(groups),size=(10000,len(groups)));s=np.array([sum(x[db==g]) for g in groups]);n=np.array([sum(db==g) for g in groups])
    return list(map(float,np.quantile(s[draws].sum(axis=1)/n[draws].sum(axis=1),[.025,.975])))
def main():
    p=argparse.ArgumentParser()
    for n in ['records','reference','dest']:p.add_argument(n,type=Path)
    a=p.parse_args();a.dest.mkdir(exist_ok=True)
    x=read(a.records/'features.json');gold={q['id']:q for q in read(a.reference)}
    scored=read(a.records/'exhaustive-scores.json');cells=[];pair=[];op=[];cohort=[];pred=[];pred_summary=[];ref_audit=[];query=[];anchors=[]
    inverse={}
    for key in sorted(a.records.glob('service-*-0.json.gz')):
        _,kind,scale,_=key.stem.split('-'); label=dict(engine=kind,revision=int(scale))
        ref=[{q['id']:q for q in read(a.records/f'reference-{kind}-{scale}-{rep}.json.gz')} for rep in (0,1)]
        base=[{q['id']:q for q in read(a.records/f'reference-{kind}-1-{rep}.json.gz')} for rep in (0,1)]
        history=[read(a.records/f'service-{kind}-{scale}-{rep}.json.gz') for rep in (0,1)]
        pool=collections.defaultdict(dict); per_arm=collections.defaultdict(list); checks=collections.Counter()
        for qid,q in ref[0].items():
            slots=gold[qid]['slots']; by={s['literal']:s for s in slots}
            j=int(scored['slots'][str(qid)]);winner=slots[j];actual=q['outputs'][winner['literal']];old=by[winner['literal']]
            same=lambda c1,c2: c1['status']==c2['status']=='ok' and unique(c1)==unique(c2)
            checks.update(dict(questions=1,sqlite_winner_slot_changed=int(j!=gold[qid]['winner']),sqlite_winner_literal_changed=int(winner['literal']!=slots[gold[qid]['winner']]['literal']),winner_native_ok=int(actual['status']=='ok'),winner_source_sqlite_ok=int(old['status']=='ok'),
                               winner_ordered_typed_match=int(same(actual,old)),winner_native_repeat_unchanged=int(unique(actual)==unique(ref[1][qid]['outputs'][winner['literal']]))))
            for lit,v in q['outputs'].items():
                o=by[lit];v1=ref[1][qid]['outputs'][lit];bo=base[0][qid]['outputs'][lit]
                checks.update(dict(distinct_request_literals=1,native_ok=int(v['status']=='ok'),sqlite_ok=int(o['status']=='ok'),
                                   both_ok=int(o['status']==v['status']=='ok'),native_to_sqlite_full_match=int(same(v,o)),base_to_scaled_full_match=int(same(v,bo)),both_scale_ok=int(v['status']==bo['status']=='ok'),
                                   capture_status_flips=int(v['status']!=v1['status']),native_repeat_unstable=int(unique(v)!=unique(v1))))
        ref_audit.append({**label,**checks});checks=collections.Counter()
        for rep,qq in enumerate(history):
            for r in qq:
                qid=r['id'];arm=r['arm'];q=gold[qid];slots=q['slots'];winner=int(scored['slots'][str(qid)])
                sw=slots[winner]['literal']; delivered=slots[r['slot']]['literal'];rr=ref[rep][qid]['outputs'];vg=rr[sw];vd=rr[delivered]
                ex=sw==delivered;g=ex or (unique(vg)==unique(vd) and vg['status']=='ok')
                guarded=ex or (g and vd.get('rows',2)<=1 and unique(ref[1-rep][qid]['outputs'][delivered])==unique(vd) and unique(ref[1-rep][qid]['outputs'][sw])==unique(vg))
                checks.update(dict(fresh_score_calls=len(r['scores']),timed_deliveries=1,exact=ex,result=g,guarded_if_same_choice=guarded,
                                   r_exact_fail=int(arm=='R' and not ex),result_fail=int(not g),capture_drift=0))
                for s in r['scores']:
                    if abs(s['logp']-scored['scores'][s['token']])>1e-5:checks['score_score_drift_gt_1e-5']+=1
                reads=[c for c in r['reads'] if c['executed']]
                mismatches=sum(unique(c)!=unique(rr[c['literal']]) for c in reads)
                checks['capture_drift']+=mismatches
                wf=sum(s['ns'] for s in r['scores'])/1e6; gpu=sum(s['device_ns'] for s in r['scores'])/1e6;rq=sum(c['ns'] for c in r['reads'])/1e6
                rec=dict(id=qid,db=q['db'],arm=arm,rep=rep,latency=r['ns']/1e6,score_count=len(r['scores']),read_count=len(reads),
                         score_wall=wf,device_wall=gpu,acq_wall=rq,other=r['ns']/1e6-wf-rq,certified=g,exact=ex,guarded_if_same_choice=guarded,mismatches=mismatches)
                assert rec['other']>=-.00001
                for c in reads:
                    if arm=='U':op.append({**label,'rep':rep,'id':qid,'db':q['db'],'status':c['status'],'ms':(c['sql_ns']+c['hash_ns'])/1e6,'sql_ms':c['sql_ns']/1e6,'hash_ms':c['hash_ns']/1e6})
                pool[qid].setdefault(arm,[]).append(rec);per_arm[arm].append(rec);query.append({**label,**rec})
        cohort.append({**label,**checks})
        ids=sorted(pool);d=[gold[q]['db'] for q in ids];names=sorted(set(d))
        # Question-level costs define the target estimand; each of two passes has equal weight.
        means={q:{arm:{k:np.mean([r[k] for r in pool[q][arm]]) for k in ['latency','score_count','read_count','score_wall','acq_wall','other','device_wall']} for arm in ARMS} for q in ids}
        for arm,rr in per_arm.items():
            cells.append({**label,'arm':arm,**stats([v['latency'] for v in rr]),'avg_reads':np.mean([v['read_count'] for v in rr]),'avg_scores':np.mean([v['score_count'] for v in rr]),'mean_gpu_ms':np.mean([v['device_wall'] for v in rr]),'mean_rpc_with_gpu_ms':np.mean([v['score_wall'] for v in rr]),'mean_db_ms':np.mean([v['acq_wall'] for v in rr]),'mean_other_ms':np.mean([v['other'] for v in rr])})
        for ar,br in itertools.combinations(ARMS,2):
            v=[means[q][ar]['latency']-means[q][br]['latency'] for q in ids];l,h=boot(v,d);pair.append({**label,'contrast':ar+'-'+br,'mean_ms':np.mean(v),'lo95':l,'hi95':h})
        pp=[]
        for i,q in enumerate(ids):
            train=[j for j in ids if gold[j]['db']!=gold[q]['db']]
            distances=lambda j:sum((a-b)**2 for a,b in zip(x[str(q)],x[str(j)]))
            nn=sorted(train,key=lambda j:(distances(j),j))[:12]
            cx=sum(means[j]['U']['acq_wall'] for j in nn)/max(1,sum(means[j]['U']['read_count'] for j in nn))
            cv=sum(means[j]['R']['score_wall'] for j in nn)/max(1,sum(means[j]['R']['score_count'] for j in nn))
            baseline=min(ARMS,key=lambda t:np.mean([means[j][t]['latency'] for j in train]))
            predicted={arm:np.mean([means[j][arm]['read_count']*cx+means[j][arm]['score_count']*cv+means[j]['R']['other'] for j in nn]) for arm in ARMS}
            choice=min(ARMS,key=predicted.get);actual=min(ARMS,key=lambda t:means[q][t]['latency'])
            rr={**label,'id':q,'db':d[i],'chosen':choice,'fixed':baseline,'actual':actual,'correct':int(choice==actual),'fixed_correct':int(baseline==actual),
                'cx_hat':cx,'cv_hat':cv,'regret_ms':means[q][choice]['latency']-means[q][actual]['latency'],'fixed_regret_ms':means[q][baseline]['latency']-means[q][actual]['latency'],
                **{'pred_'+k:v for k,v in predicted.items()},**{'real_'+arm:means[q][arm]['latency'] for arm in ARMS}}
            pp.append(rr);pred.append(rr)
        regrets=[v['regret_ms']-v['fixed_regret_ms'] for v in pp];l,h=boot(regrets,d)
        pred_summary.append({**label,'questions':len(ids),'databases':len(names),'top1':sum(v['correct'] for v in pp),'fixed_top1':sum(v['fixed_correct'] for v in pp),
                             'mean_regret_ms':np.mean([v['regret_ms'] for v in pp]),'fixed_regret_ms':np.mean([v['fixed_regret_ms'] for v in pp]),'vs_fixed_ms':np.mean(regrets),'lo95':l,'hi95':h,
                             'predicted_batch_winner':min(ARMS,key=lambda arm:sum(v['pred_'+arm] for v in pp)),'live_batch_winner':min(ARMS,key=lambda arm:sum(v['real_'+arm] for v in pp))})
        u=per_arm['U'];r=per_arm['R']
        anchors.append({**label,'cx_ms':sum(v['acq_wall'] for v in u)/sum(v['read_count'] for v in u),'cv_ms':sum(v['score_wall'] for v in r)/sum(v['score_count'] for v in r),
                        'device_cv_ms':sum(v['device_wall'] for v in r)/sum(v['score_count'] for v in r)})
    op_cells=[]
    for key in sorted(set((v['engine'],v['revision']) for v in op)):
        rows=[v for v in op if (v['engine'],v['revision'])==key]
        for subset in ['all','ok','other']:
            ss=[x['ms'] for x in rows if subset=='all' or (x['status']=='ok')==(subset=='ok')]
            if not ss:continue
            op_cells.append(dict(engine=key[0],revision=key[1],subset=subset,**stats(ss),below_1ms=sum(x<1 for x in ss),mid_2_10ms=sum(2<=x<=10 for x in ss),above_20ms=sum(x>20 for x in ss)))
    for name,rows in [('cells',cells),('paired',pair),('integrity',cohort),('references',ref_audit),('questions',query),('predictions',pred),('prediction-summary',pred_summary),('engine-prices',op_cells),('anchors',anchors)]:
        store(a.dest/(name+'.csv'),rows)
if __name__=='__main__':main()
