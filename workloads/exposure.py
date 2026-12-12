"""Count BIRD lists whose lexicographic comparison order changes before any judgment."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
from itertools import combinations
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[1]
BIRD = ROOT / 'source/bird/inputs'
SNAP = ROOT / 'source/snapshots'
STRATA = ('single', 'unanimous', 'distinct', 'mixed')


def describe(panel, q, db, slots):
    """A slot contains the SQL digest, success flag and complete result digest."""
    seen = {}
    for pos, (sql, ok, result) in enumerate(slots):
        assert len(sql) == 64 and (not ok or len(result) == 64)
        if sql in seen:
            assert seen[sql][1:] == (ok, result)
        else:
            seen[sql] = (pos, ok, result)
    keys = [('result', result) if ok else ('failure', sql)
            for sql, (_, ok, result) in seen.items()]
    labels = [keys.index(k) for k in keys]
    m, g = len(labels), len(set(labels))
    success = sum(ok for _, ok, _ in seen.values())
    assert 1 <= g <= m <= len(slots)
    kind = 'single' if m == 1 else 'unanimous' if g == 1 else 'distinct' if g == m else 'mixed'
    source = list(combinations(range(m), 2))
    within = [labels[i] == labels[j] for i, j in source]
    cross = [p for p, same in zip(source, within, strict=True) if not same]
    cross.extend(p for p, same in zip(source, within, strict=True) if same)
    changed = int(source != cross)
    assert changed == int(any(a and not b for a, b in zip(within, within[1:])))
    assert not changed or kind == 'mixed'
    return dict(panel=panel, question=q, database=db, draws=len(slots), m=m, g=g,
                successful=success, all_success=int(success == m), stratum=kind,
                changed_schedule=changed,
                first_positions=' '.join(str(v[0]) for v in seen.values()),
                groups=' '.join(map(str, labels)))


def mini():
    # Reconstruct the same 132 memberships, candidate indices and Mini-Dev groups
    # as the snapshot audit. Never substitute its Full Dev labels in this comparison.
    checks = runpy.run_path(str(SNAP / 'check.py'))
    tape = json.loads(gzip.decompress((SNAP / 'full-dev.json.gz').read_bytes()))
    audit, candidates = checks['audit'](checks['sample'](), tape)
    selected = {r['question']: r for r in audit}
    groups = defaultdict(list)
    for c in candidates:
        assert c['index'] == len(groups[c['question']])
        groups[c['question']].append(c['mini_group'])
    with gzip.open(ROOT / 'schedules/bird-transfer.jsonl.gz', 'rt') as f:
        records = sorted(map(json.loads, f), key=lambda r: r['id'])
    assert len(records) == len({r['id'] for r in records}) == 500
    assert set(selected) == set(groups) <= {r['id'] for r in records}
    for r in records:
        q = r['id']
        assert len(r['slots']) == 5
        panel = 'DPC-132' if q in selected else 'DPC-368'
        row = describe(panel, q, r['db'], [(s['sha'], s['status'] == 'ok', s['ord']) for s in r['slots']])
        if q in selected:
            a = selected[q]
            assert (row['database'], row['m'], row['g'], row['all_success']) == (
                a['db'], a['distinct'], a['mini_groups'], a['mini_all_ok'])
            assert list(map(int, row['groups'].split())) == groups[q]
        yield row


def dev():
    # The execution roster includes all distinct SQL, even if a verifier would
    # exclude them. Do not use vote classes or the emitted/formatter identity.
    data = gzip.decompress((BIRD / 'evidence/capture.json.gz').read_bytes())
    assert hashlib.sha256(data).hexdigest() == '3fc6235ea6d6a4f76ada1efc67b47b0d7c3a18e341a8b0644b2acbd114ccb9f2'
    records = json.loads(data)
    assert len(records) == 1534
    with (BIRD / 'roster.jsonl').open() as f:
        for q, (r, a) in enumerate(zip(records, map(json.loads, f), strict=True)):
            assert q == r['q'] == a['q'] and r['family'] == a['family']
            executions = r['executions']
            assert [x['sql_hash'] for x in executions] == list(dict.fromkeys(a['slots_sha256']))
            slots = []
            for s, sql in zip(r['slots'], a['slots_sha256'], strict=True):
                x = executions[s['text']]
                assert x['sql_hash'] == sql and x['text'] == s['text']
                ok = x['error'] is None
                assert (2 if ok and x['rows'] else int(ok)) == x['tier'] == s['tier']
                assert bool(x['result_hash']) == ok and x['result'] == s['result']
                slots.append((sql, ok, x['result_hash']))
            assert len(slots) == 8
            good = [x for x in executions if x['error'] is None]
            for x, y in combinations(good, 2):
                assert (x['result_hash'] == y['result_hash']) == (x['result'] == y['result'])
            for n in (5, 8):
                yield describe(f'OmniSQL-{n}', q, r['family'], slots[:n])


def summary(panel, subset, rows):
    sizes = Counter(r['m'] for r in rows)
    kinds = Counter(r['stratum'] for r in rows)
    assert len(rows) == sum(kinds[s] for s in STRATA)
    return dict(panel=panel, subset=subset, draws=rows[0]['draws'], questions=len(rows),
                databases=len({r['database'] for r in rows}),
                candidates=sum(r['m'] for r in rows), min_m=min(sizes), max_m=max(sizes),
                **{f'm_{m}': sizes[m] for m in range(1, 9)},
                **{s: kinds[s] for s in STRATA},
                changed_schedule=sum(r['changed_schedule'] for r in rows))


def write(path, rows):
    with path.open('x', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Enable Python assertions')
    records = [*mini(), *dev()]
    panels = {'DPC-132': 132, 'DPC-368': 368, 'OmniSQL-5': 1534, 'OmniSQL-8': 1534}
    assert len(records) == sum(panels.values())
    rows, totals = [], []
    for panel, count in panels.items():
        items = [r for r in records if r['panel'] == panel]
        assert len(items) == len({r['question'] for r in items}) == count
        rows.extend(items)
        totals.append(summary(panel, 'all', items))
        totals.append(summary(panel, 'all_success', [r for r in items if r['all_success']]))
    assert totals[-2]['candidates'] == 8458
    args.output.mkdir(exist_ok=True, parents=True)
    write(args.output / 'exposure-lists.csv', rows)
    write(args.output / 'exposure.csv', totals)
    print('Verified the order of original pairs and their stable partition on four BIRD panels.')


if __name__ == '__main__':
    main()
