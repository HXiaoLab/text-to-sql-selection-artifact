"""Recompute paid operations from the observed execution interfaces, then check every paired row."""
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

from policies import voting, groups, individual, frontier


HERE = Path(__file__).resolve().parent


def read_tape(name):
    with gzip.open(HERE / 'tapes' / f'{name}.jsonl.gz', 'rt') as stream:
        for line in stream:
            yield json.loads(line)


def bills(directory, name, index):
    with gzip.open(directory / f'{name}.csv.gz', 'rt') as stream:
        data = list(csv.DictReader(stream))
    lookup = {tuple(row[k] for k in index.split()): row for row in data}
    assert len(lookup) == len(data)
    return lookup


def check(table, index, expected):
    row = table.pop(tuple(map(str, index)))
    for k, value in expected.items():
        if str(value) != row[k]:
            raise ValueError(f'{index} {k}: replay={value} archive={row[k]}')


def vote(directory):
    table = bills(directory, 'vote', 'size question cache plan')
    count = len(table)
    interleave = Counter()
    for q in read_tape('vote'):
        _, weights, _ = voting.prepare(q, 'lex')
        stratum = 'single' if len(weights) == 1 else 'top-first' if weights[0] == max(weights) else 'top-later'
        out = voting.compute(q, 'lex')
        if q['size']==7:
            for target in ['g','r']:
                interleave[target] += out['cold']['plans']['interleave']['stops'][target][0]
        weak, shortest_g, shortest_r = out['cold']['min']
        us = q['u']
        safe = (not q['clock'] and not q['unordered_limit'] and all(u['safe'] for u in us)
                and len({(u['lexical'],u['form']) for u in us}) == len({u['form'] for u in us}))
        mass = Counter(q['u'][i]['native'] for i in q['slots'] if q['u'][i]['native']>=0)
        winner = next((i for i in q['slots'] if mass and mass.get(q['u'][i]['native'],0)==max(mass.values())), -1)
        assert winner == q['native_rep']
        for cache, arm in out.items():
            for order in ['first','freq']:
                stops = arm['plans'][order]['stops']
                g,r = stops['g'],stops['r']
                check(table, (q['size'],q['question'],cache,order),
                      dict(cluster=q['cluster'],entry=stratum,earlier=min(2,out['cold']['plans']['freq']['stops']['g'][2]),
                           g_lower=min(weak,shortest_r) if safe else 1, g_shortest=shortest_g,r_shortest=shortest_r,
                           author_match=int(q['author_match']),build_x=arm['build'],g_x=g[0],r_x=r[0],
                           g_same_answer=g[3][3],g_same_text=g[3][1]))
    assert not table
    assert interleave=={'g':3691,'r':3770}
    return dict(bill_rows=count,cold_7b_interleave=interleave)


def flash(directory, upstream_only=False):
    table = bills(directory, 'flash', 'panel question key cache plan')
    if upstream_only:
        table = {index: row for index, row in table.items() if row['panel'] != 'luthor'}
    count = len(table)
    statuses = Counter()
    for q in read_tape('flash'):
        if upstream_only and q['panel'] == 'luthor':
            continue
        pool = dict(source=q['panel'], qid=q['question'], db=q['cluster'],
                    slots=[dict(sha=t, complete=c, group=g, full=v)
                           for t,c,g,v in zip(q['literal'],q['complete'],q['native'],q['full'], strict=True)],
                    groups=[dict(slot=i,p_yes=prob) for i,prob in q['scores']])
        audit = frontier.solve(pool)
        if audit['status']=='width-cap':
            statuses['width_cap'] += 1
        else:
            assert audit['G']==audit['R'] and audit['unruled_G']==audit['unruled_R']
            statuses['unresolved' if audit['unruled_G'] else 'solved'] += 1
        scores = dict(q['scores'])
        def buy(i):
            return (q['native'][i],q['full'][i]) if q['complete'][i] else (None,None)
        for key in ['literal','lexical']:
            texts = q[key]
            first = groups.firsts(texts)
            gs = groups.entries({i:buy(i) for i in first},first)
            def rank(group):
                w, rep = group
                return (w * (scores[rep] if len(gs) > 1 else 1), w, -rep)
            winner = max(gs.values(),key=rank)[1] if gs else 0
            for cache in (['cold','first','all'] if key=='literal' else ['cold']):
                ids = [] if cache=='cold' else [0] if cache=='first' else first
                pre = {i:buy(i) for i in ids}
                for order in ['source','mass']:
                    expected = dict(cluster=q['cluster'])
                    traces = []
                    for target in ['G','R']:
                        selected,trace,_,_ = groups.serve(texts,'classic',target,order,pre,buy,scores.__getitem__)
                        assert q['literal'][selected]==q['literal'][winner] or (
                            target=='G' and q['complete'][selected] and q['complete'][winner]
                            and q['full'][selected]==q['full'][winner])
                        traces.append(trace)
                        expected[target.lower()+'_x'] = sum(a=='x' for a,_ in trace)
                        expected[target.lower()+'_v'] = sum(a=='v' for a,_ in trace)
                    if key=='literal':
                        expected['same_path'] = int(traces[0]==traces[1])
                    check(table,(q['panel'],q['question'],key,cache,order),expected)
    assert not table
    expected = {'unresolved': 32, 'solved': 480} if upstream_only else {'width_cap': 14, 'unresolved': 38, 'solved': 488}
    assert statuses == expected
    return dict(bill_rows=count,cold_frontier=statuses)


