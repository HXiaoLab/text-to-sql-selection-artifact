"""Validate generation prompts or regenerate all 896 retained Luthor candidates privately."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from score import FLASH, PROMPTS, SEALS, checkpoint, digest, jsonlines, schema


def questions(folder):
    card = (folder/'flash-card.md').read_text(encoding='utf-8')
    template = card.split('### Prompt format\n\n```text\n',1)[1].split('```\n\n`{db_details}`',1)[0].rstrip('\n')
    entries = list(jsonlines(folder/'inputs.jsonl'))
    expected = PROMPTS['generation']
    roster = {r['id'] for r in SEALS['luthor']}
    selected = [q for q in entries if q['qid'] in roster]
    assert len(entries) == 32 and len(selected) == len(roster) == 28
    assert set(expected) == roster == {q['qid'] for q in selected}
    assert len({q['db'] for q in selected}) == 7
    images = json.loads((FLASH/'database-sha256.json').read_bytes())
    schemas = {}
    for q in selected:
        db = q['db']
        if db not in schemas:
            path = folder/'databases'/db/(db+'.sqlite')
            with path.open('rb') as src:
                assert hashlib.file_digest(src, 'sha256').hexdigest() == images['luthor/'+db]
            schemas[db] = schema(path, path.parent/'database_description')
        prompt = template.format(db_details=schemas[db], question=q['question'], evidence=q['evidence'])
        assert prompt == q['prompt'] and digest(prompt) == expected[q['qid']]
    return selected


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('luthor', type=Path, help='Directory with inputs.jsonl, flash-card.md and databases')
    p.add_argument('--model', type=Path)
    p.add_argument('--output', type=Path, help='New private directory for generated SQL and checks')
    a = p.parse_args()
    if not __debug__ or bool(a.model) != bool(a.output):
        p.error('Enable assertions and supply --model and --output together or neither')
    entries = questions(a.luthor)
    print('Verified 28 Luthor prompts on seven database images.', flush=True)
    if not a.model:
        return
    from sampler import mx, draw
    a.output.mkdir(parents=True, exist_ok=False)
    mx.set_cache_limit(768 * 1024**2)
    model = checkpoint(a.model)
    model.warm()
    expected = {q['id']: q['hashes'] for q in SEALS['luthor']}
    differences = []
    with (a.output/'pool.jsonl').open('x', encoding='utf-8') as out:
        for i, q in enumerate(entries, 1):
            key = q['qid']
            seed = int(digest('fair-gen-32-v1|' + key)[:8], 16)
            sqls = draw(model, q['prompt'], seed)
            assert len(sqls) == 32
            row = {k:q[k] for k in ('qid', 'db', 'question', 'evidence')}
            row['sqls'] = sqls
            print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
            for j, (s, ref) in enumerate(zip(sqls, expected[key], strict=True)):
                if digest(s) != ref:
                    differences.append(dict(qid=key, slot=j, seed=seed, actual_sha256=digest(s)))
            print(f'{i}/28 questions generated, {len(differences)} different positions', flush=True)
    report = dict(questions=28, positions=896, mismatches=differences)
    (a.output/'comparison.json').write_text(json.dumps(report, indent=2)+'\n')
    if differences:
        raise SystemExit('The generated candidates differ from the archive. See comparison.json.')


if __name__ == '__main__':
    main()
