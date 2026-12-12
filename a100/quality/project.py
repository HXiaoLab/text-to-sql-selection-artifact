"""Extract the portable observations from the authors' frozen audit and A100 return."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, rows):
    data = b''.join(json.dumps(row, separators=(',', ':'), allow_nan=False).encode() + b'\n'
                    for row in rows)
    path.write_bytes(gzip.compress(data, mtime=0))


def main(audit, returned, out):
    out.mkdir(parents=True, exist_ok=True)
    assert not any(out.iterdir())
    labels = {}
    with gzip.open(audit / 'pointwise/pools.jsonl.gz', 'rt') as stream:
        for q in map(json.loads, stream):
            if q['panel'] not in ('grade_bird','grade_spider'):
                continue
            key = q['panel'], q['id']
            assert key not in labels
            labels[key] = dict(panel=q['panel'], q=q['id'],
                               hashes=[s['sha'] for s in q['slots']],
                               ex=[s['ex'] for s in q['slots']])
    assert len(labels) == 1654
    save(out / 'slot-ex.jsonl.gz', labels.values())
    vote = []
    with gzip.open(audit / 'votes/vote_questions.csv.gz', 'rt') as stream:
        for r in csv.DictReader(stream):
            if r['panel'] == 'BIRD/OmniSQL-7B/8/spider':
                ex = [int(s) if s != '-' else None for s in r['slot_ex']]
                vote.append(dict(panel=r['panel'], q=int(r['id']), ex=ex,
                                 winner=int(r['exhaustive_slot']), G=int(r['G_slot']),
                                 R=int(r['R_slot'])))
    save(out / 'vote-ex.jsonl.gz', vote)
    with gzip.open(audit / 'lever/Sys-BIRD.csv.gz', 'rt') as stream:
        ids = sorted(int(q['question']) for q in csv.DictReader(stream))
    assert len(set(ids)) == len(ids) == 132
    long_gold = json.loads((audit / 'long_gold.json').read_bytes())
    extra = dict(panel_ids=ids, extended_gold=long_gold,
                 transfer_ex=json.loads((audit / 'coverage.json').read_bytes())['transfer_slots'])
    extra['grade_run'] = json.loads((returned / 'grade/identity.json').read_bytes())
    extra['grade_inputs'] = json.loads((returned / 'grade/check.json').read_bytes())
    extra['audit_inputs'] = {f: digest(audit / f) for f in (
        'pointwise/pools.jsonl.gz', 'votes/vote_questions.csv.gz',
        'lever/Sys-BIRD.csv.gz', 'long_gold.json', 'coverage.json')}
    extra['grade_record_hash'] = json.loads((returned / 'grade/summary.json').read_bytes())['q_sha256']
    (out / 'provenance.json').write_text(json.dumps(extra, indent=2, sort_keys=True) + '\n')
    scores = []
    for i in range(1534):
        raw = json.loads((returned / 'grade/questions' / f'q{i:04}.json').read_bytes())
        assert raw['q'] == i
        scores.append(dict(q=i, scores=[{k: s[k] for k in ('key', 'score', 'hash', 'sql_hash', 'seed')}
                                        for s in raw['scores']]))
    save(out / 'grade-scores.jsonl.gz', scores)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('audit', type=Path)
    p.add_argument('returned', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    main(args.audit, args.returned, args.output)
