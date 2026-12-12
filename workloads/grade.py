"""Partition the BIRD GradeSQL workload before revealing any score."""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
import runpy
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
QUALITY = ROOT / 'a100/quality'
BIRD = ROOT / 'source/bird/inputs'
STRATA = ('single', 'unanimous', 'distinct', 'mixed')
MEASURES = ('Full', 'R', 'G', 'Full_minus_R', 'R_minus_G', 'strict_gap', 'sql_changes')
SUMMARY = ('stratum', 'questions', *MEASURES)
DETAIL = ('q', 'database', 'stratum', 'tier', 'eligible_positions', 'm', 'g',
          'full_position', 'g_position', *MEASURES)


def structure(row, roster):
    """Keep the first eligible source position of each distinct scoring input."""
    slots, inputs, executions = row['slots'], row['inputs'], row['executions']
    assert row['family'] == roster['family'] and len(slots) == 8
    assert {s['key'] for s in slots} == set(range(len(inputs)))
    assert {s['text'] for s in slots} == set(range(len(executions)))
    assert all(k == v['key'] for k, v in enumerate(inputs))
    assert len({v['hash'] for v in inputs}) == len(inputs)
    assert len({x['sql_hash'] for x in executions}) == len(executions)
    # Validate the recorded priority order independently from execution status and count.
    for t, x in enumerate(executions):
        assert t == x['text']
        assert bool(x['result_hash']) == (x['error'] is None)
        tier = 0 if x['error'] is not None else (2 if x['rows'] > 0 else 1)
        assert x['tier'] == tier
    for s, h in zip(slots, roster['slots_sha256'], strict=True):
        x = executions[s['text']]
        assert (s['tier'], s['result'], h) == (x['tier'], x['result'], x['sql_hash'])
    # Check both directions of the mapping even for ineligible candidates.
    for s in slots:
        for t in slots:
            if (s['key'] == t['key']) != (s['text'] == t['text']):
                raise ValueError(f"Question {row['q']} has a non-bijective SQL/input mapping")
    tier = max(s['tier'] for s in slots)
    eligible = [j for j, s in enumerate(slots) if s['tier'] == tier]
    first = {}
    for j in eligible:
        first.setdefault(slots[j]['key'], j)
    positions = tuple(first.values())
    alternatives = [executions[slots[j]['text']] for j in positions]
    # An execution failure permits no substitution. All failures therefore remain distinct.
    groups = tuple(x['result_hash'] if tier else x['sql_hash'] for x in alternatives)
    if tier:
        for a, x in enumerate(alternatives):
            for b, y in enumerate(alternatives):
                assert (groups[a] == groups[b]) == (x['result'] == y['result'])
    m, g = len(positions), len(set(groups))
    assert 1 <= g <= m <= len(eligible) <= 8
    kind = 'single' if m == 1 else 'unanimous' if g == 1 else 'distinct' if g == m else 'mixed'
    detail = dict(q=row['q'], database=row['family'], stratum=kind, tier=tier,
                  eligible_positions=len(eligible), m=m, g=g)
    return detail, positions, groups


def replay(row, partition, records, certify):
    data, positions, groups = partition
    keys = [row['slots'][j]['key'] for j in positions]
    scores = {v['key']: v['score'] for v in records}
    assert set(keys) == scores.keys() and len(scores) == len(records)
    for v in records:
        k = v['key']
        assert 0 <= v['score'] <= 1 and v['hash'] == row['inputs'][k]['hash']
        j = positions[keys.index(k)]
        assert v['sql_hash'] == row['executions'][row['slots'][j]['text']]['sql_hash']
    m = data['m']
    values = [scores[k] for k in keys]
    full = max(range(m), key=values.__getitem__)
    # In source order, the leader can win with all unseen scores zero. Until it
    # scores one, each unseen input can win by scoring one with the others zero.
    stops = {}
    for n in range(m+1):
        possible = []
        if n:
            leader = max(range(n), key=values.__getitem__)
            possible.append(leader)
        if not n or values[leader] < 1:
            possible.extend(range(n, m))
        assert full in possible
        if len({groups[i] for i in possible}) == 1:
            stops.setdefault('G', (n, positions[possible[0]]))
        if len(possible) == 1:
            stops['R'] = (n, positions[possible[0]])
            break
    # Cross-check both the stopping times and the delivered positions using the
    # original per-key endpoint test. The unguarded G comparison is the target.
    row['eligible'] = [x['conservative'] for x in row['executions']]
    original, _ = certify(row, scores)
    assert all(stops[arm] == original[arm] for arm in ('R', 'G'))
    r, i = stops['R']
    g, j = stops['G']
    assert i == positions[full] and groups[full] == groups[positions.index(j)]
    assert 0 <= g <= r <= m and (i == j or r > g)
    assert (g == 0) == (data['g'] == 1)
    assert (r == 0) == (m == 1)
    if data['g'] == m:
        assert r == g
    if r > g:
        assert groups[-1] in groups[:-1]
    return dict(data, full_position=i, g_position=j, Full=m, R=r, G=g,
                Full_minus_R=m-r, R_minus_G=r-g, strict_gap=int(r > g), sql_changes=int(i != j))


