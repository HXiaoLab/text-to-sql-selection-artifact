"""Independent five-slot first-stop audit using only published numeric data.

Usage: python independent.py --module DIR --ledger PATH
The ledger is ledger.jsonl produced by review.py, or its gzip compression.
No source SQL, database, policy imports or third-party dependencies are required.
Each partial observation jointly assigns every unread cache key to failure, a
paid group, or a new group. Static width and row-count constraints exclude
impossible completions. Each admissible completion votes with slot multiplicity.
"""
import argparse
from collections import Counter,defaultdict
from functools import lru_cache
import gzip
import json
from pathlib import Path
import math
import random

world_checks=Counter()

def build_view(row):
    u=row['u']; slots=row['slots']
    assert len(slots)==5 and set(slots)==set(range(len(u)))
    assert len({v['rawhash'] for v in u})==len(u)
    emitted={}
    for v in u:
        emitted.setdefault(v['form'],v['formhash'])
        assert emitted[v['form']]==v['formhash']
    assert len(set(emitted.values()))==len(emitted)
    keys=[]; representatives=[]; forms=[]; mapped=[]
    for pos,k in enumerate(slots):
        obj=u[k]
        key=obj['lexical']
        if key not in keys:
            keys.append(key)
            representatives.append(k)
            forms.append(pos)
        earlier=u[representatives[keys.index(key)]]
        assert (earlier['native'],earlier['full']) == (obj['native'],obj['full'])
        assert (obj['native']<0)==(obj['status']!='ok')
        assert (obj['full']<0)==(obj['fstatus']!='ok')
        mapped.append(keys.index(key))
    groups=Counter(u[k]['native'] for k in slots if u[k]['native']>=0)
    native=max(groups,key=groups.get) if groups else None
    true_rep=next((k for k in slots if u[k]['native']==native),-1)
    assert true_rep==row['native_rep']
    return [u[k] for k in representatives], [mapped.count(i) for i in range(len(keys))], true_rep, representatives

def options(row,views,weights):
    """Assign all unread keys jointly to failure, known groups, or canonical novel partitions.
    Novel blocks can choose any distinct singleton result unless incompatible known projection
    widths force an empty result. At most one native group in a possible world can be empty.
    """
    n=len(views)
    @lru_cache(None)
    def run(paid_mask):
        world_checks['masks']+=1
        bought=[i for i in range(n) if paid_mask>>i&1]
        unseen=[i for i in range(n) if not paid_mask>>i&1]
        assigned=[None]*n
        known={}
        for i in bought:
            g=views[i]['native']
            assigned[i]=g
            if g>=0: known[g]=(views[i]['native_rows'],views[i]['width'])
        seen_empty=any(rows==0 for rows,width in known.values())
        winners=set()
        def visit(j,novel_count):
            if j==len(unseen):
                widths=defaultdict(set)
                for i in unseen:
                    g=assigned[i]
                    if g<=-2 and views[i]['shape'][0]:
                        widths[g].add(views[i]['shape'][0])
                if sum(len(w)>1 for w in widths.values())+int(seen_empty)>1:
                    return
                world_checks['worlds']+=1
                votes=Counter()
                for i,g in enumerate(assigned):
                    if g!=-1: votes[g]+=weights[i]
                if not votes:
                    winners.add((-1,None))
                    return
                score=max(votes.values())
                i=next(i for i,g in enumerate(assigned) if g!=-1 and votes[g]==score)
                winners.add((i,assigned[i] if assigned[i]>=0 else 'new'))
                return
            i=unseen[j]; width,single,_=views[i]['shape']
            assigned[i]=-1; visit(j+1,novel_count)
            for g,(rows,group_width) in known.items():
                if rows and width and width!=group_width or single and rows>1:
                    continue
                assigned[i]=g; visit(j+1,novel_count)
            for jg in range(novel_count+1):
                assigned[i]=-2-jg
                visit(j+1,max(novel_count,jg+1))
        visit(0,0)
        if winners=={(-1,None)}: return {-1},{-1}
        if (-1,None) in winners: return set(),set()
        winner_idx={i for i,g in winners}
        possible_text={views[i]['formhash'] for i in winner_idx}
        repr_deliver={i for i in range(n) if len(possible_text)==1 and views[i]['formhash'] in possible_text}
        if row['clock'] or row['unordered_limit']:
            return repr_deliver,repr_deliver
        group_deliver = repr_deliver.copy()
        for i in bought:
            anchor=views[i]
            if anchor['native']<0 or not anchor['safe']: continue
            accepted=True
            for k,g in winners:
                other=views[k]
                if other['formhash']==anchor['formhash'] or other['lexical']==anchor['lexical']: continue
                if not other['safe']: accepted=False;break
                if k in bought:
                    if other['full']!=anchor['full']: accepted=False;break
                elif g!=anchor['native']: accepted=False;break
                elif anchor['native_rows']==0:
                    if not (other['shape'][0] and other['shape'][0]==anchor['width']): accepted=False;break
                elif not (other['shape'][2] and anchor['rows']==anchor['native_rows'] and (not row['ordered'] or anchor['rows']<=1)):
                    accepted=False;break
            if accepted: group_deliver.add(i)
        return group_deliver,repr_deliver
    return run

