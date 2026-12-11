"""Project the registered private runner inputs and returns into a numerical ledger."""
import argparse
import gzip
import hashlib
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from itertools import combinations


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_block(z, base):
    marker = json.loads(z.read(base + '/complete.json'))
    files = {}
    for name, stamp in marker['sha256'].items():
        raw = z.read(base + '/' + marker['attempt'] + '/' + name)
        assert sha(raw) == stamp
        files[name] = raw
    return json.loads(files['result.json']), files


def engine_labels(z, db, engine, questions):
    passes = [json.loads(gzip.decompress(z.read(f'native/bird/{db}/{engine}-{i}.json.gz')))['references']
              for i in [0, 1]]
    for q in questions:
        labels = []
        for sql in q['texts']:
            a, b = [p[str(q['id'])][sha(sql.encode())] for p in passes]
            key = lambda r: (r['status'], r.get('arity'), r.get('rows'), r.get('ordered'))
            labels.append(key(a) if a['status'] == 'ok' and key(a) == key(b) else ('opaque', len(labels)))
        yield q['id'], [labels.index(x) for x in labels]


def pool_inputs(runner, native):
    panel = json.loads(gzip.decompress((runner / 'pairwise/panel.json.gz').read_bytes()))['questions']
    draws = json.loads(gzip.decompress((runner / 'engines/data/bird-pools.json.gz').read_bytes()))
    draws = {q['id']: [s['sql'] for s in q['slots']] for q in draws}
    dbs = sorted({q['db'] for q in panel})
    keys, pools = {}, {}
    for q in panel:
        qid = q['id']
        texts = q['texts']
        assert texts == list(dict.fromkeys(draws[qid]))
        assert len(draws[qid]) == 5
        assert [(i, j) for i, j, *_ in q['pairs']] == list(combinations(range(len(texts)), 2))
        for position, (i, j, a, b, uid, _) in enumerate(q['pairs']):
            assert sorted([a, b]) == [i, j]
            keys[uid] = (qid, position, a, b)
        pools[qid] = dict(cluster=dbs.index(q['db']), sqlite=q['labels'],
                          text_sha256=[sha(s.encode()) for s in texts],
                          freq=[draws[qid].count(s) for s in texts],
                          A=[p[2] for p in q['pairs']])
    for db in dbs:
        for engine in ('pg', 'duck'):
            for qid, labels in engine_labels(native, db, engine, [q for q in panel if q['db'] == db]):
                pools[qid][engine] = labels
    return pools, keys


def matrix(z, root, mode, keys, pools):
    result = {qid: [None] * len(p['A']) for qid, p in pools.items()}
    for start in range(0, len(keys), 64):
        data, _ = read_block(z, f'{root}/blocks/matrix-{mode}-{start:04d}')
        for uid, row in data['rows'].items():
            qid, k, a, b = keys[uid]
            if mode == 'reverse':
                a, b = b, a
            assert row['winner'] == {'A': a, 'B': b}[row['label']]
            assert result[qid][k] is None
            result[qid][k] = row['winner']
    assert all(None not in row for row in result.values())
    return result


def cell(z, root, name, keys):
    stats, files = read_block(z, f'{root}/blocks/{name}')
    submit, reply = defaultdict(list), {}
    requests = {}
    for line in files['events.jsonl'].splitlines():
        event = json.loads(line)
        if event['event'] in ('submitted', 'received'):
            uid, = event['pair_ids']
            qid, k, a, b = keys[uid]
            if event['event'] == 'submitted':
                submit[qid].append(k)
            else:
                win, = event['winners']
                assert win == {'A': a, 'B': b}[event['labels'][0]]
                assert (qid, k) not in reply
                reply[qid, k] = win
        if event['event'] == 'delivered':
            qid = event['question']
            seen = []
            for r in event['observed_before_delivery']:
                q, k, _, _ = keys[r['pair']]
                assert q == qid and reply[q, k] == r['winner'] and r['received_ns'] <= event['delivery_ns']
                seen.append(k)
            assert len(submit[qid]) == event['submitted']
            assert event['outstanding'] == len(submit[qid]) - len(seen)
            start = event['planned_ns'] if stats['offered_qps'] else event['admitted_ns']
            assert event['latency_ms'] == (event['delivery_ns'] - start) / 1e6
            requests[qid] = dict(seen=seen, chosen=event['selected'], ns=event['delivery_ns'] - start,
                                 end=event['delivery_ns'] - stats['time_start_ns'])
    for qid, row in requests.items():
        row['paid'] = [[k, reply[qid, k]] for k in submit[qid]]
    assert len(requests) == 132
    assert sum(len(row['paid']) for row in requests.values()) == len(reply) == stats['model_judgments']
    assert max(row['end'] for row in requests.values()) == stats['last_delivery_ns'] - stats['time_start_ns']
    def count(when, metric):
        lines = files[f'metrics-{when}.txt'].decode().splitlines()
        return sum(int(float(x.split()[-1])) for x in lines if x.startswith('vllm:prefix_cache_' + metric + '_total{'))
    cache = {m: count('after', m) - count('before', m) for m in ['hits', 'queries']}
    return dict(offer=stats['offered_qps'], prefix=cache, requests=requests)


def main():
    if not __debug__:
        raise RuntimeError('Extraction requires Python assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runner', type=Path)
    parser.add_argument('returns', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    sources = [args.returns / 'local-retry-keepalive-results.zip', args.returns / 'full-results.zip']
    data = {'archive_sha256': [sha(x.read_bytes()) for x in sources], 'judges': {}}
    with zipfile.ZipFile(sources[0]) as z, zipfile.ZipFile(sources[1]) as native:
        pools, keys = pool_inputs(args.runner, native)
        data['pools'] = pools
        for model in ('7', '14', '32'):
            root = 'pair' + model
            checks = json.loads(z.read(root + '/stage-receipt.json'))['hashes']
            for member, stamp in checks.items():
                assert sha(z.read(root + '/' + member)) == stamp
            names = [row['name'] for row in json.loads(z.read(root + '/plan.json'))['cells']]
            assert len(set(names)) == len(names) == 50
            assert all(re.fullmatch(r'(?:apc|nocache)-(?:isolated|low|near)-w[124]-r[01]-(?:full|(?:source|cross)-[GR])', n) for n in names)
            data['judges'][model] = dict(
                canonical=matrix(z, root, 'canonical', keys, pools),
                reverse=matrix(z, root, 'reverse', keys, pools),
                blocks={n: cell(z, root, n, keys) for n in names})
    raw = json.dumps(data, sort_keys=True, separators=(',', ':')).encode()
    with args.output.open('xb') as dest, gzip.GzipFile(filename='', fileobj=dest, mode='wb', mtime=0) as gz:
        gz.write(raw)


if __name__ == '__main__':
    main()
