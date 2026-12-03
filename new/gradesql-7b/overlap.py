"""Match the archived verifier panel to this release by DB, question and all ordered SQL hashes."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

SHA={'flash_o':'b78be9f7ffb6a7f34351f9d30f69b25bfe1b14527d94ca38ad88b454a11f70bd','joint_input_omni':'deab9cd614484bee41e5767b8ffd536364bf007f95870bbdc2cc6fd0b389c7a0'}
def read(z,name):
    data=z.read(name);assert hashlib.sha256(data).hexdigest()==SHA[name]
    if name=='joint_input_omni':data=gzip.decompress(data)
    return [json.loads(line) for line in data.splitlines()]
def project(z):
    roster=read(z,'joint_input_omni'); scores={r['qid']:r for r in read(z,'flash_o')}
    assert len(roster)==len(scores)==80
    out=[]
    for r in roster:
        raw=scores[r['id']];assert raw['db_id']==r['db'] and len(r['slots'])==8
        out.append({'q':r['id'],'family':r['db'],'slots':r['slots'],'groups':len(raw['groups']),'paid':sum(g['p_yes'] is not None for g in raw['groups'])})
    return out
def match(capture,ref):
    ref={r['q']:r for r in ref}
    data={}
    for role in ('natural','stress'):
        matches=[]
        for r in capture:
            if r['role']!=role or r['q'] not in ref:continue
            v=ref[r['q']]
            h=[r['executions'][s['text']]['sql_hash'] for s in r['slots']]
            assert r['family']==v['family'] and h==v['slots']
            matches.append({k:v[k] for k in ('q','family','groups','paid')})
        data[role]=sorted(matches,key=lambda r:r['q'])
    return data
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('bundle',type=Path);ap.add_argument('capture',type=Path);ap.add_argument('outdir',type=Path);o=ap.parse_args()
    with ZipFile(o.bundle) as z:archive=project(z)
    q=json.loads(o.capture.read_bytes())
    for fname,obj in [('flash-roster.json',archive),('overlap.json',match(q,archive))]:
        (o.outdir/fname).write_text(json.dumps(obj,sort_keys=True,indent=2)+'\n')
