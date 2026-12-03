"""Verify public source files and prepare an SSH-worker archive, retaining only the 40 target images."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

OMNI_MEMBER='OmniSQL_eval_results/OmniSQL-7B_test_spider/sampling_.json'
OMNI_ZIP='4319fb3534debf020c6930ff4f7c50a21269cd43f6f0daaa9310a720cb173cd2'
OMNI_SHA='e810d558baaeb275d4065ef537f88eedeea50cc24ecc7ad22e7a90617f8f8c40'
YALE='00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b'

def build(yale,omni,output):
    assert sha256(yale.read_bytes()).hexdigest()==YALE
    if omni.suffix=='.zip':
        assert sha256(omni.read_bytes()).hexdigest()==OMNI_ZIP
        with ZipFile(omni) as z: data=z.read(OMNI_MEMBER)
    else:data=omni.read_bytes()
    assert sha256(data).hexdigest()==OMNI_SHA
    with ZipFile(yale) as orig, ZipFile(output,'w',ZIP_DEFLATED,compresslevel=8) as out:
        source=json.loads(orig.read('spider_data/test.json'))
        metadata=[{'db':r['db_id'],'q':r['question']} for r in source]
        out.writestr('sampling.json',data)
        out.writestr('metadata.json',json.dumps(metadata,ensure_ascii=True))
        for db in sorted({r['db'] for r in metadata}):
            out.writestr(f'data/{db}.sqlite',orig.read(f'spider_data/test_database/{db}/{db}.sqlite'))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('yale',type=Path);p.add_argument('omni',type=Path);p.add_argument('output',type=Path)
    args=p.parse_args();build(args.yale,args.omni,args.output)
