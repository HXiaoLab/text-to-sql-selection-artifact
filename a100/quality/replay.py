"""Reconstruct exhaustive EX and the cost of disambiguating texts on fixed scores."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import random
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
DATA = HERE / 'data'
ROOT = HERE.parents[1]
SCHEDULES = ROOT / 'measurements/systems/schedules'
sys.path.insert(0, str(SCHEDULES))
import approximate
import bounds
import vote_replay
from common import lines

META = json.loads((DATA / 'provenance.json').read_bytes())
LONG = META['extended_gold']


def gold(bits):
    assert bits and set(bits) <= {0, 1}
    return dict(correct=sum(bits), n=len(bits), EX_pct=round(100 * sum(bits) / len(bits), 4))


def split(bills):
    """Split on whether settling the rows requires a paid call, never on EX."""
    zero = [(g, r) for g, r in bills if not g]
    paid = [(g, r) for g, r in bills if g]
    assert all(0 <= g <= r for g, r in bills)

    def section(group):
        g = sum(a for a, _ in group)
        r = sum(b for _, b in group)
        return dict(n=len(group), G=g, R=r, extra=r-g,
                    premium_pct=round(100*(r-g)/g, 5) if g else None,
                    affected=sum(a < b for a, b in group))
    return dict(all=section(bills), entry=section(zero), contested=section(paid))


def vote():
    known = {(x['panel'], x['q']): x for x in lines(DATA / 'vote-ex.jsonl.gz')}
    assert len(known) == 2147 + 2 * 1534
    rng = random.Random(42)
    results = defaultdict(dict)
    for pool in vote_replay.pools(ROOT):
        name, q, _, _, slots, _, _ = pool
        if name.startswith('TableQA/'):
            break
        if name not in ('Spider/OmniSQL-7B/8', 'BIRD/OmniSQL-7B/8/spider',
                        'BIRD/OmniSQL-7B/8/bird'):
            continue
        panel = 'Spider' if name.startswith('Spider/') else name.split('/')[-1]
        i = q - 1 if panel == 'Spider' else q
        x = known.pop((name, i))
        decision = vote_replay.replay(pool, rng)[0]
        for arm, key in (('winner', 'exhaustive_slot'), ('G', 'G_pick'), ('R', 'R_pick')):
            k = decision[key]
            assert x[arm] == (slots.index(k) if k >= 0 else -1)
        if x['ex'][0] is None:
            assert panel != 'Spider' and i == 701 and x['ex'] == [None] * 8
            extra = [s['ex'] for s in LONG['raw' if panel == 'bird' else 'form']]
            assert extra == [1] * 8 and x['winner'] >= 0
            continue
        def ex(j):
            return x['ex'][j] if j >= 0 else 0
        y = ex(x['winner'])
        assert y == ex(x['G']) == ex(x['R'])
        results[panel][i] = y
    assert not known and results['spider'] == results['bird']
    assert sum(results['Spider'].values()) == 1830 and sum(results['bird'].values()) == 1015
    return results['bird'], dict(Spider=gold(list(results['Spider'].values())),
                                 BIRD=gold(list(results['spider'].values())))


def flash(lookup):
    seals = json.loads((ROOT / 'source/flash/cross_source/slot-sha256.json').read_bytes())
    tape = list(lines(ROOT / 'tapes/flash.jsonl.gz'))
    out = {}
    for name, panel in [('qwen', 'DPC'), ('luthor', 'Luthor'), ('omni', 'Spider2Lite')]:
        bits = []
        for seal, q in zip(seals[name], [r for r in tape if r['panel'] == name], strict=True):
            key = 'flash_' + name, str(seal['id']).split(':')[-1]
            qa = lookup.pop(key)
            assert seal['hashes'] == qa['hashes']
            counts = Counter(q['native'])
            reps = [(counts[k] * (1 if len(q['scores']) == 1 else p), counts[k], -k) for k, p in q['scores']]
            w = -max(reps)[2] if reps else 0
            bits.append(qa['ex'][w])
        out[panel] = gold(bits)
    assert [(s['correct'], s['n']) for s in out.values()] == [(388, 480), (26, 28), (4, 32)]
    return out


def certify(row, scores):
    """Reveal one best-tier key at a time. Unknown scores range over [0,1]."""
    slots = row['slots']
    tier = max(s['tier'] for s in slots)
    first = {}
    for j, slot in enumerate(slots):
        if slot['tier'] == tier:
            first.setdefault(slot['key'], j)
    keys = list(first)
    assert set(keys) == set(scores) and all(0 <= p <= 1 for p in scores.values())
    reference = max(keys, key=scores.get)

    def stop(order, labels):
        known = {}
        for t in range(len(order)+1):
            # Favor each key in turn, preserving earliest-source priority on ties.
            live = [k for k in keys if max(keys, key=lambda j: known.get(j, int(j == k))) == k]
            assert reference in live
            if len({labels[k] for k in live}) == 1:
                return t, first[live[0]]
            k = order[t]
            known[k] = scores[k]
        raise AssertionError('Exhaustive scores failed to determine the winner')

    bills = {'R': stop(keys, {k: k for k in keys})}
    assert bills['R'][1] == first[reference]
    triggers = {}
    for mode in ('G', 'guard'):
        labels = {}
        for k, j in first.items():
            s = slots[j]
            eligible = tier and (mode == 'G' or row['executions'][s['text']]['conservative'])
            labels[k] = ('result', s['result']) if eligible else ('text', s['text'])
        odd = [k for k in keys if labels[k] != labels[keys[0]]]
        triggers[mode] = len(keys) >= 3 and len(odd) == 1
        order = odd + [k for k in keys if k != odd[0]] if triggers[mode] else keys
        bills[mode] = stop(keys, labels)
        bills[mode+'_first'] = stop(order, labels)
        assert bills[mode+'_first'][0] <= bills[mode][0] + 1
    assert bills['G'][0] <= bills['guard'][0] <= bills['R'][0]
    return bills, triggers


def grade(lookup, voter):
    capture = ROOT / 'new/bird-purchase-order/evidence/capture.json.gz'
    with gzip.open(capture) as fp:
        bird = json.load(fp)
    with gzip.open(capture.with_name('paired.json.gz')) as fp:
        overlap = {x['q']: x for x in json.load(fp) if x['union_trigger']}
    assert len(overlap) == 180
    old_audit = Counter()
    spider = json.loads((ROOT / 'new/gradesql-7b/evidence/ledger.json').read_bytes())
    native = {q['q']: q for q in lines(ROOT / 'a100/pointwise/data/gradesql.jsonl.gz')}
    fresh = {q['q']: q['scores'] for q in lines(DATA / 'grade-scores.jsonl.gz')}
    assert len(bird) == len(fresh) == 1534 and len(spider) == len(native) == 120
    quality = defaultdict(list)
    data = defaultdict(list)
    transfer = Counter()
    outcome = Counter()
    ties = Counter()
    for name, rows in [('bird', bird), ('spider', spider)]:
        for row in rows:
            i = row['q']
            audit = lookup.pop(('grade_'+name, str(i)))
            slots, obs = row['slots'], row['executions']
            assert audit['hashes'] == [obs[s['text']]['sql_hash'] for s in slots]
            if name == 'bird':
                panel = 'BIRD'
                transfer['all_input_hashes'] += len(row['inputs'])
                for v in fresh[i]:
                    k = v['key']
                    assert v['hash'] == row['inputs'][k]['hash']
                    assert v['seed'] == int(v['hash'][:8], 16) % 2147483647
                    assert all(v['sql_hash'] == audit['hashes'][j]
                               for j, s in enumerate(slots) if s['key'] == k)
                scores = {s['key']: s['score'] for s in fresh[i]}
                assert len(scores) == len(fresh[i])
                transfer['top_tier_scores'] += len(scores)
            else:
                z = native[i]
                panel = 'balanced' if z['role'] == 'natural' else 'competitive'
                assert slots == z['slots']
                tier = max(s['tier'] for s in slots)
                keys = {s['key'] for s in slots if s['tier'] == tier}
                scores = {k: p for k, p in zip(z['keys'], z['native'], strict=True) if k in keys}
            bills, active = certify(row, scores)
            if name == 'spider':
                old = {s['key']: s['score'] for s in row['verifications'] if s['key'] in scores}
                assert certify(row, old)[0]['R'][1] == bills['R'][1]
            elif i in overlap:
                prior = overlap[i]
                old_audit['pools'] += 1
                assert prior['reference_slot'] == bills['R'][1]
                for k, score in zip(prior['source_order'], prior['scores_in_source_order'], strict=True):
                    old_audit['scores'] += 1
                    old_audit['numeric_changes'] += scores[k] != score
                for key, ep in [('G', 'materialized'), ('guard', 'guarded')]:
                    earlier = prior['endpoints'][ep]
                    assert bills[key] == (earlier['source_calls'], earlier['source_slot'])
                    assert bills[key+'_first'] == (earlier['new_calls'], earlier['new_slot'])
            w = bills['R'][1]
            ties[panel] += sum(s == max(scores.values()) for s in scores.values()) > 1
            ex = audit['ex']
            for key in ('G', 'guard'):
                data[panel, key].append((bills[key][0], bills['R'][0]))
                if name == 'bird' and active[key]:
                    net = bills[key][0] - bills[key+'_first'][0]
                    transfer[key+'_triggers'] += 1
                    transfer[key+'_saved'] += max(net, 0)
                    transfer[key+'_added'] += max(-net, 0)
            if name == 'bird':
                transfer['G_text_changes'] += audit['hashes'][w] != audit['hashes'][bills['G'][1]]
            if ex[w] is None:
                assert name == 'bird' and i == 701 and ex == [None]*8
                assert audit['hashes'] == [s['sha'] for s in LONG['raw']]
                assert all(s['ex'] for s in LONG['raw'])
                continue
            assert all(ex[j] == ex[w] for _, j in bills.values())
            quality[panel].append(ex[w])
            if name == 'bird':
                outcome['rescued'] += ex[w] > voter[i]
                outcome['harmed'] += ex[w] < voter[i]
    assert old_audit == dict(pools=180, scores=977, numeric_changes=31)
    old_audit.update(winner_changes=0, source_or_exception_bill_changes=0)
    assert outcome == dict(rescued=53, harmed=53)
    assert transfer == dict(all_input_hashes=8458, top_tier_scores=7895, G_text_changes=211,
                            G_triggers=168, G_saved=142, G_added=35,
                            guard_triggers=73, guard_saved=73, guard_added=16)
    assert [(sum(quality[p]), len(quality[p])) for p in ('BIRD', 'balanced', 'competitive')] == [
        (1015, 1533), (70, 80), (30, 40)]
    return dict(EX={p: gold(bits) for p, bits in quality.items()}, BIRD_vs_vote=outcome,
                BIRD=transfer, overlap_audit=old_audit, tied_for_highest_among_distinct_keys=ties,
                costs={p: {k: split(data[p, k]) for k in ('G', 'guard')} for p in quality})


def lever():
    shared_ids = set(META['panel_ids'])
    assert len(shared_ids) == 132
    bills = defaultdict(list)
    observations = defaultdict(list)
    for panel in ('Spider', 'BIRD'):
        questions = approximate.questions(ROOT, SCHEDULES/'bird-transfer.jsonl.gz',
                                          SCHEDULES/'spider-gold.jsonl.gz', panel)
        for q, db, ex, status in questions:
            v, winner, stops, _ = approximate.paths(q, bounds)
            scopes = [panel]
            if panel == 'BIRD' and q['question'] in shared_ids:
                scopes.append('BIRD132')
            for name in scopes:
                bills[name].append((stops['G'][0], stops['R'][0]))
            if status != 'ok':
                assert panel == 'BIRD' and q['question'] == 701 and set(ex) == {None}
                assert META['transfer_ex'][winner] == 1 and winner == 0
                continue
            assert ex[winner] == ex[stops['G'][1]] == ex[stops['R'][1]]
            ok = [s['status'] == 'ok' for s in q['slots']]
            first = max(v.source, key=ok.__getitem__)
            groups = Counter(v.labels['G'])
            selected = max(v.source, key=lambda j: (ok[j], groups[v.labels['G'][j]], -j))
            for name in scopes:
                observations[name].append(dict(best=ex[winner], first=ex[0], executable=ex[first],
                                               vote=ex[selected], oracle=max(ex),
                                               mixed=int(max(ex) != min(ex)), all_correct=min(ex),
                                               all_wrong=1-max(ex)))
    result = {}
    for name, rows in observations.items():
        result[name] = dict(EX=gold([r['best'] for r in rows]), costs=split(bills[name]),
                            counts={k: sum(r[k] for r in rows) for k in rows[0]})
    assert result['BIRD132']['counts'] == dict(best=58, first=44, executable=54, vote=53,
                                              oracle=70, mixed=48, all_correct=22, all_wrong=62)
    assert result['Spider']['EX'] == dict(correct=840, n=1032, EX_pct=81.3953)
    assert result['BIRD']['EX'] == dict(correct=241, n=499, EX_pct=48.2966)
    return result


def main(out):
    assert LONG['question'] == 701 and LONG['verified_via_independent_scan']
    assert LONG['old_cutoff_s'] == 120 < LONG['extended_s'] < LONG['extended_cutoff_s']
    lookup = {(x['panel'], str(x['q'])): x for x in lines(DATA / 'slot-ex.jsonl.gz')}
    assert len(lookup) == 2194
    votes, vote_ex = vote()
    flash_ex = flash(lookup)
    grades = grade(lookup, votes)
    assert not lookup
    lev = lever()
    sources = [('LEVER · Spider', lev['Spider']['costs']),
               ('GradeSQL · BIRD', grades['costs']['BIRD']['G']),
               ('with guard', grades['costs']['BIRD']['guard']),
               ('Spider · balanced', grades['costs']['balanced']['G']),
               ('competitive', grades['costs']['competitive']['G'])]
    credit = [dict(label=k, entry=v['entry']['extra'], total=v['all']['extra']) for k, v in sources]
    assert [(x['entry'], x['total']) for x in credit] == [
        (396, 610), (1727, 1872), (997, 1061), (55, 57), (0, 3)]
    extended = {}
    for key, x in [('vote', vote_ex['BIRD']), ('GradeSQL', grades['EX']['BIRD']),
                   ('LEVER_transfer', lev['BIRD']['EX'])]:
        extended[key] = dict(correct=x['correct']+1, n=x['n']+1)
    result = dict(vote=vote_ex, Flash=flash_ex, GradeSQL=grades, LEVER=lev,
                  credit=credit, extended_gold_BIRD=extended)
    out.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False)+'\n')
    print('Checked vote, Flash, GradeSQL and LEVER execution labels, source-order bills and entry splits.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    if not __debug__:
        p.error('Keep Python assertions enabled.')
    main(p.parse_args().output)
