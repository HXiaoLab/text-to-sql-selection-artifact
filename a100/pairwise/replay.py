#!/usr/bin/env python3
"""Offline A100 Copeland / knockout replay on numeric pair and timing ledgers."""
import argparse
import gzip
import json
import random
from collections import Counter
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from statistics import fmean

import numpy as np


@lru_cache(None)
def edges(n):
    return tuple(combinations(range(n), 2))


@lru_cache(None)
def completions(n):
    """Enumerate the at most 1,024 completions once. Each bit indexes a world."""
    pairs = edges(n)
    left = [0] * len(pairs)
    winners = [0] * n
    for bits in range(1 << len(pairs)):
        wins = [0] * n
        for k, (a, b) in enumerate(pairs):
            if bits & (1 << k):
                wins[b] += 1
            else:
                wins[a] += 1
                left[k] |= 1 << bits
        winners[wins.index(max(wins))] |= 1 << bits
    return sum(winners), left, winners


def match_order(labels, cross):
    order = list(range(len(edges(len(labels)))))
    if cross:
        pairs = edges(len(labels))
        order.sort(key=lambda k: labels[pairs[k][0]] == labels[pairs[k][1]])
    return order


def prefixes(labels, seen, results):
    n = len(labels)
    possible, left, champions = completions(n)
    g = r = None
    for i in range(len(seen) + 1):
        viable = [c for c, mask in enumerate(champions) if possible & mask]
        assert viable
        if g is None and len({labels[c] for c in viable}) == 1:
            g = i
        if r is None and len(viable) == 1:
            r = i
        if i < len(seen):
            k = seen[i]
            a, b = edges(n)[k]
            assert results[k] in (a, b)
            possible &= left[k] if results[k] == a else ~left[k]
    return g, r, min(viable)


def knockout(labels, order, wins):
    first = None
    survivor = order[0]
    for i in range(len(order)):
        if first is None and all(labels[survivor] == labels[j] for j in order[i+1:]):
            first = i
        if i + 1 < len(order):
            survivor = wins[tuple(sorted([survivor, order[i+1]]))]
    return first, len(order) - 1


def champion(indices, wins):
    counts = Counter(wins[edge] for edge in combinations(indices, 2))
    return max(indices, key=lambda j: (counts[j], -j))


def canonical(pools, data):
    bills = {}
    counts = Counter()
    refs = {}
    for q, pool in pools.items():
        labels = pool['sqlite']
        n = len(labels)
        source = list(range(n))
        freq = sorted(source, key=lambda j: -pool['freq'][j])
        outcomes = data['canonical'][q]
        reverse = data['reverse'][q]
        wins = dict(zip(edges(n), outcomes, strict=True))
        assert all(win in e for e, win in wins.items())
        assert all(win in e for e, win in zip(edges(n), reverse, strict=True))
        ref = refs[q] = champion(source, wins)
        reps = [i for i, label in enumerate(labels) if i == labels.index(label)]
        reduced = champion(reps, wins)
        reversed_champion = champion(source, dict(zip(edges(n), reverse)))
        counts.update(dict(
            A=sum(a == c for a, c in zip(pool['A'], outcomes, strict=True)),
            B=sum(a != c for a, c in zip(pool['A'], outcomes)),
            removed_text_changes=int(reduced != ref),
            removed_result_changes=int(labels[reduced] != labels[ref]),
            reverse_pair_changes=sum(a != b for a, b in zip(outcomes, reverse)),
            reverse_text_changes=int(ref != reversed_champion),
            reverse_result_changes=int(labels[ref] != labels[reversed_champion])))
        for triple in combinations(source, 3):
            counts['triples'] += 1
            counts['cycles'] += len({wins[p] for p in combinations(triple, 2)}) == 3
        def add(name, g, r):
            assert 0 <= g <= r
            bills.setdefault(name, Counter()).update(dict(G=g, R=r, affected=int(g < r)))
        for key, order in [('source', source), ('frequency', freq)]:
            add('knockout-' + key, *knockout(labels, order, wins))
        for engine in ['sqlite', 'pg', 'duck']:
            for style in ['source', 'cross']:
                lab = pool[engine]
                g, r, candidate = prefixes(lab, match_order(lab, style == 'cross'), outcomes)
                assert candidate == ref
                add(engine + '-copeland-' + style, g, r)
    for row in bills.values():
        row['extra'] = row['R'] - row['G']
        row['premium_pct'] = 100 * row['extra'] / row['G']
    return dict(bills=bills, **counts), refs


