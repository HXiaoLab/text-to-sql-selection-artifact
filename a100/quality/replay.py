"""Reconstruct exhaustive EX and the cost of disambiguating texts on fixed scores."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import random
import numpy as np
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
DATA = HERE / 'data'
ROOT = HERE.parents[1]
SCHEDULES = ROOT / 'schedules'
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
    """Verify the eight-draw BIRD vote on the same interface used for work counts."""
    known = {x["q"]: x for x in lines(DATA / "vote-ex.jsonl.gz")}
    assert len(known) == 1534
    rng = random.Random(42)
    result = {}
    for pool in vote_replay.pools(ROOT):
        name, i, _, _, slots, _, _ = pool
        if name != "BIRD/OmniSQL-7B/8/spider":
            continue
        x = known.pop(i)
        assert x["panel"] == name
        decision = vote_replay.replay(pool, rng)[0]
        for arm, key in (("winner", "exhaustive_slot"), ("G", "G_pick"), ("R", "R_pick")):
            k = decision[key]
            assert x[arm] == (slots.index(k) if k >= 0 else -1)
        if x["ex"][0] is None:
            assert i == 701 and x["ex"] == [None]*8 and x["winner"] >= 0
            assert [s["ex"] for s in LONG["form"]] == [1]*8
            continue
        def ex(j):
            return x["ex"][j] if j >= 0 else 0
        result[i] = ex(x["winner"])
        assert result[i] == ex(x["G"]) == ex(x["R"])
    assert not known and sum(result.values()) == 1015
    return result, dict(BIRD=gold(list(result.values())))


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
            eligible = tier and (mode == 'G' or row['eligible'][s['text']])
            labels[k] = ('result', s['result']) if eligible else ('text', s['text'])
        odd = [k for k in keys if labels[k] != labels[keys[0]]]
        triggers[mode] = len(keys) >= 3 and len(odd) == 1
        order = odd + [k for k in keys if k != odd[0]] if triggers[mode] else keys
        bills[mode] = stop(keys, labels)
        bills[mode+'_first'] = stop(order, labels)
        if mode == "guard" and triggers[mode]:
            bills["last"] = stop([keys[-1]] + keys[:-1], labels)
        assert bills[mode+'_first'][0] <= bills[mode][0] + 1
    assert bills['G'][0] <= bills['guard'][0] <= bills['R'][0]
    return bills, triggers


def guarded_order(bird, triggers):
    """Resample databases and retain all arrivals, including the zero differences."""
    prior = set(json.loads((ROOT/"source/bird/inputs/prior600.json").read_bytes()))
    assert len(prior) == 600 and prior == {q["q"] for q in bird if q["prior600"]}
    totals = {k:sum(x[k] for x in triggers) for k in ("source", "exception", "last")}
    assert (len(triggers), *totals.values()) == (73, 167, 110, 187)
    arrivals = Counter(q["family"] for q in bird if q["q"] not in prior)
    held = [x for x in triggers if x["q"] not in prior]
    net = Counter()
    for x in held:
        net[x["db"]] += x["source"] - x["exception"]
    groups = [(arrivals[db], net[db]) for db in sorted(arrivals)]
    rng = random.Random(61201)
    samples = []
    for _ in range(20000):
        n, delta = map(sum, zip(*rng.choices(groups, k=len(groups))))
        samples.append(100*delta/n)
    low, high = np.percentile(samples, [2.5, 97.5]).tolist()
    n, delta = sum(arrivals.values()), sum(net.values())
    assert (len(held), n, delta) == (43, 934, 36)
    assert [round(x,2) for x in (100*delta/n, low, high)] == [3.85, 0.94, 7.83]
    heldout = dict(questions=n, triggers=len(held), net=delta, net_per100=100*delta/n,
                   db95_per100=[low, high], databases=len(groups), draws=20000, seed=61201)
    return dict(triggers=len(triggers), **totals, heldout=heldout, records=triggers)


def grade(lookup, voter):
    capture = ROOT / 'source/bird/inputs/evidence/capture.json.gz'
    with gzip.open(capture) as fp:
        bird = json.load(fp)
    for q in bird:
        q['eligible'] = [v['conservative'] for v in q['executions']]
    spider = list(lines(ROOT / 'a100/pointwise/data/gradesql.jsonl.gz'))
    triggers = []
    fresh = {q['q']: q['scores'] for q in lines(DATA / 'grade-scores.jsonl.gz')}
    assert len(bird) == len(fresh) == 1534 and len(spider) == 120
    quality = defaultdict(list)
    data = defaultdict(list)
    transfer = Counter()
    outcome = Counter()
    ties = Counter()
    for name, rows in [('bird', bird), ('spider', spider)]:
        for row in rows:
            i = row['q']
            audit = lookup.pop(('grade_'+name, str(i)))
            slots = row['slots']
            if name == 'bird':
                assert audit['hashes'] == [row['executions'][s['text']]['sql_hash'] for s in slots]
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
                assert audit["hashes"] == [row["sql_hashes"][s["text"]] for s in slots]
                panel = 'balanced' if row['role'] == 'natural' else 'competitive'
                tier = max(s['tier'] for s in slots)
                keys = {s['key'] for s in slots if s['tier'] == tier}
                scores = {k: p for k, p in zip(row['keys'], row['native'], strict=True) if k in keys}
            bills, active = certify(row, scores)
            if name == "bird" and active["guard"]:
                triggers.append(dict(q=i, db=row["family"], source=bills["guard"][0],
                                     exception=bills["guard_first"][0], last=bills["last"][0]))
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
    assert outcome == dict(rescued=53, harmed=53)
    assert transfer == dict(all_input_hashes=8458, top_tier_scores=7895, G_text_changes=211,
                            G_triggers=168, G_saved=142, G_added=35,
                            guard_triggers=73, guard_saved=73, guard_added=16)
    assert [(sum(quality[p]), len(quality[p])) for p in ('BIRD', 'balanced', 'competitive')] == [
        (1015, 1533), (70, 80), (30, 40)]
    return dict(EX={p: gold(bits) for p, bits in quality.items()}, BIRD_vs_vote=outcome,
                BIRD=transfer, guarded_order=guarded_order(bird,triggers), tied_for_highest_among_distinct_keys=ties,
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
    assert len(lookup) == 1654
    votes, vote_ex = vote()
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
    result = dict(vote=vote_ex, GradeSQL=grades, LEVER=lev,
                  credit=credit, extended_gold_BIRD=extended)
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")
    print('Verified BIRD voting, GradeSQL and LEVER, including 73 guarded order comparisons.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    if not __debug__:
        p.error('Keep Python assertions enabled.')
    main(p.parse_args().output)
