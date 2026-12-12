"""Project Spider voting observations to per-question equality classes."""
import gzip
import json

def read(path):
    with gzip.open(path, 'rt') as f:
        return [json.loads(line) for line in f]


def ids(values):
    seen = {}
    return [seen.setdefault(k, len(seen)) for k in values]


def fields(row, names):
    return {k: row[k] for k in names.split()}


def vote(folder):
    for size in [7, 14, 32]:
        raw = read(folder / f'observed{size}.jsonl.gz')
        cluster = {k: i + 1 for i, k in enumerate(sorted({r['db'] for r in raw}))}
        for pos, r in enumerate(raw, 1):
            q = fields(r, 'size slots clock ordered unordered_limit native_rep author_match')
            q.update(question=pos, cluster=cluster[r['db']], u=[])
            for i, v in enumerate(r['u']):
                u = fields(v, 'form lexical spaced native native_rows rows safe seq shape status typed width fstatus full')
                u['rawhash'] = i
                q['u'].append(u)
            yield q
