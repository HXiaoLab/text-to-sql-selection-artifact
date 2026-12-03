"""Materialize creator-published SQL and Yale images in an empty scratch directory."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from urllib.request import urlopen
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent.parent/'source'/'omni'))
import prepare
DPC='https://raw.githubusercontent.com/HKUSTDial/DPC/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_SPIDER_Test.json'

def ensure(url,path,digest):
    if not path.exists():
        temp=path.with_suffix('.part')
        with urlopen(url,timeout=120) as src, temp.open('wb') as dst:
            shutil.copyfileobj(src,dst)
        verify(temp,digest)
        temp.replace(path)
    verify(path,digest)

def verify(path,digest):
    with path.open('rb') as f:
        actual=hashlib.file_digest(f,'sha256').hexdigest()
    if actual!=digest:
        raise ValueError(f'SHA-256 mismatch for {path.name}')

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--yale',type=Path,default=Path('spider_data.zip'))
    p.add_argument('--omni-projection',type=Path,help='Optional byte-identical source/omni/prepare.py output')
    args=p.parse_args()
    manifest=json.loads((HERE/'sources.json').read_bytes())
    ensure(prepare.YALE,args.yale,prepare.YHASH)
    ensure(DPC,Path('dpc.json'),manifest['dpc_sha256'])
    with ZipFile(args.yale) as z:
        Path('test.json').write_bytes(z.read('spider_data/test.json'))
        gold=json.loads(Path('test.json').read_bytes())
        Path('db').mkdir(exist_ok=True)
        for name,digest in manifest['database_sha256'].items():
            dest=Path('db',name+'.sqlite')
            dest.write_bytes(z.read(f'spider_data/test_database/{name}/{name}.sqlite'))
            verify(dest,digest)
    verify(Path('test.json'),manifest['test_json_sha256'])
    omni_path=Path('omni7.jsonl')
    if args.omni_projection:
        verify(args.omni_projection,manifest['omni_projection_sha256'])
        if args.omni_projection.resolve()!=omni_path.resolve():
            shutil.copyfile(args.omni_projection,omni_path)
    else:
        pins=json.loads(prepare.META.read_bytes())
        member=manifest['omni_member']
        body=prepare.get_member(prepare.directory()[member])
        assert hashlib.sha256(body).hexdigest()==pins['members'][member]['sha256']
        rows=json.loads(body)
        assert len(rows)==len(gold)==2147
        with omni_path.open('wb') as f:
            for i,(r,y) in enumerate(zip(rows,gold)):
                question=r['input_seq'].split('\nQuestion:\n')[1].split('\n\nInstructions:\n')[0]
                assert question==y['question'] and len(r['pred_sqls'])==8
                o=dict(id=i,db=y['db_id'],q=question,split=pins['split'][y['db_id']],samples=r['pred_sqls'])
                f.write((prepare.dumps(o)+'\n').encode())
    verify(omni_path,manifest['omni_projection_sha256'])
    print('Verified both complete releases, Yale test roster and 40 SQLite images.')

if __name__=='__main__':
    main()
