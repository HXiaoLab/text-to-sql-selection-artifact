"""Account for every exact-SQL stop and saving on the original BIRD GradeSQL inputs."""
import argparse
import csv
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def audit(results):
    with gzip.open(ROOT / 'source/bird/inputs/evidence/capture.json.gz') as f:
        questions = json.load(f)
    with gzip.open(ROOT / 'a100/quality/data/grade-scores.jsonl.gz') as f:
        scores = {}
        for record in map(json.loads, f):
            assert record['q'] not in scores
            scores[record['q']] = record['scores']
    with (results / 'workloads/grade-questions.csv').open(newline='') as f:
        costs = list(csv.DictReader(f))
    assert len(questions) == len(scores) == len(costs) == 1534
    rows = []
    for q, (pool, cost) in enumerate(zip(questions, costs, strict=True)):
        assert int(cost['q']) == q == pool['q']
        tier = max(s['tier'] for s in pool['slots'])
        keys = list(dict.fromkeys(s['key'] for s in pool['slots'] if s['tier'] == tier))
        obs = {s['key']: s for s in scores[q]}
        assert len(obs) == len(scores[q]) and set(keys) == set(obs)
        assert all(obs[k]['hash'] == pool['inputs'][k]['hash'] for k in keys)
        v = [obs[k]['score'] for k in keys]
        m = len(v)
        assert m == int(cost['Full']) and all(0 <= x <= 1 for x in v)
        assert len(set(s['sql_hash'] for s in scores[q])) == m
        first_one = v.index(1) + 1 if 1 in v else None
        stop = 0 if m == 1 else (first_one or m)
        assert stop == int(cost['R']) and m - stop == int(cost['Full_minus_R'])
        if m == 1:
            reason = 'singleton'
        elif first_one is not None and first_one < m:
            reason = 'one_before_last'
        elif first_one == m:
            reason = 'one_at_last'
        else:
            reason = 'no_one'
        rows.append(dict(q=q, stratum=cost['stratum'], reason=reason, first_one=first_one,
                         Full=m, R=stop, saved=m-stop, zeros=v.count(0), ones=v.count(1),
                         interior=sum(0 < x < 1 for x in v), tied_max=int(v.count(max(v)) > 1)))
    totals = []
    for reason in ('singleton', 'one_before_last', 'one_at_last', 'no_one', 'all'):
        subset = [r for r in rows if reason in (r['reason'], 'all')]
        totals.append(dict(reason=reason, questions=len(subset), **{
            k: sum(r[k] for r in subset) for k in ('Full','R','saved','zeros','ones','interior','tied_max')}))
    total = totals[-1]
    quality = json.loads((results/'a100/quality.json').read_bytes())['GradeSQL']
    assert total['tied_max'] == quality['tied_for_highest_among_distinct_keys']['BIRD']
    assert total['Full'] == total['zeros'] + total['ones'] + total['interior']
    assert total['saved'] == totals[0]['saved'] + totals[1]['saved']
    assert sum(r['questions'] for r in totals[:-1]) == total['questions']
    return {'grade-endpoints': totals, 'grade-prefixes': rows}


def write(out, tables):
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        with (out / (name + '.csv')).open('x', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    if not __debug__:
        parser.error('Enable assertions.')
    args = parser.parse_args()
    write(args.output, audit(args.results))
    print('Checked source-order GradeSQL stops against the first exact upper-bound hit.')