def lever(directory):
    table = bills(directory,'lever','question score_key plan')
    count = len(table)
    unique_db_texts = set()
    unique_question_texts = 0
    certified = 0
    for q in read_tape('lever'):
        slots = q['slots']
        unique_db_texts.update(s['db_text'] for s in slots)
        unique_question_texts += len({s['sha'] for s in slots})
        full = individual.record(dict(q,id=q['question'],db=q['cluster']))
        certified += full['winner_certified_full']
        priors = [individual.f32(s['prior']) for s in slots]
        texts = [s['sha'] for s in slots]
        answers = [('answer',s['ord']) if s['status']=='ok' and not s['volatile'] and not s['unordered_limit']
                   else ('text',s['sha']) for s in slots]
        for order in ['source','prior']:
            z = full['plans'][order]
            check(table,(q['question'],'slot',order),
                  dict(slots=len(slots),cluster=q['cluster'],g_v=z['G'][0],r_v=z['R'][0]))
            for mode in ['physical_batch','stable_token']:
                keys = list(zip(q['batch'],q['tokens'])) if mode=='physical_batch' else q['tokens']
                first = {}
                for i,k in enumerate(keys):
                    first.setdefault(k,i)
                scores = [slots[first[k]]['logyes'] for k in keys]
                w = max(range(len(keys)),key=lambda i:individual.f32(priors[i]+scores[i]))
                expected = dict(slots=len(slots),cluster=q['cluster'])
                for target, labels in [('G',answers),('R',texts)]:
                    chosen, paid = individual.shared(texts,answers,priors,keys,scores.__getitem__,target,order)
                    assert labels[chosen]==labels[w] and len({keys[i] for i in paid})==len(paid)
                    expected[target.lower()+'_v']=len(paid)
                check(table,(q['question'],mode,order),expected)
    assert not table
    return dict(bill_rows=count,distinct_db_text=len(unique_db_texts),distinct_per_question=unique_question_texts,
                eligible_archived_winners=certified)


def external(directory, upstream_only=False):
    table = bills(directory,'external','panel question key endpoint cache plan')
    if upstream_only:
        table = {index: row for index, row in table.items() if row['panel'] != 'TableQA-8'}
    count = len(table)
    for q in read_tape('external'):
        if upstream_only and q['panel'] == 'TableQA-8':
            continue
        for key in ['literal','lexical']:
            key_ids = list(range(len(q['weak']))) if key=='literal' else q[key]
            distinct = list(dict.fromkeys(key_ids))
            reps = [key_ids.index(k) for k in distinct]
            pool = [distinct.index(key_ids[i]) for i in q['slots']]
            weights = [pool.count(i) for i in range(len(distinct))]
            for endpoint in (['native','strict_attempt','strict_free_blanks'] if q['panel']=='TableQA-8' else ['native']):
                u = []
                blank_mask = 0
                for j,i in enumerate(reps):
                    if i in q['blank']:
                        blank_mask |= 1 << j
                    valid = q['status'][i]=='ok' and (endpoint=='native' or q['width'][i]>0 and i not in q['blank'])
                    u.append(dict(form=j,lexical=j,shape=q['shape'][i],safe=True,ordered=q['order_sensitive'],
                                  native=q['weak'][i] if valid else -1,full=q['full'][i] if valid else -1,
                                  native_rows=q['nweak'][i] if valid else 0, width=q['width'][i], rows=q['nrows'][i]))
                votes = Counter(u[i]['native'] for i in pool if u[i]['native']>=0)
                winner = next((i for i in pool if votes and votes.get(u[i]['native'],0)==max(votes.values())), -1)
                for cache, initial in [('cold',0),('first',1),('all',(1<<len(u))-1)]:
                    for order in ['source','freq']:
                        mask = initial | (blank_mask if endpoint=='strict_free_blanks' else 0)
                        visit = list(range(len(u)))
                        if order=='freq':
                            visit.sort(key=lambda i:-weights[i])
                        paid = 0
                        expected = dict(cluster=q['cluster'])
                        while True:
                            if q['panel']=='TableQA' and key=='literal':
                                stop = None
                                for i in visit:
                                    if not mask & (1<<i):
                                        mask |= 1<<i
                                        paid += 1
                                    if u[i]['native']>=0:
                                        stop = i
                                        break
                                g = r = stop if stop is not None else -1
                            else:
                                _,g,r = voting.certificates(u,weights,mask,q['dynamic'])
                            for label,sel in [('g_x',g),('r_x',r)]:
                                if sel is not None:
                                    assert sel==winner or label=='g_x' and min(sel,winner)>=0 and u[sel]['full']==u[winner]['full']
                                    expected.setdefault(label,paid)
                            if r is not None:
                                break
                            j = next(i for i in visit if not mask & (1<<i))
                            mask |= 1<<j
                            paid += 1
                        check(table,(q['panel'],q['question'],key,endpoint,cache,order),expected)
    assert not table
    return count


def run(directory, upstream_only=False):
    return dict(omni_vote=vote(directory), flash=flash(directory, upstream_only),
                lever=lever(directory), external=external(directory, upstream_only))
