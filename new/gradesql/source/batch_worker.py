"""Run from the SSH worker job directory. Only safe stage/counter status is printed."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import time

HERE=Path.cwd(); PY=Path(sys.executable); start=time.monotonic()

def run(name,*args):
    print('stage',name,flush=True);st=time.monotonic()
    with open(name+'.log','a',encoding='utf8') as log:
        subprocess.run([str(PY),'-u',*args],stdout=log,stderr=subprocess.STDOUT,check=True)
    return time.monotonic()-st


def stage():
    costs={}
    with ThreadPoolExecutor(4) as ex:
        f={name:ex.submit(run,'fetch-'+name,'acquire.py',name) for name in ('base','adapter','generator','data')}
        for name in ('data','generator'):costs[name]=f[name].result()
        costs['generation']=run('generation','generate.py')
        for name in ('adapter','base'):costs[name]=f[name].result()
    if not Path('weights/base_sharded/model.safetensors.index.json').exists():costs['repack']=run('repack','shard.py','weights')
    costs['verify']=run('verify','verify_worker.py');costs['stability']=run('stability','qualify.py');costs['pair_scan']=run('pair-scan','pair_scan.py');costs['weight_audit']=run('weight-audit','weight_audit.py');costs['wall_seconds']=time.monotonic()-start
    Path('run-cost.json').write_text(json.dumps(costs)+'\n',encoding='utf8')

if __name__=='__main__':stage()
