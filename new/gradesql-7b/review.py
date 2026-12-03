"""Verify package hashes and regenerate numerical results into an empty directory."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import overlap
import report

HERE=Path(__file__).resolve().parent

def run(out):
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):raise ValueError('fresh empty output directory required')
    checked=0
    for line in (HERE/'SHA256SUMS').read_text().splitlines():
        digest,name=line.split('  ',1);relative=Path(name)
        assert not relative.is_absolute() and '..' not in relative.parts
        assert sha256((HERE/relative).read_bytes()).hexdigest()==digest,name
        checked+=1
    inp=HERE/'evidence'
    with TemporaryDirectory() as tmp:
        path=Path(tmp)
        for n in ('ledger.json','screen.json'):shutil.copyfile(inp/n,path/n)
        report.main(path)
        ledger=json.loads((path/'ledger.json').read_bytes());bank=json.loads((inp/'flash-roster.json').read_bytes())
        (path/'overlap.json').write_text(json.dumps(overlap.match(ledger,bank),sort_keys=True,indent=2)+'\n')
        for n in ('paired.json','summary.json','overlap.json'):
            assert (path/n).read_bytes()==(inp/n).read_bytes(),n
            shutil.copyfile(path/n,out/n)
    expected_meta=json.loads((inp/'base-metadata.json').read_bytes())
    validated_meta=json.loads((inp/'base-checked.json').read_bytes())
    assert validated_meta=={name:v['oid'] for name,v in expected_meta.items()} and len(validated_meta)==8
    e=json.loads((inp/'environment.json').read_bytes());assert e['dtype']=='torch.float16' and e['parameters']==7615616512
    fidelity=json.loads((inp/'fidelity.json').read_bytes())
    assert len(fidelity['checks'])==2 and all(x['matched'] and x['native']==x['recorded'] for x in fidelity['checks'])
    assert len(fidelity['decisions'])==len(ledger)
    paired=json.loads((out/'paired.json').read_bytes())
    assert all(f['q']==p['q'] and f['native']==f['recorded']==p['reference_slot'] for f,p in zip(fidelity['decisions'],paired,strict=True))
    schemas=json.loads((inp/'schema-audit.json').read_bytes())
    assert schemas['member_sha256']=='c7a0f2720072db5d8cc446f31a380bb628192428b7c734807d27d5bcec148a79'
    assert all(schemas[k]['db_match']==schemas[k]['question_match']==schemas[k]['schema_match']==schemas[k]['n'] for k in ('natural','stress'))
    src=json.loads((inp/'source.json').read_bytes());assert len(src)==40 and sum(r['requests'] for r in src)==2147 and len({r['sha256'] for r in src})==40
    obj=json.loads((out/'summary.json').read_bytes())
    final={'hashes_passed':checked,'arrivals':obj['natural']['questions']+obj['stress']['questions'],'checks':obj['audit']}
    (out/'review.json').write_text(json.dumps(final,sort_keys=True,indent=2)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True)
    run(p.parse_args().output)
