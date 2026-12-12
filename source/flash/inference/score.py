"""Verify the Flash rosters or rescore the recorded group representatives."""
import argparse
from contextlib import closing
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
FLASH = HERE.parent
ROOT = FLASH.parents[1]
sys.path[1:1] = [str(FLASH), str(FLASH/'cross_source'), str(ROOT/'policies')]
from check_sql import sources, jsonlines
from raw_capture import connection, digest, materialize
from prepare import schema
from prompts import TASK, ENDING, schema_question
from groups import score_counts

PANELS = {'qwen': (480, 273), 'omni': (32, 128), 'luthor': (28, 42)}
PROMPTS = json.loads((HERE/'prompt-hashes.json').read_bytes())
SEALS = json.loads((FLASH/'cross_source/slot-sha256.json').read_bytes())


def checkpoint(path):
    manifest = json.loads((ROOT/'a100/models.json').read_bytes())['flash']
    for name, spec in manifest['files'].items():
        item = path/name
        if item.stat().st_size != spec['size']:
            raise ValueError(f'Checkpoint size mismatch in {name}')
        if 'sha256' in spec:
            with item.open('rb') as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            expected = spec['sha256']
        else:
            actual = hashlib.sha1(f"blob {spec['size']}\0".encode()+item.read_bytes()).hexdigest()
            expected = spec['gitblob']
        if actual != expected:
            raise ValueError(f'Checkpoint digest mismatch in {name}')
    from model import Flash
    return Flash(path)


def copies(panel, pool, db_root):
    records = {}
    for item in jsonlines(pool):
        key = str(item['qid'])
        if key in records:
            raise ValueError(f'Duplicate question {key}')
        records[key] = item
    for key, ref, sqls, image, problem in sources(panel, pool, db_root):
        if problem:
            raise ValueError(f'{key}: {problem}')
        yield records[key], ref, sqls, image


def dated_rows(image, sql, day):
    """Only local299 slot 6 uses this connection. The SQL string remains intact."""
    with closing(connection(image)) as con, closing(sqlite3.connect(':memory:')) as builtin:
        def pinned_date(*args):
            # Delegate all modifiers and conversions to the same SQLite library.
            if not args or str(args[0]).lower() == 'now':
                args = (day.isoformat(), *args[1:])
            parameters = ','.join('?' for _ in args)
            return builtin.execute('SELECT DATE(' + parameters + ')', args).fetchone()[0]
        con.create_function('DATE', -1, pinned_date)
        state, _, rows = materialize(con, sql)
        if state != 'ok':
            raise ValueError(f'Dated local299 result has status {state}')
        return rows


def prompt_parts(panel, question, sqls, image, slots, local299_date=None):
    if not slots:
        return '', {}, None
    descriptions = image.parent/'database_description' if panel == 'luthor' else None
    prefix = TASK + schema_question(schema(image, descriptions), question) + '\n\nCandidate SQL:\n```sql\n'
    prompts = {}
    diagnostic = None
    with closing(connection(image)) as con:
        for j in slots:
            state, _, rows = materialize(con, sqls[j])
            if state != 'ok':
                raise ValueError(f"{question['qid']} representative {j} now has status {state}")

            def render(values):
                sample = '\n'.join(map(repr, values[:5]))
                return (f'{prefix}{sqls[j]}\n```\n\nExecution result ({len(values)} rows, first 5 shown):'
                        f'\n{sample}\n\n{ENDING}')

            prompts[j] = render(rows)
            if panel == 'omni' and question['qid'] == 'omni-spider2:local299' and j == 6:
                expected = PROMPTS[panel][question['qid']][str(j)]
                source = next(r for r in jsonlines(FLASH/'result-fingerprints.jsonl.gz')
                              if r['qid'] == question['qid'])
                archived = source['slots'][j]['archived_ordered']
                diagnostic = dict(qid=question['qid'], slot=j, sql_sha256=digest(sqls[j]),
                                  current_prompt_match=digest(prompts[j]) == expected,
                                  current_ordered_match=digest(repr(rows)) == archived)
                if local299_date is not None:
                    dated = dated_rows(image, sqls[j], local299_date)
                    prompts[j] = render(dated)
                    diagnostic.update(reconstruction_date=local299_date.isoformat(),
                                      dated_prompt_match=digest(prompts[j]) == expected,
                                      dated_ordered_match=digest(repr(dated)) == archived)
    return prefix, prompts, diagnostic