def block_stats(pools, block, arm, ref, matrices):
    counts = Counter()
    times = []
    assert block['requests'].keys() == pools.keys()
    for q, req in block['requests'].items():
        labels = pools[q]['sqlite']
        order = match_order(labels, arm.startswith('cross'))
        paid = dict(req['paid'])
        seen = req['seen']
        assert len(paid) == len(req['paid']) and list(paid) == order[:len(paid)]
        assert len(set(seen)) == len(seen) and set(seen) <= paid.keys()
        assert all(w in edges(len(labels))[k] for k, w in paid.items())
        g, r, c = prefixes(labels, seen, paid)
        assert len(seen) == (len(order) if arm == 'full' else g if arm.endswith('G') else r)
        assert c == req['chosen']
        counts['paid'] += len(paid)
        counts['overshoot'] += len(paid) - len(seen)
        counts['text_changes'] += c != ref[q]
        counts['result_changes'] += labels[c] != labels[ref[q]]
        counts['deliveries'] += 1
        for k in seen:
            a, b = edges(len(labels))[k]
            if paid[k] != matrices[q][k]:
                counts['changed_observed'] += 1
                counts['cross_group_changes'] += labels[a] != labels[b]
        times.append(req['ns'] / 1e6)
    # All durations are relative to the same time origin within a block.
    last = max(row['end'] for row in block['requests'].values())
    return dict(**counts, mean_ms=fmean(times), p95_ms=float(np.quantile(times, .95)),
                requests_s=len(times)*1e9/last, offered_qps=block['offer'], **block['prefix'])


def paired_interval(pools, cells, a, b):
    """Paired by request, then average passes and resample database clusters."""
    by_db = [[] for _ in range(11)]
    for q, pool in pools.items():
        deltas = []
        for i in range(2):
            origin = 'apc-near-w2-r%d-' % i
            a_ms = cells[origin + a]['requests'][q]['ns'] / 1e6
            b_ms = cells[origin + b]['requests'][q]['ns'] / 1e6
            deltas.append(a_ms - b_ms)
        by_db[pool['cluster']].append(fmean(deltas))
    assert all(len(v) == 12 for v in by_db)
    # Cluster IDs follow lexicographic database-name order in the source audit.
    means = [fmean(v) for v in by_db]
    rng = random.Random(20261210)
    draws = [fmean(rng.choices(means, k=len(means))) for _ in range(10000)]
    return dict(ms=fmean(means), cluster95=np.quantile(draws, [.025, .975]).tolist())


