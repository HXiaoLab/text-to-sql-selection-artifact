"""Build dbs.zip from locked original public members, optionally reusing exact SQLite bytes."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from freeze_roster import load_sources
from zip_source import archive

HERE=Path(__file__).resolve().parent

def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--images',type=Path)
    args=parser.parse_args()
    args.cache.mkdir(exist_ok=True,parents=True)
    load_sources(args.cache)
    lock=json.loads((HERE/'sources.json').read_bytes())
    with ZipFile(args.output,'w',compression=ZIP_DEFLATED,compresslevel=1) as z:
        for db,meta in sorted(lock['images'].items()):
            name=db+'.sqlite'
            image=args.images/name if args.images else None
            if image is None or not image.exists() or digest(image)!=meta['sha256']:
                image=args.cache/name
                if not image.exists() or digest(image)!=meta['sha256']:
                    with archive('data',args.cache) as remote:
                        data=remote.read(meta['member'])
                    assert hashlib.sha256(data).hexdigest()==meta['sha256']
                    image.write_bytes(data)
            assert image.stat().st_size==meta['bytes'] and digest(image)==meta['sha256']
            z.write(image,'data/'+name)
        for name in ('dev.json','preds.json'):
            z.write(args.cache/name,name)

if __name__=='__main__': main()
