"""Build the four replay tapes from archived measurement ledgers and exported key classes.

All output fields are allowlisted. The label of a string or row digest is assigned
within its question, so the resulting integers identify equality only.
"""
from argparse import ArgumentParser
import gzip
import hashlib
import json
from pathlib import Path


def read(path):
    with gzip.open(path, 'rt') as f:
        return [json.loads(line) for line in f]


def write(path, rows):
    with path.open('wb') as stream, gzip.GzipFile(fileobj=stream, filename='', mode='wb', mtime=0) as f:
        for row in rows:
            f.write(json.dumps(row, separators=(',', ':'), allow_nan=False).encode() + b'\n')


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


def flash(folder, joint, exported):
    raw = read(folder / 'tape.jsonl.gz')
    cluster = {k: i + 1 for i, k in enumerate(sorted({(r['source'], r['db']) for r in raw}))}
    older = {}
    for source in ('omni','luthor'):
        for r in read(joint / f'{source}-decisions.jsonl.gz'):
            older[source, str(r['qid'])] = r
    qwen = iter(exported['qwen'])
    lexical = read(folder / 'lexical.jsonl.gz')
    for pos, (r, ctl) in enumerate(zip(raw, lexical, strict=True), 1):
        slots = r['slots']
        panel = r['source']
        assert (panel, r['qid']) == (ctl['source'], ctl['qid'])
        if panel == 'qwen':
            learning_keys = next(qwen)
        else:
            prev = older[panel, str(r['qid'])]
            assert prev['slot_sha'] == [s['sha'] for s in slots]
            learning_keys = ids(prev['first_keys'])
        assert len(set(learning_keys)) == ctl['unique']
        texts = ids(s['sha'] for s in slots)
        answers = ids((s.get('arity'), s.get('ordered')) for s in slots)
        yield dict(question=pos, cluster=cluster[panel, r['db']], panel=panel,
                   literal=texts, lexical=learning_keys, complete=[s['complete'] for s in slots],
                   native=[s['group'] for s in slots], full=answers,
                   scores=[[g['slot'],g['p_yes']] for g in r['groups']])


def lever(folder):
    raw = read(folder / 'lever-tape.jsonl.gz')
    tokens = read(folder / 'lever-tokens.jsonl.gz')
    cluster = {}
    # Cross-question identity is needed only for measuring prepaid construction costs.
    db_text = {}
    for pos, (r, t) in enumerate(zip(raw, tokens, strict=True), 1):
        assert (r['id'],r['db']) == (t['id'],t['db'])
        db = cluster.setdefault(r['db'], len(cluster) + 1)
        slots = r['slots']
        q = dict(question=pos, cluster=db, old_single=r['old_single'],
                 tokens=ids(t['tokens']), batch=ids(t['batch']), slots=[])
        texts = ids(s['sha'] for s in slots)
        ordered = ids(s.get('ord') for s in slots)
        bags = ids(s.get('bag') for s in slots)
        for i, s in enumerate(slots):
            subset = fields(s, 'prior logyes status volatile unordered_limit')
            subset.update(sha=texts[i], ord=ordered[i], bag=bags[i],
                          db_text=db_text.setdefault((db, s['sha']), len(db_text)))
            q['slots'].append(subset)
        yield q


def external(folder, exported):
    rows = read(folder / 'access.jsonl.gz')
    base = lambda p: 'TableQA' if p.startswith('TableQA') else p
    labels = lambda obs: {key:i+1 for i,key in enumerate(sorted(set(obs)))}
    question = labels((base(r['panel']),r['id']) for r in rows)
    cluster = labels((base(r['panel']),r['family']) for r in rows)
    gen = iter(exported['TableQA-8'])
    blank_sha = hashlib.sha256(b'').hexdigest()
    for r in rows:
        p = r['panel']
        q = fields(r, 'panel slots shape weak full width nrows nweak status order_sensitive dynamic')
        q.update(question=question[base(p),r['id']], cluster=cluster[base(p),r['family']],
                 blank=[i for i,h in enumerate(r['form']) if h==blank_sha])
        by_slot = next(gen) if p == 'TableQA-8' else r['slots']
        q['lexical'] = [by_slot[r['slots'].index(i)] for i in range(len(r['form']))]
        assert all(q['lexical'][i] == j for i,j in zip(r['slots'],by_slot,strict=True))
        yield q


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    for arg in ['vote','verifier_results','external','joint_results','key_classes','output']:
        p.add_argument(arg, type=Path)
    args = p.parse_args()
    args.output.mkdir(exist_ok=True)
    key_classes = json.loads(args.key_classes.read_text())
    for name, rows in [('vote',vote(args.vote)),('flash',flash(args.verifier_results,args.joint_results,key_classes)),
                       ('lever',lever(args.verifier_results)),('external',external(args.external,key_classes))]:
        write(args.output / f'{name}.jsonl.gz', rows)