def probabilities(panel, model, prefix, prompts):
    if not prompts:
        return {}
    if panel == 'qwen':
        from model import forward
        return {k: forward(model.model, model.tokens(v), model.labels) for k,v in prompts.items()}
    chat = model.tokenizer.apply_chat_template([{'role': 'user', 'content': prefix+'SELECT 1'}],
                                               tokenize=False, add_generation_prompt=True,
                                               enable_thinking=False)
    raw = chat[:chat.index(prefix)+len(prefix)]
    common = model.tokenizer.encode(raw, add_special_tokens=False)[:-4]
    cache = model.prefill(common)
    scores = {}
    for k, v in prompts.items():
        ids = model.tokens(v)
        assert ids[:len(common)] == common
        scores[k] = model.suffix(cache, [ids[len(common):]])[0][2]
    return scores


def winner(ref):
    return max((j for j, _ in ref['scores']),
               key=lambda j: (ref['native'].count(j)*dict(ref['scores'])[j], ref['native'].count(j), -j))


def evaluate(panel, pool, db_root, model=None, local299_date=None):
    diagnostic = None
    records, changes, counts = [], [], []
    question_count = 0
    for q, ref, sqls, image in copies(panel, pool, db_root):
        key = str(q['qid'])
        expected = {j:p for j,p in ref['scores'] if p is not None}
        assert {str(k) for k in expected} == set(PROMPTS[panel][key])
        prefix, data, detail = prompt_parts(panel, q, sqls, image, expected, local299_date)
        if detail:
            assert diagnostic is None
            diagnostic = detail
        fresh = probabilities(panel, model, prefix, data) if model else {}
        question_count += 1
        for j, prompt in data.items():
            sha = digest(prompt)
            matched = sha == PROMPTS[panel][key][str(j)]
            r = dict(qid=key, slot=j, prompt_sha=sha, same_prompt=matched)
            if model:
                r.update(p_yes=fresh[j], recorded=expected[j], same_score=fresh[j] == expected[j])
            records.append(r)
        if model:
            new = dict(ref, scores=list(fresh.items())) if fresh else ref
            counts.append(score_counts(new))
            if fresh and winner(new) != winner(ref):
                changes.append(key)
    assert (question_count, len(records)) == PANELS[panel]
    result = dict(panel=panel, questions=question_count, representatives=len(records),
                  different_prompts=sum(not x['same_prompt'] for x in records), records=records)
    if panel == 'omni':
        assert diagnostic is not None
        result['local299'] = diagnostic
    if model:
        result.update(different_scores=sum(not x['same_score'] for x in records),
                      changed_winners=changes, full_r_g=list(map(sum, zip(*counts))))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('panel', choices=PANELS)
    p.add_argument('pool', type=Path)
    p.add_argument('databases', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--model', type=Path, help='Run fresh BF16 inference, otherwise verify prompts only')
    p.add_argument('--local299-date', type=date.fromisoformat, metavar='YYYY-MM-DD',
                   help='Rebuild only the local299 slot 6 scoring input at an explicit UTC date')
    a = p.parse_args()
    if a.local299_date and a.panel != 'omni':
        p.error('--local299-date is specific to the OmniSQL panel')
    if not __debug__ or a.output.exists():
        p.error('Enable assertions and choose a new output file')
    m = checkpoint(a.model) if a.model else None
    if m and a.panel != 'qwen':
        m.warm()
    result = evaluate(a.panel, a.pool, a.databases, m, a.local299_date)
    with a.output.open('x') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k != 'records'}))
    ordered = result.get('local299', {})
    ordered_ok = ordered.get('dated_ordered_match', ordered.get('current_ordered_match', True))
    if not ordered_ok or result['different_prompts'] or result.get('different_scores') or result.get('changed_winners'):
        raise SystemExit('Differences found. Inspect the written report.')


if __name__ == '__main__':
    main()
