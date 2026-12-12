"""Rebuild the three private A100 control inputs from pinned upstream data."""
import argparse
from contextlib import closing
import gzip
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'a100-runner' / d) for d in ('controls', 'lever')]
import flash_input
from native_helpers import prompt


def encode(data):
    return json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode()


def read(path, expected=None):
    data = path.read_bytes()
    if expected and sha256(data).hexdigest() != expected:
        raise ValueError('Unexpected upstream input ' + str(path))
    return data


def store(path, data):
    if path.exists():
        if gzip.decompress(path.read_bytes()) != data:
            raise ValueError('Refusing to replace a different control file ' + str(path))
    else:
        path.write_bytes(gzip.compress(data, mtime=0))
    print(path.name, sha256(data).hexdigest(), flush=True)


def helpers(path):
    spec = importlib.util.spec_from_file_location("upstream", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def gradesql(src, out, art, fetch):
    path = src / 'omni-sampling.json'
    if not path.exists() and fetch:
        provider = helpers(art / 'source/omni/prepare.py')
        member = 'OmniSQL_eval_results/OmniSQL-7B_test_spider/sampling_.json'
        path.write_bytes(provider.get_member(provider.directory()[member]))
    source = json.loads(read(path, 'e810d558baaeb275d4065ef537f88eedeea50cc24ecc7ad22e7a90617f8f8c40'))
    refs = json.load(gzip.open(out / 'grade-reference.json.gz'))
    rows = []
    for row in refs:
        i = row['q']
        text = source[i]['input_seq']
        question = text.split('\nQuestion:\n')[1].split('\n\nInstructions:\n')[0]
        schema = re.search(r'Database Schema:\n(.*?)\nThis schema', text, re.S).group(1).strip()
        programs = list(dict.fromkeys(source[i]['pred_sqls']))
        assert [sha256(s.encode()).hexdigest() for s in programs] == [v['sql_hash'] for v in row['executions']]
        rows.append(dict(q=i, question=question, schema=schema, programs=programs))
    assert len(rows) == 120 and sum(len(r['programs']) for r in rows) == 479
    data = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    assert sha256(data).hexdigest() == '0667ac61a0bc71469c65a4acf73511cf0131f492e0bce2454c59c57cbd195dde'
    store(out / 'grade-inputs.json.gz', data)


def flash(src, out, art, fetch):
    provider = helpers(art / 'source/flash/acquire.py')
    path = src / provider.CAND
    if fetch and not path.exists():
        provider.acquire(provider.CAND_URL, path, provider.CAND_SHA)
    pool = json.loads(read(path, provider.CAND_SHA))
    pins = json.loads(read(art / 'source/flash/database-sha256.json'))
    records = json.loads(read(out / 'flash-fingerprints.json'))
    with ZipFile(src / 'spider_data.zip') as z:
        questions = json.loads(z.read('spider_data/test.json'))
        for x in records:
            db, q = x['db'], x['q']
            assert db == questions[q]['db_id']
            data = z.read(f'spider_data/test_database/{db}/{db}.sqlite')
            pin = pins['qwen/'+db]
            assert sha256(data).hexdigest() == pin
            image = src / f'flash-{db}.sqlite'
            if not image.exists():
                image.write_bytes(data)
            read(image, pin)
            with closing(flash_input.connect(image)) as conn:
                ddl = flash_input.schema(conn)
                for g in x['groups']:
                    sql = pool[str(q)][g['slot']]
                    rows, status = flash_input.execute(conn, sql)
                    assert status == 'ok'
                    s = flash_input.prompt(ddl, questions[q]['question'], sql, rows)
                    assert sha256(s.encode()).hexdigest() == g['prompt_hash']
                    g['prompt'] = s
    assert len(records) == 4 and sum(len(x['groups']) for x in records) == 12
    store(out / 'flash-prompts.json.gz', encode(records))


def lever(src, out, art, fetch):
    from transformers import AutoTokenizer
    pins = json.loads(read(out.parent / 'lever/data/manifest.json'))
    model = src / 'model'
    for name, pin in json.loads(read(out.parent / 'lever/data/model-files.json')).items():
        read(model / name, pin)
    tok = AutoTokenizer.from_pretrained(model, use_fast=True, local_files_only=True)
    output = bytearray()
    tokens = sha256()
    with ZipFile(src / 'lever.zip') as z:
        data = z.read('spider/spider_codex_verification_dev.jsonl')
    assert sha256(data).hexdigest() == pins['member']
    with gzip.open(art / 'tapes/lever.jsonl.gz') as tape:
        for i, (raw, fixed) in enumerate(zip(data.splitlines(), tape, strict=True)):
            row, t = json.loads(raw), json.loads(fixed)
            assert t['question'] == i + 1
            ps = row['generated_programs']
            question = row['metadata']['question']
            seq = tok([prompt(question, p) for p in ps], truncation=True, max_length=512)['input_ids']
            tokens.update(encode(seq) + b'\n')
            slots = t['slots']
            assert [p['gen_prob'] for p in ps] == [p['prior'] for p in slots]
            # The public tape uses equivalence classes within each question.
            labels = [('ok', s['ord']) if s['status'] == 'ok' and not s['volatile']
                      and not s['unordered_limit'] else ('opaque', s['sha']) for s in slots]
            batches = [0] * len(seq)
            for j, p in enumerate(sorted(range(len(seq)), key=lambda p: len(seq[p]))):
                batches[p] = j // 12
            item = dict(q=i, db=row['metadata']['db_id'], tokens=seq, batches=batches,
                        texts=[s['sha'] for s in slots], priors=[s['prior'] for s in slots],
                        legacy=[s['logyes'] for s in slots], labels=labels)
            output.extend(encode(item) + b'\n')
    assert i + 1 == 1032
    assert tokens.hexdigest() == '6b35bc853c09f978440e1dc614c11557d35c7d7cbabaca5b8c6d01b94201adc8', tokens.hexdigest()
    store(out / 'lever-full.jsonl.gz', bytes(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', required=True, type=Path)
    parser.add_argument('--fetch', action='store_true', help='Fetch missing OmniSQL and DPC files')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Use Python with assertions enabled.')
    src, out = ROOT / 'source', ROOT / 'a100-runner/controls'
    for func in (gradesql, flash, lever):
        func(src, out, args.artifact.resolve(), args.fetch)


if __name__ == '__main__':
    main()