def aggregate(kind, rows):
    return dict(stratum=kind, questions=len(rows), **{k: sum(r[k] for r in rows) for k in MEASURES})


def table(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def verify(results, rows, summary):
    total = summary[-1]
    assert all(sum(s[k] for s in summary[:-1]) == total[k] for k in SUMMARY[1:])
    assert total['questions'] == 1534 and rows[701]['q'] == 701
    assert len({r['database'] for r in rows}) == 11
    assert Counter(r['tier'] for r in rows) == {0: 6, 1: 34, 2: 1494}
    assert sum(r['eligible_positions'] for r in rows) == 11632
    for path in ('paper/table-02-work.csv', 'checks/work.csv'):
        ref, = [v for v in table(results/path) if v['selector'] == 'GradeSQL' and v['panel'] == 'BIRD']
        assert ref['schedule'] == 'source order' and ref['unit'] == 'verifier score'
        assert all(total[k] == int(ref[k]) for k in ('questions', *MEASURES[:5]))
    quality = json.loads((results/'a100/quality.json').read_bytes())['GradeSQL']
    assert quality['BIRD']['top_tier_scores'] == total['Full']
    assert quality['BIRD']['G_text_changes'] == total['sql_changes']
    for name, selected in [('all', rows), ('entry', [r for r in rows if r['G'] == 0]),
                           ('contested', [r for r in rows if r['G'] > 0])]:
        data = aggregate(name, selected)
        baseline = quality['costs']['BIRD']['G'][name]
        assert [data[k] for k in ('questions','R','G','R_minus_G','strict_gap')] == [
            baseline[k] for k in ('n','R','G','extra','affected')]
    assert [(r['q'], r['full_position'], r['g_position']) for r in rows if r['sql_changes']] == [
        (int(r['q']), int(r['full']), int(r['g'])) for r in table(results/'changes/pairs.csv')]


def write(path, fields, rows):
    with path.open('x', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fields, lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Enable Python assertions.')
    with gzip.open(BIRD/'evidence/capture.json.gz') as f:
        bird = json.load(f)
    roster = [json.loads(r) for r in (BIRD/'roster.jsonl').read_bytes().splitlines()]
    assert len(bird) == len(roster) == 1534
    partitions = []
    for i, (row, r) in enumerate(zip(bird, roster, strict=True)):
        assert row['q'] == i == r['q']
        partitions.append(structure(row, r))
    assert sum(len(q['inputs']) for q in bird) == 8458
    with gzip.open(QUALITY/'data/grade-scores.jsonl.gz') as f:
        records = list(map(json.loads, f))
    scores = {k['q']: k['scores'] for k in records}
    assert len(records) == len(scores) == len(bird)
    certify = runpy.run_path(str(QUALITY/'replay.py'))['certify']
    rows = [replay(q, p, scores[q['q']], certify) for q, p in zip(bird, partitions, strict=True)]
    summary = [aggregate(k, [r for r in rows if r['stratum'] == k]) for k in STRATA]
    summary.append(aggregate('all', rows))
    verify(args.results, rows, summary)
    args.output.mkdir(parents=True, exist_ok=True)
    write(args.output/'grade.csv', SUMMARY, summary)
    write(args.output/'grade-questions.csv', DETAIL, rows)
    print('Verified 1,534 GradeSQL lists, 7,895 eligible inputs and the original stopping decisions.')


if __name__ == '__main__':
    main()
