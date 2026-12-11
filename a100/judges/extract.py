"""Optional author-side projection of original receipts to anonymous numeric inputs.

Requires the private return folder, frozen follow-up directory and original
public reference ledger. The two generated files suffice for public replay.
"""
from pathlib import Path
import csv, gzip, hashlib, json, sys


def read(f):
    return json.loads(f.read_bytes())


def loadgz(f):
    return json.loads(gzip.decompress(f.read_bytes()))


def save(f, data):
    blob = (json.dumps(data, separators=(',', ':')) + '\n').encode()
    f.write_bytes(gzip.compress(blob, mtime=0))


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def main(returned, followup, public, output):
    output.mkdir(parents=True, exist_ok=True)
    assert not any((output/k).exists() for k in ('pools.json.gz', 'service.json.gz'))
    ledger = loadgz(public/'a100/pairwise/ledger.json.gz')
    with gzip.open(public/'measurements/systems/schedules/bird-transfer.jsonl.gz') as f:
        src = {str(r['id']):r for r in map(json.loads, f)}
    with gzip.open(followup/'lever/Sys-BIRD.csv.gz', 'rt') as f:
        lever = {r['question']:int(r['R']) for r in csv.DictReader(f)}
    db = sorted({src[q]['db'] for q in ledger['pools']})
    roster = loadgz(followup/'a100-rerun/panel.json.gz')['questions']
    frozen = loadgz(followup/'a100-rerun/references.json.gz')
    gold = loadgz(followup/'judge-gold.json.gz')
    pools, ids = {}, {}
    for entry in roster:
        i = str(entry['id'])
        p = ledger['pools'][i]
        q = src[i]
        assert q['db'] == entry['db'] and q['gold_status']=='ok'
        assert p['sqlite']==entry['labels'] and p['cluster']==db.index(q['db'])
        assert gold[i]['sha']==p['text_sha256']==[hashlib.sha256(t.encode()).hexdigest() for t in entry['texts']]
        keys = {s['sha']:s for s in q['slots']}
        assert list(keys)==gold[i]['sha'] and len(q['slots'])==5
        assert gold[i]['ex']==[s['ex'] for s in keys.values()]
        assert all((s['ex'],s['status'])==(keys[s['sha']]['ex'],keys[s['sha']]['status']) for s in q['slots'])
        assert [sum(v['sha']==s for v in q['slots']) for s in keys]==p['freq']
        pools[i] = dict(db=p['cluster'], labels=p['sqlite'], ex=gold[i]['ex'],
                        success=[int(s['status']=='ok') for s in keys.values()], freq=p['freq'],
                        lever=lever[i], judgments={})
        for model in ('7','14','32'):
            for orient in ['canonical','reverse']:
                assert ledger['judges'][model][orient][i]==frozen[model][orient][i]
            pools[i]['judgments'][model]=[frozen[model][k][i] for k in ['canonical','reverse']]
        ids[i] = [pair[4] for pair in entry['pairs']]
    assert len(pools)==len(lever)==132
    save(output/'pools.json.gz', pools)
    assert sha(returned/'SHA256SUMS.json')==sha(followup/'a100-rerun/SHA256SUMS.json')==read(returned/'audit.json')['manifest']
    plan = read(returned/'plan.json')
    assert plan['reps']==8 and not plan['small']
    blocks, namespaces = [],set()
    for item in plan['appointments']:
        m,mode,r,arm=[item[k] for k in ['model','mode','round','arm']]
        d=returned/m/'cells'/item['name']
        stamp=read(d/'complete.json')
        d /= stamp['attempt']
        assert all(sha(d/name)==digest for name,digest in stamp['sha256'].items())
        result=read(d/'result.json')
        clock=read(d/'trace.json')
        rows={}
        for e in map(json.loads,(d/'events.jsonl').open()):
            if e['event']=='start':
                assert e['cache_namespace'] not in namespaces
                namespaces.add(e['cache_namespace'])
                sent=set()
                got={}
            if e['event']=='submitted':
                key,=e['pair_ids']
                assert key not in sent
                sent.add(key)
            if e['event']=='received':
                key,=e['pair_ids']
                assert key in sent and key not in got
                got[key]=e['winners'][0]
            if e['event']!='delivered':
                continue
            q=str(e['question'])
            assert q not in rows and gold[q]['sha'][e['selected']]==e['sql_sha256']
            available = [k+s for k in ids[q] for s in (['','~R'] if mode=='dual' else [''])]
            seen=[]
            for event in e['observed_before_delivery']:
                assert event['winner']==got[event['pair']] and event['received_ns']<=e['delivery_ns']
                seen.append([available.index(event['pair']),event['winner']])
            assert e['submitted']==len(seen)+e['outstanding']
            assert e['submitted']==len(sent.intersection(available))
            assert abs(e['latency_ms']-(e['delivery_ns']-e['planned_ns'])/1e6)<1e-8
            rows[q]=[e['planned_ns']-result['time_start_ns'],e['arrival_ns']-e['planned_ns'],
                     e['admitted_ns']-e['arrival_ns'],e['delivery_ns']-e['admitted_ns'],
                     e['submitted'],e['selected'],e['matrix_champion'],seen]
        assert set(rows)==set(pools) and set(got)==sent
        assert len(sent)==sum(v[4] for v in rows.values())==result['model_judgments']
        assert {str(t['question']):t['offset_ns'] for t in clock['visits']}=={q:v[0] for q,v in rows.items()}
        blocks.append(dict(model=m,mode=mode,rep=r,arm=arm,rate=clock['rate_qps'],rows=rows))
    assert len(blocks)==len(namespaces)==240
    save(output/'service.json.gz',blocks)


if __name__=='__main__':
    if len(sys.argv)!=5:
        sys.exit('Usage: extract.py RETURN FOLLOWUP ORIGINAL_ARTIFACT OUT')
    main(*map(Path,sys.argv[1:]))
