"""Rebuild the 12 selected-pair coordinates and external file roster; execute no SQL."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
INDEX = '10CHc6V8nPwDXRGs1X-azTLflX85DJMgZ'
ROOT = '1WzQjqnb_DxShWAFhvr-rNPDNTUL7UvAQ'
MEMBER = 'spider/spider_codex_verification_dev.jsonl'
FILE_URL = 'https://drive.usercontent.google.com/download?id={}&export=download&confirm=t'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + '\n')


def get(url):
    with urlopen(url, timeout=60) as stream:
        return stream.read()


def listing(folder):
    page = get('https://drive.google.com/embeddedfolderview?id=' + folder).decode()
    links = re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', page, flags=re.S)
    entries = {}
    for link, html in links:
        title = re.search(r'class="flip-entry-title"[^>]*>([^<]+)</div>', html)
        key = re.search(r'/(?:d|folders)/([\w-]+)', link)
        if title and key:
            entries[title[1].strip()] = key[1]
    return entries


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('lever-zip', 'clock', 'cache', 'output'):
        p.add_argument('--' + name, required=True, type=Path)
    a = p.parse_args()
    a.cache.mkdir(parents=True, exist_ok=True)
    seal = json.loads((a.clock/'source/historical/lever-manifest.json').read_bytes())
    assert sha(a.lever_zip.read_bytes()) == seal['files']['lever.zip']
    with ZipFile(a.lever_zip) as z:
        raw = z.read(MEMBER)
    assert sha(raw) == seal['member']
    source = raw.splitlines()
    observations = defaultdict(list)
    services = (a.clock/'recorded/services.jsonl').read_bytes()
    for line in services.splitlines():
        obs = json.loads(line)
        observations[obs['id']].append(obs)
    assert len(observations) == 100
    folders = listing(ROOT)
    raw_map = get(FILE_URL.format(INDEX))
    mapping = json.loads(raw_map)
    pairs = []
    for key, rows in sorted(observations.items()):
        ref, = [r for r in rows if r['kind'] == 'reference']
        arms = {}
        for label in ('R', 'G', 'Full'):
            copies = [r for r in rows if r.get('arm') == label]
            assert len(copies) == 2
            picked, = set((r['selected'], r['delivered_sha']) for r in copies)
            arms[label] = picked
        assert arms['Full'][0] == ref['target']
        assert arms['R'][1] == arms['Full'][1] == ref['header'][ref['target']]['sql']
        if arms['G'][1] == arms['R'][1]:
            continue
        db = ref['db']
        row = json.loads(source[key])
        assert row['metadata']['db_id'] == db
        pair = dict(id=key, db=db)
        for label in ('G','R'):
            slot, digest = arms[label]
            meta = ref['header'][slot]
            assert digest == meta['sql'] == sha(row['generated_programs'][slot]['code'].encode())
            assert meta['status'] == 'ok' and meta['output'][0] == 'ok'
            pair[label] = dict(slot=slot, sql_sha256=digest)
            if 'ordered_d0' in pair:
                assert pair['ordered_d0'] == meta['output'][1]
            pair['ordered_d0'] = meta['output'][1]
        norm = lambda s: ' '.join(s.casefold().split())
        index, = [i for text,i in mapping[db].items() if norm(text)==norm(row['metadata']['query'])]
        pair['query_index'] = index
        pairs.append(pair)
    assert len(pairs) == 12
    files = []
    dbs = sorted(set(q['db'] for q in pairs))
    for db in dbs:
        all_files = listing(folders[db])
        targets = {q['query_index'] for q in pairs if q['db']==db}
        chosen = []
        for name, key in all_files.items():
            match = re.fullmatch(re.escape(db) + r'-(\d+)_(\d+)_ts.sqlite', name)
            if not match:
                continue
            version,index = map(int, match.groups())
            if index in targets or (version == 0 and index < 5):
                chosen.append(dict(name=name,source_id=key,db=db,version=version,query_index=index))
        assert {r['query_index'] for r in chosen if r['version']==0} >= targets | set(range(5))
        files.extend(sorted(chosen, key=lambda r:r['name']))
    def acquire(info):
        path = a.cache / info['name']
        raw = get(FILE_URL.format(info['source_id']))
        assert raw.startswith(b'SQLite format 3\0')
        path.write_bytes(raw)
        return dict(info, bytes=len(raw), sha256=sha(raw))
    with ThreadPoolExecutor(4) as pool:
        files = list(pool.map(acquire, files))
    save(a.output, dict(pairs=pairs,images=files,d0={db:seal['db_images'][db] for db in dbs},
                        suite_folder=ROOT,query_map=INDEX,query_map_sha256=sha(raw_map),
                        lever_zip_sha256=seal['files']['lever.zip'],source_member=MEMBER,
                        source_member_sha256=seal['member'],services_sha256=sha(services)))

if __name__ == '__main__':
    main()
