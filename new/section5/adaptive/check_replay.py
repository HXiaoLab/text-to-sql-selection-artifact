"""Verify archived purchase trajectories from raw execution and score snapshots."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path

CONTRACTS = ('materialized','guarded','text')
POLICIES = frozenset(('source','singleton','greedy','pruned','static','adaptive'))


def read_json(path):
    with (gzip.open(path,'rb') if path.suffix=='.gz' else open(path,'rb')) as stream:
        return json.load(stream)


def possible(seen):
    base = [0 if x is None else x for x in seen]
    winner = lambda r: max(range(len(r)), key=r.__getitem__)
    out = {winner(base)}
    for i,x in enumerate(seen):
        if x is None:
            w = base.copy()
            w[i] = 1
            out.add(winner(w))
    return out


def candidates(question):
    slots = question['slots']
    runs = {e['text']:e for e in question['executions']}
    eligible = sorted((idx for idx,s in enumerate(slots) if s['tier']==max(t['tier'] for t in slots)))
    first_read = {}
    for idx in eligible:
        first_read.setdefault(slots[idx]['key'],idx)
    originals = list(first_read.values())
    labels = {ep:[] for ep in CONTRACTS}
    for idx in originals:
        slot = slots[idx]
        row = runs[slot['text']]
        assert (row['tier'],row['result']) == (slot['tier'],slot['result'])
        text = ('sql',row['sql_hash'])
        value = ('rows',row['result_hash']) if row['tier'] else text
        guard = (row['tier']!=0 and row['rows']<=1 and row['stable'] and not row['hazard'])
        assert bool(guard) == row['conservative']
        if 'validation' in row and row['validation']:
            assert all(v['matches'] for v in row['validation']) == row['stable']
        labels['materialized'].append(value)
        labels['guarded'].append(value if guard else text)
        labels['text'].append(text)
    assert len(set(labels['text'])) == len(originals)
    return originals, labels


def singleton(labels):
    minorities = [i for i,x in enumerate(labels) if x!=labels[0]]
    if len(labels) >= 3 and len(minorities)==1:
        return minorities[0]
    return None


def audit(source, out):
    archived = out/'decisions.jsonl.gz'
    decision_map={}
    with gzip.open(archived,'rt') as stream:
        for line in stream:
            record=json.loads(line)
            key=record['panel'],record['q'],record['endpoint']
            assert key not in decision_map
            decision_map[key] = record
    files={k:source/p for k,p in {
        'spider':'gradesql-7b/evidence/ledger.json', 'bird':'bird-purchase-order/evidence/capture.json.gz',
        'bird_scoring':'bird-purchase-order/evidence/scores.json'}.items()}
    ext_scores = {r['q']:r['verifications'] for r in read_json(files['bird_scoring'])}
    counters=Counter()
    panels=defaultdict(Counter)
    bills=defaultdict(Counter)
    diffs=defaultdict(Counter)
    for dataset in ('spider','bird'):
        for q in read_json(files[dataset]):
            panel = q['role'] if dataset=='spider' else 'bird'
            originals, endpoints = candidates(q)
            slots = q['slots']
            verification = q.get('verifications',ext_scores.get(q['q'],[]))
            if dataset=='bird':
                assert bool(verification) == any(singleton(endpoints[ep]) is not None for ep in ('materialized','guarded'))
                if verification:
                    ext_scores.pop(q['q'])
            panels[panel]['arrivals']+=1
            if verification:
                panels[panel]['scored']+=1
            values = {v['key']:v['score'] for v in verification}
            for ep, labels in endpoints.items():
                r = decision_map.pop((panel,q['q'],ep))
                assert r['n']==len(originals) and r['family']==q['family']
                assert r['scored']==bool(values)
                g=(panel,ep)
                if not values:
                    assert r.get('common_fallback') and r['reference'] is None and 'policies' not in r
                    assert r['known_zero']==(len(set(labels))==1)
                    panels[panel]['unscored_zero_'+ep]+=r['known_zero']
                    counters['unscored_contracts']+=1
                    for p in POLICIES-{'adaptive'}:
                        diffs[g,p]['equal']+=1
                    continue
                # Native rank all original top-tier slots by score first, earliest source slot second.
                final=max((idx for idx,s in enumerate(slots) if s['tier']==slots[originals[0]]['tier']),
                          key=lambda j:(values[slots[j]['key']],-j))
                ref = originals.index(final)
                assert r['reference']==ref and set(r['policies'])==POLICIES
                counters['scored_contracts']+=1
                by_policy={}
                for name,policy in r['policies'].items():
                    seen = [None]*len(labels)
                    path = policy['path']
                    assert len(set(path)) == len(path)
                    for k,i in enumerate(path):
                        assert 0<=i<len(seen) and seen[i] is None
                        candidates_now = possible(seen)
                        assert len({labels[j] for j in candidates_now})>1
                        if name in ('adaptive','pruned','greedy'):
                            assert i in candidates_now
                        if name=='source':
                            assert i == k
                        if name=='singleton':
                            first=singleton(labels)
                            order=([] if first is None else [first])+[j for j in range(len(labels)) if j!=first]
                            assert i==order[k]
                        seen[i]=values[slots[originals[i]]['key']]
                        counters['interior_paid_scores']+=0<seen[i]<1
                    winners=possible(seen)
                    assert ref in winners and {labels[j] for j in winners}=={labels[ref]}
                    assert policy['chosen']==min(winners)
                    assert labels[policy['chosen']]==labels[ref]
                    counters['certified_trajectories']+=1
                    counters['checked_nonterminal_prefixes']+=len(path)
                    bills[g][name]+=len(path)
                    by_policy[name]=len(path)
                for name in POLICIES-{'adaptive'}:
                    delta=by_policy[name]-by_policy['adaptive']
                    bucket=diffs[g,name]
                    bucket['gross_saved']+=max(delta,0)
                    bucket['gross_added']+=max(-delta,0)
                    bucket['equal' if delta==0 else 'worse' if delta<0 else 'better']+=1
    assert not decision_map and not ext_scores
    for row in read_json(out/'summary.json'):
        g=row['panel'],row['endpoint']
        assert dict(bills[g])==row['calls']
        assert row['arrivals']==panels[g[0]]['arrivals'] and row['scored']==panels[g[0]]['scored']
        assert row['unscored_known_zero']==panels[g[0]]['unscored_zero_'+g[1]]
        assert all(v==row['scored'] for v in row['certified'].values())
        for name,stat in row['comparisons'].items():
            assert all(stat[k]==diffs[g,name][k] for k in ('better','worse','equal','gross_added','gross_saved'))
    return dict(counters=dict(counters),panels={p:dict(c) for p,c in panels.items()},
                calls={p+'/'+ep:dict(b) for (p,ep),b in bills.items()},
                hashes={k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in {**files,'decisions':archived}.items()})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence',type=Path,help='directory containing gradesql-7b and bird-purchase-order')
    parser.add_argument('run',type=Path,help='directory containing decisions.jsonl.gz and summary.json')
    args=parser.parse_args()
    print(json.dumps(audit(args.evidence,args.run),sort_keys=True,indent=2))