def online(pools, data, refs):
    cells = data['blocks']
    assert len(cells) == 50
    runs = {}
    totals = {name: Counter() for name in ['G', 'R', 'full']}
    full_outcomes = {}
    for name, block in cells.items():
        prefix, load, width, rep, arm = name.split('-', 4)
        family = arm[-1] if arm != 'full' else 'full'
        stats = block_stats(pools, block, arm, refs, data['canonical'])
        totals[family].update({k: v for k, v in stats.items() if k in (
            'deliveries', 'paid', 'overshoot', 'text_changes', 'result_changes',
            'changed_observed', 'cross_group_changes')})
        runs.setdefault('-'.join([prefix, load, width, arm]), {})[rep] = stats
        if arm == 'full' and load == 'near' and width == 'w2':
            full_outcomes.setdefault(prefix, {})[rep] = {
                (q, k): w for q, req in block['requests'].items() for k, w in req['paid']}
    drift = {}
    for typ, outcomes in full_outcomes.items():
        a, b = outcomes['r0'], outcomes['r1']
        assert len(a) == len(b) == 1129
        drift[typ] = dict(repeat_disagreements=sum(a[k] != b[k] for k in a),
                          versus_canonical=[sum(data['canonical'][q][k] != x for (q, k), x in r.items())
                                            for r in (a, b)])
    summary = {}
    for name, reps in runs.items():
        assert set(reps) == {'r0', 'r1'}
        summary[name] = {k: fmean([reps['r0'][k], reps['r1'][k]])
                         for k in ['paid', 'overshoot', 'mean_ms', 'p95_ms', 'requests_s', 'hits', 'queries']}
        summary[name]['offered_qps'] = reps['r0']['offered_qps']
        summary[name]['pass_means_ms'] = [reps['r0']['mean_ms'], reps['r1']['mean_ms']]
    off = lambda arm: summary['nocache-near-w2-' + arm]['requests_s']
    return dict(two_run_means=summary, drift=drift, totals=totals,
                source_R_minus_source_G=paired_interval(pools, cells, 'source-R', 'source-G'),
                source_G_minus_cross_G=paired_interval(pools, cells, 'source-G', 'cross-G'),
                uncached_cross_G_throughput_gain_pct={arm: 100*(off('cross-G') / off(arm) - 1)
                                                       for arm in ('source-R', 'full')})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('Replay requires Python assertions enabled')
    ledger = json.loads(gzip.decompress(Path(__file__).with_name('ledger.json.gz').read_bytes()))
    pools = ledger['pools']
    assert len(pools) == 132 and sum(len(p['freq']) for p in pools.values()) == 605
    assert all(sum(p['freq']) == 5 for p in pools.values())
    # Sys-BIRD is a subset of Transfer-500. Verify each original text and its multiplicity.
    tape = Path(__file__).resolve().parents[2] / 'measurements/systems/schedules/bird-transfer.jsonl.gz'
    with gzip.open(tape, 'rt') as stream:
        archived = {str(q['id']): q for q in map(json.loads, stream)}
    for qid, pool in pools.items():
        counts = Counter(s['sha'] for s in archived[qid]['slots'])
        assert list(counts) == pool['text_sha256'] and list(counts.values()) == pool['freq']
    report = {}
    # Regression checks against the registered canonical and live panels.
    checks = {
        '7': ((657, 882, 619, 928), (139, 37, 10), (10, 25, 22)),
        '14': ((651, 871, 609, 918), (81, 37, 7), (9, 20, 22)),
        '32': ((628, 878, 567, 917), (88, 46, 7), (5, 8, 0)),
    }
    for model, (bills, changes, drift) in checks.items():
        data = ledger['judges'][model]
        replay, refs = canonical(pools, data)
        runs = online(pools, data, refs)
        assert replay['A'] + replay['B'] == 1129 and replay['triples'] == 1065
        assert [runs['totals'][key]['deliveries'] for key in ('full', 'G', 'R')] == [1320, 2640, 2640]
        assert tuple(replay['bills']['sqlite-copeland-' + order][arm]
                     for order in ['source', 'cross'] for arm in ['G', 'R']) == bills
        assert (replay['cycles'], replay['removed_text_changes'], replay['removed_result_changes']) == changes
        assert tuple(runs['totals'][arm]['result_changes' if arm == 'G' else 'text_changes']
                     for arm in ['full', 'R', 'G']) == drift
        report[model + 'B'] = dict(canonical=replay, online=runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(report, out, indent=2, sort_keys=True, allow_nan=False)
        out.write('\n')
    print('A100 pairwise: verified 3 canonical matrices, 150 timed blocks and 19,800 deliveries.')


if __name__ == '__main__':
    main()
