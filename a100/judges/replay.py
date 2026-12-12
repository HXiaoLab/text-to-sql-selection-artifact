"""Recompute frozen and live Copeland results for the 132 BIRD pools."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
from itertools import combinations, product
import json
from pathlib import Path
import random
import statistics as st
import sys

import numpy as np

sys.dont_write_bytecode = True
from possible import feasible
from flow import possible_by_flow

HERE = Path(__file__).resolve().parent
SIZES = ('7', '14', '32')
MODES = ('single', 'dual')
ARMS = ('full', 'source-G', 'source-R', 'cross-G', 'cross-R')
SEED = 20261211
BOOT = 10000


def load(name):
    with gzip.open(HERE / (name + '.json.gz')) as f:
        return json.load(f)


@lru_cache(None)
def edges(n, width):
    return tuple(pair for pair in combinations(range(n), 2) for _ in range(width))


@lru_cache(maxsize=4096)
def completions(n, pending):
    """Independent enumeration of reachable win increments."""
    if not pending:
        return ((0,) * n,)
    out = set()
    for prev in completions(n, pending[1:]):
        for i in pending[0]:
            out.add(prev[:i] + (prev[i]+1,) + prev[i+1:])
    return tuple(sorted(out))


@lru_cache(maxsize=4096)
def vectors(n, pending):
    return np.array(completions(n, pending), dtype=np.int16)


@lru_cache(maxsize=100000)
def options(n, width, state):
    wins = [0] * n
    pending = []
    for edge, w in zip(edges(n, width), state, strict=True):
        if w == -1:
            pending.append(edge)
        else:
            assert w in edge
            wins[w] += 1
    ans = feasible(n, wins, pending)
    # Check the Hall test against enumeration of the reachable score vectors.
    alt = np.unique(np.argmax(vectors(n, tuple(pending)) + wins, axis=1))
    assert tuple(alt) == ans == possible_by_flow(tuple(wins), tuple(pending))
    return ans


def schedule(labels, width, arm):
    pairs = edges(len(labels), width)
    seq = list(range(len(pairs)))
    if arm.startswith('cross'):
        seq.sort(key=lambda k: labels[pairs[k][0]] == labels[pairs[k][1]])
    return seq


def certified(arm, labels, possible, left):
    if arm == 'full':
        return left == 0
    if arm.endswith('G'):
        return len({labels[i] for i in possible}) == 1
    return len(possible) == 1


def inspect(labels, width, arm, seen, paid):
    """Replay a prefix in observation order, preserving pending calls."""
    n = len(labels)
    order = schedule(labels, width, arm)
    state = [-1] * len(order)
    assert len(seen) <= paid <= len(order)
    if width == 2:
        assert paid == len(seen) and paid % 2 == 0
    else:
        assert 0 <= paid-len(seen) <= 1
    for start in range(0, len(seen)+1, width):
        candidates = options(n, width, tuple(state))
        stop = certified(arm, labels, candidates, len(order)-start)
        assert stop == (start == len(seen))
        if stop:
            return candidates[0]
        group = seen[start:start+width]
        if width == 2:
            assert sorted(k for k, _ in group) == sorted(order[start:start+width])
        for k, winner in group:
            assert k in order[:min(paid, start+2)] and state[k] == -1
            assert winner in edges(n, width)[k]
            state[k] = winner


def prefix(labels, width, arm, winners):
    state = [-1] * len(winners)
    order = schedule(labels, width, arm)
    for k in range(0, len(order)+1, width):
        live = options(len(labels), width, tuple(state))
        if certified(arm, labels, live, len(order)-k):
            return k, live[0]
        for idx in order[k:k+width]:
            state[idx] = winners[idx]
    raise AssertionError('No terminal certificate')


def champion(keep, pairs, winners):
    wins = Counter(w for pair, w in zip(pairs, winners, strict=True)
                   if pair[0] in keep and pair[1] in keep)
    return max(keep, key=lambda i: (wins[i], -i))


def interval(values):
    return [float(x) for x in np.quantile(values, [.025, .975])]


def ex_comparison(pools, scored, other):
    changes = [scored[q] - other[q] for q in pools]
    by_db = np.bincount([p['db'] for p in pools.values()], weights=changes)
    picks = np.random.default_rng(SEED).integers(11, size=(BOOT, 11))
    return dict(rescued=changes.count(1), harmed=changes.count(-1),
                net_pp=100*sum(changes)/132, db95_pp=interval(100*by_db[picks].sum(1)/132))


def frozen(pools):
    assert len(pools) == 132 and Counter(p['db'] for p in pools.values()) == {i:12 for i in range(11)}
    assert sum(len(p['labels']) for p in pools.values()) == 605
    baselines = defaultdict(dict)
    for q, p in pools.items():
        lab, ex, ok = p['labels'], p['ex'], p['success']
        assert 1 <= len(lab) == len(ex) == len(ok) <= 5 and sum(p['freq']) == 5
        mass = Counter()
        for i, (label, frequency) in enumerate(zip(lab, p['freq'], strict=True)):
            assert ok[i] or (lab.count(label) == 1 and not ex[i])
            assert ex[i] == ex[lab.index(label)]
            mass[label] += frequency
        rank = range(len(lab))
        baselines['first'][q] = ex[0]
        baselines['first_executable'][q] = ex[max(rank, key=ok.__getitem__)]
        baselines['vote'][q] = ex[max(rank, key=lambda i: (ok[i], mass[lab[i]]))]
        baselines['lever'][q] = p['lever']
        baselines['upper_bound'][q] = max(ex)
    results = {}
    refs = {}
    for m in SIZES:
        model = results[m] = {}
        cycles = triples = flipped = pruned_sql = pruned_rows = 0
        for mode in MODES:
            width = 1 + int(mode == 'dual')
            cells = model[mode] = {}
            refs[m, mode] = {}
            correct = {}
            bills = defaultdict(list)
            for q, p in pools.items():
                lab = p['labels']
                n = len(lab)
                pairs = edges(n, width)
                a, b = p['judgments'][m]
                wins = a if width == 1 else [x for pair in zip(a,b,strict=True) for x in pair]
                assert all(w in edge for edge,w in zip(pairs, wins, strict=True))
                ref = refs[m,mode][q] = champion(range(n), pairs, wins)
                correct[q] = p['ex'][ref]
                if mode == 'single':
                    mapping = dict(zip(pairs,a))
                    flipped += sum(x != y for x,y in zip(a,b,strict=True))
                    for tri in combinations(range(n), 3):
                        triples += 1
                        cycles += len({mapping[e] for e in combinations(tri,2)}) == 3
                    restricted = champion([lab.index(y) for y in dict.fromkeys(lab)], pairs, wins)
                    pruned_sql += restricted != ref
                    pruned_rows += lab[restricted] != lab[ref]
                for order in ('source','cross'):
                    g, gi = prefix(lab, width, order+'-G', wins)
                    r, ri = prefix(lab, width, order+'-R', wins)
                    assert ri == ref and lab[gi] == lab[ref] and 0 <= g <= r <= len(wins)
                    bills[order].append((g, r))
            if mode == 'single':
                single = correct
                model['diagnostics'] = dict(triples=triples, cycles=cycles,
                    reversed_winner_changes=flipped, pruning_text_changes=pruned_sql,
                    pruning_row_changes=pruned_rows)
            cells['gold'] = dict(correct=sum(correct.values()),
                versus_single=ex_comparison(pools, correct, single),
                versus_lever=ex_comparison(pools, correct, baselines['lever']))
            cells['full'] = sum(len(edges(len(p['labels']), width)) for p in pools.values())
            assert cells['full'] == 1129 * width
            for key, v in bills.items():
                g, r = map(sum, zip(*v))
                entry = sum(y for x,y in v if not x)
                cells[key] = dict(G=g, R=r, delta=r-g, entry=entry, after=r-g-entry,
                                  zero_G=sum(x==0 for x,y in v), zero_R=sum(y==0 for x,y in v))
    evidence = dict(questions=len(pools),
                    baselines={k:sum(v.values()) for k,v in baselines.items()},
                    mixed=sum(len(set(p['ex']))==2 for p in pools.values()),
                    all_correct=sum(min(p['ex']) for p in pools.values()),
                    all_wrong=sum(not max(p['ex']) for p in pools.values()), judges=results)
    return evidence, refs


@lru_cache(None)
def resamples(n):
    rng = random.Random(SEED)
    return np.array([rng.choices(range(n), k=n) for _ in range(BOOT)])


def paired(blocks, pools, a, b):
    # All paired rounds have equal size, as do the 11 database clusters.
    bydb = defaultdict(list)
    aa, bb, calls, deltas = [], [], [], []
    for arms in blocks:
        u, v = arms[a], arms[b]
        aa.append(u['mean'])
        bb.append(v['mean'])
        calls.append(u['paid'] - v['paid'])
        d = []
        for q in sorted(pools, key=int):
            diff = u['latency'][q] - v['latency'][q]
            bydb[pools[q]['db']].append(diff)
            d.append(diff)
        deltas.append(st.mean(d))
    assert len(bydb)==11 and {len(v) for v in bydb.values()}=={96}
    def boot(values):
        return interval(np.array(values)[resamples(len(values))].mean(axis=1))
    pct = [100*(1-y/x) for x,y in zip(aa,bb)]
    return dict(A=a,B=b,mean_A=st.fmean(aa),mean_B=st.fmean(bb),
                mean_A_minus_B_ms=st.mean(deltas),sd_ms=st.stdev(deltas),
                round95=boot(deltas),db95=boot([st.mean(x) for x in bydb.values()]),
                mean_ratio_pct=100*(1-st.fmean(bb)/st.fmean(aa)),round_median_pct=st.median(pct),
                faster=sum(d>0 for d in deltas),round_pct=pct,round_ms=deltas,round_calls=calls)


def live(pools,refs,blocks):
    by_run = defaultdict(dict)
    trace = {}
    rates = {}
    cells = []
    delivered = paid_total = 0
    for block in blocks:
        m,mode,rep,arm = map(block.get, ('model','mode','rep','arm'))
        width = 1 + int(mode=='dual')
        key = (m,mode,rep)
        assert arm in ARMS and arm not in by_run[key]
        assert rates.setdefault((m,mode),block['rate']) == block['rate']
        rows = block['rows']
        assert set(rows)==set(pools)
        offsets = {q:v[0] for q,v in rows.items()}
        assert trace.setdefault(key,offsets)==offsets
        latency,selected = {},{}
        waits = []
        paid = outstanding = correct = 0
        for q,v in rows.items():
            offset,slip,wait,post,submitted,chosen,reference,seen = v
            assert min(offset,slip,wait,post)>=0
            assert reference==refs[m,mode][q]
            assert chosen==inspect(pools[q]['labels'],width,arm,seen,submitted)
            selected[q]=chosen
            correct+=pools[q]['ex'][chosen]
            latency[q]=(slip+wait+post)/1e6
            waits.append(wait/1e6)
            paid+=submitted
            outstanding+=submitted-len(seen)
        paid_total+=paid
        delivered+=len(rows)
        stats = dict(model=m,mode=mode,rep=rep,arm=arm,paid=paid,mean=st.fmean(latency.values()),
                     wait_mean=st.fmean(waits),outstanding=outstanding,correct=correct)
        cells.append(stats)
        by_run[key][arm]=dict(**stats, latency=latency, selected=selected)
    assert (len(by_run),len(cells),delivered,paid_total)==(48,240,31680,317018)
    timing, drift = [], []
    for m,mode in product(SIZES, MODES):
        rounds=[by_run[m,mode,k] for k in range(1,9)]
        assert all(set(x)==set(ARMS) for x in rounds)
        assert all(list(x)==list(y)[::-1] for x,y in zip(rounds[::2],rounds[1::2]))
        for a,b in [('source-R','source-G'),('cross-R','cross-G'),
                    ('source-G','cross-G'),('source-R','cross-R'),
                    ('full','cross-G'),('full','source-R')]:
            timing.append(dict(model=m,mode=mode,**paired(rounds,pools,a,b)))
        mismatch = Counter(dict(frozen_G=0,frozen_R=0,full_G=0,full_R=0))
        for block in rounds:
            for arm,data in block.items():
                if arm=='full':
                    continue
                for q,j in data['selected'].items():
                    labels=pools[q]['labels'] if arm.endswith('G') else range(len(pools[q]['labels']))
                    mismatch['frozen_'+arm[-1]]+=labels[j]!=labels[refs[m,mode][q]]
                    mismatch['full_'+arm[-1]]+=labels[j]!=labels[block['full']['selected'][q]]
        # Table 10 compares each unordered pair of Full runs on the same question.
        # Comparisons share questions and rounds.
        pairs = list(combinations([r["full"]["selected"] for r in rounds], 2))
        mismatch.update(dict(full_pair_R=0, full_pair_G=0))
        for left, right in pairs:
            for q, pool in pools.items():
                i, j = left[q], right[q]
                mismatch["full_pair_R"] += i != j
                mismatch["full_pair_G"] += pool["labels"][i] != pool["labels"][j]
        drift.append(dict(model=m,mode=mode,n_per_contract=2*132*8,
                          n_full_pairs=len(pairs)*len(pools),**mismatch))
    return dict(requests=delivered,paid=paid_total,paired_rounds=len(by_run),
                rates={m:{mode:rates[m,mode] for mode in MODES} for m in SIZES},
                timing=timing,blocks=cells,drift=drift)


def plot_data(frozen,live):
    # These are the Copeland portions of Figures 3, 4 and 5.
    credit, scheduling, latency = [], [], []
    for m in SIZES:
        single = frozen['judges'][m]['dual']['source']
        credit.append(dict(label=('Copeland · ' if m=='7' else '   ')+m+'B',
                           entry=single['entry'],total=single['delta']))
    for row in live['timing']:
        m,mode = row['model'],row['mode']
        if row['A']=='source-R' and row['B']=='source-G':
            latency.append(dict(size=m,mode=mode,round_pct=row['round_pct'],pooled=row['mean_ratio_pct']))
        if mode=='dual' and row['A'].startswith('source') and row['B'].startswith('cross'):
            k=row['A'][-1]
            z=frozen['judges'][m]['dual']
            scheduling.append(dict(size=m,contract=k,calls=z['cross'][k]-z['source'][k],
                                   round_pct=[-s for s in row['round_pct']]))
    latency.sort(key=lambda x:(x['mode']=='dual',int(x['size'])))
    fourteen=[{k:b[k] for k in ('arm','rep','paid','mean','wait_mean')}
              for b in live['blocks'] if b['model']=='14' and b['mode']=='single' and b['arm'].startswith('source')]
    return dict(credit=credit,scheduling=scheduling,latency=latency,fourteen=fourteen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    dest = parser.parse_args().output
    if not __debug__:
        parser.error('Run with assertions enabled.')
    pools = load('pools')
    frozen_data, refs = frozen(pools)
    service = live(pools,refs,load('service'))
    result = dict(frozen=frozen_data,live=service,plot_data=plot_data(frozen_data,service))
    result['flow_crosscheck'] = dict(distinct_states=possible_by_flow.cache_info().misses,
                                     independent_tests=['Hall', 'win vectors', 'integral flow'])
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open('x') as f:
        json.dump(result,f,indent=2,allow_nan=False)
        f.write('\n')
    print('Verified 132 tournament pools, 240 service blocks, 31,680 deliveries and 317,018 judge calls.')


if __name__ == '__main__':
    main()
