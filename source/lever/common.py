from collections import defaultdict
from pathlib import Path
import hashlib
import json
import zipfile

HERE = RT = Path.cwd()
LEVER = RT / 'lever.zip'
DEV = 'spider/spider_codex_verification_dev.jsonl'


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def verify(path, expected):
    with path.open('rb') as f:
        assert hashlib.file_digest(f, 'sha256').hexdigest() == expected, path


def released():
    verify(LEVER, '6ac87f614a49b2c5d295f74459b100491a6d59c98dc6d44e7a02a042a4fd8ae7')
    with zipfile.ZipFile(LEVER) as z, z.open(DEV) as f:
        for index, line in enumerate(f):
            yield index, json.loads(line)


def subset():
    by_db = defaultdict(list)
    for index, row in released():
        db = row['metadata']['db_id']
        by_db[db].append((sha(f'ER1-native|{db}|{index}'), index))
    return {index for vals in by_db.values() for _, index in sorted(vals)[:4]}


def write(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2)+'\n')


def lines(path, rows):
    path.write_text(''.join(json.dumps(r, sort_keys=True, separators=(',',':'),ensure_ascii=False)+'\n' for r in rows))


