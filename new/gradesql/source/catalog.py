"""Freeze file identities and question IDs from publisher metadata without opening question content."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

REV = '68432cbd9fea4002f9b553a093a7ac2515a6e228'
API = f'https://huggingface.co/api/datasets/Akanezora/TACO-Benchmark/tree/{REV}/'


def tree(path):
    with urlopen(API + quote(path) + '?limit=1000', timeout=60) as f:
        return json.load(f)


def family(folder):
    name = folder['path'].split('/')[-1]
    image, = (x for x in tree(folder['path']) if x['path'].endswith('.db'))
    queries = [x['path'] for x in tree('us/natural_language_queries/' + name) if x['path'].endswith('.json')]
    queries.sort(key=lambda p: sha256(('contract-secondver-v1|' + p).encode()).digest())
    return dict(name=name, db=image['path'], bytes=image['size'], sha256=image['lfs']['oid'],
                catalog=len(queries), selected=queries[:8])


def main():
    with ThreadPoolExecutor(6) as ex:
        families = list(ex.map(family, tree('us/databases')))
    families.sort(key=lambda i: (i['bytes'], i['name']))
    chosen = families[:8]
    assert len({i['sha256'] for i in chosen}) == len(chosen) == 8
    assert sum(len(i['selected']) for i in chosen) == 64
    Path(__file__).with_name('split.json').write_text(json.dumps({'revision':REV, 'catalog_families':len(families), 'families':chosen}, indent=2)+'\n')


if __name__ == '__main__':
    main()