def judge_row(row):
    view,weights,win,reps=build_view(row)
    n=len(view)
    certificate=options(row,view,weights)
    true=row['u'][win] if win>=0 else None
    full_state=certificate((1<<n)-1)
    assert all(full_state)
    world_checks['fully_prepaid_keys_'+row['generator']]+=n
    out=[]
    for cache,base in [('cold',0),('first',1)]:
        for order,keys in [('source',list(range(n))),('frequency',sorted(range(n),key=lambda i:(-weights[i],i)))]:
            m=base; opens=0; stops={}
            for k in [None]+[i for i in keys if not base>>i&1]:
                if k is not None: m|=1<<k; opens+=1
                g,r=certificate(m)
                for tag,options_at in [('G',g),('R',r)]:
                    if options_at and tag not in stops:
                        stops[tag]=opens,sorted({-1 if i<0 else reps[i] for i in options_at})
                        for i in options_at:
                            if i<0:
                                assert true is None
                            else:
                                assert true
                                if tag=='G' and not (row['clock'] or row['unordered_limit']) and view[i]['formhash']!=true['formhash']:
                                    assert view[i]['full']==true['full']>=0
                                else:
                                    assert view[i]['formhash']==true['formhash']
                if 'R' in stops:break
            assert 'G' in stops and stops['G'][0]<=stops['R'][0]
            out.append(dict(cache=cache,order=order,G=stops['G'][0],R=stops['R'][0],allowed_G=stops['G'][1],allowed_R=stops['R'][1]))
    return out


def percentile(values, p):
    values=sorted(values)
    rank=(len(values)-1)*p
    left=int(rank)
    return values[left]+(rank-left)*(values[min(left+1,len(values)-1)]-values[left])

def read_lines(path):
    opener=gzip.open if path.suffix=='.gz' else open
    with opener(path,'rt') as f:
        return list(map(json.loads,f))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--module',required=True,type=Path)
    parser.add_argument('--ledger',required=True,type=Path)
    parser.add_argument('--output',type=Path,help='Optional output JSON')
    args=parser.parse_args()
    actual=read_lines(args.module/'observations.jsonl.gz')
    expected=read_lines(args.ledger)
    assert len(expected)==len(actual)==4294
    targets={(e['generator'],e['id']):e for e in expected};assert len(targets)==4294
    paid=defaultdict(Counter)
    totals=defaultdict(Counter)
    per_database=defaultdict(Counter)
    frame=defaultdict(dict)
    affected=defaultdict(set)
    for row in actual:
        model,db,q=row['generator'],row['db'],row['id']
        assert q not in frame[model];frame[model][q]=db
        report=targets[model,q]
        assert db==report['db']
        slots=row['slots'];raw=row['u'];winning=row['native_rep']
        original_slot=slots.index(winning) if winning>=0 else -1
        assert original_slot==report['reference_slot']==row['audit']['slot']
        assert row['audit']['formatted_sha256']==row['delivery_hash']
        if winning>=0:assert raw[winning]['formhash']==row['delivery_hash']
        view,weights,_,reps=build_view(row)
        for b in judge_row(row):
            c=b['cache'];o=b['order'];ep=c+'_'+('freq' if o=='frequency' else 'first')
            actual_ledger=report['bills'][ep]
            for tag in ('G','R'):
                assert b[tag]==actual_ledger[tag]
                assert actual_ledger[tag+'_raw_rep'] in b['allowed_'+tag]
            initial=1 if c=='first' else 0
            keys=range(len(view))
            if o=='frequency': keys=sorted(keys,key=lambda i:(-weights[i],i))
            paid_order=[i for i in keys if i>=initial]
            assert actual_ledger['trace']==[reps[i] for i in paid_order[:b['R']]]
            delta=b['R']-b['G']
            assert actual_ledger['extra']==delta and actual_ledger['prepaid']==initial
            counts={'G':b['G'],'R':b['R'],'extra':delta,'affected':int(delta>0),'n':1,'prepaid':initial}
            totals[model,ep].update(counts)
            per_database[model,ep,db].update(counts)
            if delta: affected[model,ep].add(q)
    assert frame['dpc']==frame['omni'] and set(frame['dpc'])==set(range(2147))
    dbs=sorted(set(frame['dpc'].values()));assert len(dbs)==40
    rng=random.Random(20261202)
    draws=[[int(rng.random()*40) for j in range(40)] for k in range(10000)]
    final={}
    for ep in ('cold_freq','cold_first','first_freq','first_first'):
        n=[per_database['dpc',ep,db]['n'] for db in dbs]
        endpoint={}
        extra={}
        for m in ('dpc','omni'):
            assert n==[per_database[m,ep,db]['n'] for db in dbs]
            extra[m]=[per_database[m,ep,db]['extra'] for db in dbs]
            endpoint[m]=dict(totals[m,ep])
            endpoint[m]['affected_dbs']=sum(x>0 for x in extra[m])
        extra['paired']=[d-o for d,o in zip(extra['dpc'],extra['omni'])]
        endpoint['paired']={'only_dpc':len(affected['dpc',ep]-affected['omni',ep]),
                            'only_omni':len(affected['omni',ep]-affected['dpc',ep]),
                            'both':len(affected['omni',ep]&affected['dpc',ep])}
        for m,x in extra.items():
            distribution=[100*sum(x[i] for i in draw)/sum(n[i] for i in draw) for draw in draws]
            endpoint[m]['per100']=100*sum(x)/sum(n)
            endpoint[m]['ci95']=[percentile(distribution,p) for p in (.025,.975)]
        final[ep]=endpoint
    final['audit']=dict(world_checks)
    final['audit']['paired_bills']=sum(c['n'] for c in totals.values())
    formatted=json.dumps(final,indent=2,sort_keys=True)
    if args.output: args.output.write_bytes((formatted+chr(10)).encode())
    print(formatted)
if __name__=='__main__':
    main()
