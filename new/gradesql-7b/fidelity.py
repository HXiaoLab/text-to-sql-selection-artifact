"""SSH only. Call the two pinned publisher functions; export numerical agreement."""
import ast
import contextlib
import gc
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import struct
import time

import torch
from transformers import AutoTokenizer
from loader import load
from screen import dump

PIN='c290ce1e723c06b98d87f69c2900e8a67e8c26629963e032db490fcab9305137'
def publisher(name,env):
    raw=Path('publisher.py').read_bytes();assert sha256(raw).hexdigest()==PIN
    f=next(f for f in ast.parse(raw).body if getattr(f,'name','')==name)
    # Runtime annotations require upstream imports that do not affect function behavior.
    env=dict(env); exec(compile('from __future__ import annotations\n'+ast.unparse(f),'publisher.py','exec'),env)
    return env[name]

class Config:
    def get_config(self):return {'inference':{'timeout_sql':30}}

def main():
    start=time.monotonic()
    ledger=json.loads(Path('ledger.json').read_bytes());pr={r['q']:r for r in json.loads(Path('private.json').read_bytes())}
    tok=AutoTokenizer.from_pretrained(os.environ['GRADE_BASE']);model,_=load();scorer=publisher('extract_yes_no_logits',{'torch':torch,'gc':gc})
    checked=[]
    for label in ('natural','stress'):
        row=next(r for r in ledger if r['role']==label);v=row['verifications'][0];p=pr[row['q']]
        prompt='Question: '+p['question']+'\n'+p['schema']+'\n'+p['question']+'\nSQL: '+p['programs'][0]+'\nIs the SQL correct?'
        ids=tok(prompt).input_ids;dig=sha256(struct.pack('<'+'I'*len(ids),*ids)).hexdigest();assert dig==v['hash'];seed=int(dig[:8],16)%2147483647
        torch.manual_seed(seed);torch.cuda.manual_seed_all(seed);torch.cuda.synchronize();t=time.monotonic()
        captured=io.StringIO()
        with contextlib.redirect_stdout(captured):value=scorer(prompt,model,tok,max_new_tokens=10)
        torch.cuda.synchronize();secs=time.monotonic()-t
        assert '[Error]' not in captured.getvalue()
        checked.append(dict(q=row['q'],role=label,key=0,native=value,recorded=v['score'],matched=value==v['score'],seconds=secs))
    decisions=[]
    for row in ledger:
        slots=row['slots'];vs={v['key']:v['score'] for v in row['verifications']}
        env={'Config':Config,'execute_query':lambda i,db,timeout:{'score':slots[i]['tier']/2,'data':[]},'score_orm':lambda *args:[vs[s['key']] for s in slots]}
        native=publisher('double_ranking_queries',env)
        w=native(list(range(len(slots))),row['family'],'','','',None,row['q'])
        expected=max(range(len(slots)),key=lambda i:(slots[i]['tier'],vs[slots[i]['key']],-i))
        decisions.append(dict(q=row['q'],native=w,recorded=expected,matched=w==expected))
    dump('fidelity.json',dict(publisher_sha256=PIN,checks=checked,decisions=decisions,wall_seconds=time.monotonic()-start))
if __name__=='__main__':main()
