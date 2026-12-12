"""Check consecutive reversed arm orders and omit matched pairs of complete rounds."""
import argparse
import csv
import gzip
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = {'single': 'one prompt order', 'dual': 'both prompt orders'}
PAIRS = ((1, 2), (3, 4), (5, 6), (7, 8))


def read(results, name):
    with (results / 'workloads' / ('latency-' + name + '.csv')).open(newline='') as f:
        return list(csv.DictReader(f))


def recover(results):
    with gzip.open(ROOT / 'a100/judges/service.json.gz') as f:
        tape = json.load(f)
    saved = {(r['size_B'],r['prompts'],int(r['round']),r['arm']): r for r in read(results,'blocks')}
    assert len(tape) == len(saved) == 240
    chronology, totals, order = [], {}, {}
    for index, block in enumerate(tape, 1):
        m, mode, rep, arm = (block[k] for k in ('model','mode','rep','arm'))
        key = (m, PROMPTS[mode], rep, arm)
        values = saved.pop(key)
        rows = list(block['rows'].values())
        assert len(rows) == 132 and int(values['questions']) == 132
        ns = sum(sum(r[1:4]) for r in rows)
        assert math.isclose(ns / 132e6, float(values['mean_ms']), abs_tol=1e-8, rel_tol=0)
        totals[key] = ns
        seq = order.setdefault(key[:3], [])
        seq.append(arm)
        chronology.append(dict(block=index, position=len(seq), pair=(rep+1)//2, **values))
    assert not saved and len(order) == 48
    for m in ('7','14','32'):
        for p in PROMPTS.values():
            for x, y in PAIRS:
                assert len(order[m,p,x]) == 5 and order[m,p,x] == order[m,p,y][::-1]
    return chronology, totals


def omissions(results, totals):
    rows = []
    for contrast in read(results, 'contrasts'):
        m, p, a, b = (contrast[k] for k in ('size_B','prompts','left','right'))
        differences = [totals[m,p,r,a] - totals[m,p,r,b] for r in range(1,9)]
        mean = sum(differences) / (1056 * 10**6)
        assert math.isclose(mean, float(contrast['mean_diff_ms']), abs_tol=1e-8, rel_tol=0)
        retained = {}
        for i, j in PAIRS:
            delta = sum(v for r,v in enumerate(differences,1) if r not in (i,j))
            retained[f'omit_{i}_{j}_ms'] = delta / (792 * 10**6)
        vals = list(retained.values())
        assert math.isclose(sum(vals)/4, mean, abs_tol=1e-8, rel_tol=0)
        rows.append(dict(size_B=m, prompts=p, left=a, right=b, mean_ms=mean, **retained,
                         minimum_ms=min(vals), maximum_ms=max(vals),
                         changes_sign=int(any(v * mean < 0 for v in vals)), contains_zero=int(min(vals)<=0<=max(vals))))
    assert len(rows) == len({tuple(v[k] for k in ('size_B','prompts','left','right')) for v in rows}) == 36
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    if not __debug__:
        parser.error('Enable assertions.')
    args = parser.parse_args()
    blocks, ns = recover(args.results)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, report in [('service-order', blocks), ('service-pair-omissions', omissions(args.results, ns))]:
        with (args.output / (name+'.csv')).open('x', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(report[0]), lineterminator='\n')
            writer.writeheader()
            writer.writerows(report)
    print('Verified 240 blocks in order and 144 paired deletion estimates for 36 latency contrasts.')
