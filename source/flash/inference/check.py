"""Check the correspondence of prompt manifests, source positions and the Flash tape."""
import json
import sys
sys.dont_write_bytecode = True
from score import PANELS, SEALS, ROOT, PROMPTS, jsonlines, score_counts


def main():
    if not __debug__:
        raise RuntimeError('Enable assertions')
    tape = list(jsonlines(ROOT/'tapes/flash.jsonl.gz'))
    assert {r['id'] for r in SEALS['luthor']} == set(PROMPTS['generation'])
    assert set(PROMPTS) == set(PANELS) | {'generation'}
    positions = 0
    work = []
    for panel, (n, expected) in PANELS.items():
        hashes = PROMPTS[panel]
        assert set(hashes) == {str(r['id']) for r in SEALS[panel]}
        assert len(hashes) == n
        representatives = 0
        questions = [x for x in tape if x['panel'] == panel]
        for seal, q in zip(SEALS[panel], questions, strict=True):
            p = hashes[str(seal['id'])]
            assert len(seal['hashes']) == len(q['native']) == len(q['complete'])
            assert set(p) == {str(j) for j, score in q['scores'] if score is not None}
            assert all(len(bytes.fromhex(d)) == 32 for d in p.values())
            counts = score_counts(q)
            assert counts[0] == len(p)
            work.append(counts)
            representatives += len(p)
            positions += len(seal['hashes'])
        assert representatives == expected
    totals = list(map(sum, zip(*work)))
    assert len(work) == len(tape) == 540 and positions == 3552 and totals == [443, 393, 393]
    print(json.dumps(dict(questions=len(work), positions=positions, full_r_g=totals)))


if __name__ == '__main__':
    main()
