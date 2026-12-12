"""Rebuild 1,534 GradeSQL decisions and tally the archived syntax audit."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import runpy
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT / 'source/bird/inputs'
QUALITY = ROOT / 'a100/quality'
PREDICTIONS = json.loads((SOURCE / 'sources.json').read_bytes())['files']['preds.json']
CLASSES = ('spacing_or_comments', 'unquoted_case', 'same_tree', 'alias_form',
           'different_tree', 'unclassified')
FLAGS = ('predicate', 'source_or_join', 'group_aggregate_distinct',
         'projection', 'order_or_limit', 'other')
PARSER = '30.31.0'
VERSION = dict(predictions_sha256=PREDICTIONS, sqlglot=PARSER, dialect='sqlite')


def decisions(row, scores):
    """Independent source-order check. Unknown inputs can beat any earlier score below 1."""
    slots = row['slots']
    tier = max(s['tier'] for s in slots)
    first = {}
    for j, s in enumerate(slots):
        if s['tier'] == tier:
            first.setdefault(s['key'], j)
    keys = list(first)
    assert keys and set(keys) == set(scores)
    assert all(0 <= score <= 1 for score in scores.values())
    # The earliest position wins a tie, even if the same input occurs again.
    full = max(first.values(), key=lambda j: (scores[slots[j]['key']], -j))
    answer = {}
    leader = None
    for seen in range(len(keys) + 1):
        possible = [] if leader is None else [leader]
        if leader is None or scores[leader] < 1:
            possible.extend(keys[seen:])
        live = [first[k] for k in possible]
        assert full in live
        # Failures are SQL-specific and never made interchangeable by a shared failure.
        labels = {slots[j]['result' if tier else 'text'] for j in live}
        if len(labels) == 1:
            answer.setdefault('G', (seen, live[0]))
        if len(live) == 1:
            answer['R'] = (seen, live[0])
            assert live[0] == full
            return full, answer
        k = keys[seen]
        if leader is None or scores[k] > scores[leader]:
            leader = k
    raise AssertionError('No winner at exhaustion')


def sql_hash(sql):
    return hashlib.sha256(sql.encode('utf-8')).hexdigest()


def substitutions(predictions=None):
    """Pair by question ID and verify all retained SQL and score identities."""
    certify = runpy.run_path(str(QUALITY / 'replay.py'))['certify']
    with gzip.open(SOURCE / 'evidence/capture.json.gz') as f:
        bird = json.load(f)
    with gzip.open(QUALITY / 'data/grade-scores.jsonl.gz') as f:
        entries = [json.loads(line) for line in f]
    by_q = {r['q']: r['scores'] for r in entries}
    roster = [json.loads(s) for s in (SOURCE / 'roster.jsonl').read_bytes().splitlines()]
    assert len(bird) == len(roster) == len(entries) == len(by_q) == 1534
    if predictions is not None:
        assert len(predictions) == len(bird)
    pairs = []
    costs = Counter()
    for i, (row, r) in enumerate(zip(bird, roster, strict=True)):
        assert i == row['q'] == r['q'] and r['family'] == row['family']
        slots = row['slots']
        hashes = [row['executions'][s['text']]['sql_hash'] for s in slots]
        assert len(hashes) == 8 and hashes == r['slots_sha256']
        if predictions is not None:
            assert [sql_hash(s) for s in predictions[i]['pred_sqls']] == hashes
        scores = {}
        for v in by_q[i]:
            k = v['key']
            assert k not in scores and v['hash'] == row['inputs'][k]['hash']
            assert {hashes[j] for j, s in enumerate(slots) if s['key'] == k} == {v['sql_hash']}
            scores[k] = v['score']
        full, answer = decisions(row, scores)
        row['eligible'] = [e['conservative'] for e in row['executions']]
        official, _ = certify(row, scores)
        for name in ('R', 'G'):
            assert answer[name] == official[name]
            costs[name] += answer[name][0]
        costs['Full'] += len(scores)
        g = answer['G'][1]
        if hashes[full] != hashes[g]:
            assert slots[full]['tier'] == slots[g]['tier'] > 0
            assert slots[full]['result'] == slots[g]['result']
            a, b = (row['executions'][slots[j]['text']] for j in (full, g))
            assert a['result_hash'] == b['result_hash'] and a['result_hash']
            pairs.append(dict(q=i, full=full, g=g, full_hash=hashes[full], g_hash=hashes[g]))
    assert costs == dict(Full=7895, R=3890, G=2018) and len(pairs) == 211
    return pairs


def tally(records, pairs):
    kinds, primary, overlap = Counter(), Counter(), Counter()
    examples = {}
    for record, pair in zip(records, pairs, strict=True):
        category, flags = record['category'], record['flags']
        assert record == dict(pair, category=category, flags=flags)
        assert category in CLASSES and [x for x in FLAGS if x in flags] == flags
        assert bool(flags) == (category == 'different_tree')
        assert 'other' not in flags or flags == ['other']
        kinds[category] += 1
        examples.setdefault(category, pair['q'])
        if flags:
            primary[flags[0]] += 1
            overlap.update(flags)
            examples.setdefault(flags[0], pair['q'])
    assert sum(kinds.values()) == len(pairs) == 211
    assert sum(primary.values()) == kinds['different_tree']
    return dict(questions=1534, changed=len(pairs), unchanged=1534-len(pairs),
                categories={k: kinds[k] for k in CLASSES},
                primary={k: primary[k] for k in FLAGS},
                overlapping={k: overlap[k] for k in FLAGS},
                first_question=examples)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error('Run with Python assertions enabled.')
    audit = json.loads((HERE / 'audit.json').read_bytes())
    records = audit.pop('records')
    assert audit == VERSION
    result = tally(records, substitutions())
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / 'summary.json').open('x', encoding='utf-8') as out:
        json.dump(result, out, indent=2)
        out.write('\n')
    with (args.output / 'pairs.csv').open('x', encoding='utf-8', newline='') as out:
        w = csv.writer(out, lineterminator='\n')
        w.writerow(('q', 'full', 'g', 'category', 'primary', *FLAGS))
        for x in records:
            flags = x['flags']
            w.writerow((x['q'], x['full'], x['g'], x['category'],
                        flags[0] if flags else '', *(int(k in flags) for k in FLAGS)))
    print('Verified all 1,534 GradeSQL decisions and tallied 211 SQL substitutions.')


if __name__ == '__main__':
    main()
