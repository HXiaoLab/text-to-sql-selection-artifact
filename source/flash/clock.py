"""Four real singleton DB/model services. Source reconstruction imports are provenance-pinned."""
import argparse
import gc
import hashlib
import importlib
import json
from pathlib import Path
import platform
import sqlite3
import sys
from time import perf_counter_ns
from importlib.metadata import version

from raw_capture import digest,lines,materialize,connection,packed
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from policies.groups import serve
HERE=Path(__file__).resolve().parent
def ms(start):return (perf_counter_ns()-start)*1e-6
def run(root,weights,output):
    src=HERE
    sys.path.insert(0,str(src))
    forward=importlib.import_module('forward');prep=importlib.import_module('prepare')
    import mlx.core as mx
    selection=json.loads((HERE/'clock-selection.json').read_text())
    with (weights/'model.safetensors').open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()=='e3dc91463914589c961195f0d599b64ad5a448505d357ab4cac3b9e29acdf0e2'
    start=perf_counter_ns();model,t,labels=forward.load_model(weights);mx.synchronize()
    startup=ms(start)
    forward.forward(model,forward.tokens(t,'Reply Yes or No.'),labels);mx.synchronize()
    public=lines(root/'policy.jsonl')
    banks={str(q['qid']):q for q in lines(root/'groups.jsonl') if q['panel']=='primary'}
    output.mkdir(exist_ok=True)
    (output/'environment.json').write_text(json.dumps({'startup_ms':startup,'versions':{k:version(k) for k in ('mlx','mlx-lm','transformers','safetensors')},'sqlite':sqlite3.sqlite_version,'device':platform.machine(),'python':platform.python_version(),'software':'single full sequence; no cached prefix'},indent=2)+'\n')
    def service(q,b,goal,order,kind):
        mx.synchronize()
        start=perf_counter_ns()
        db=q['db_id'];sqls=q['candidates']
        path=root/'original'/db/(db+'.sqlite')
        c=connection(path);ddl=None;observed={};xp=[];vp=[];scores={g['slot']:g for g in b['groups']}
        def read(s):
            z=perf_counter_ns();st,arity,rows=materialize(c,sqls[s]);observed[s]=(st,arity,rows)
            out=(frozenset(rows),(arity,tuple(rows))) if st=='ok' else (None,None)
            xp.append({'s':s,'state':st,'ms':ms(z)})
            return out
        def buy(s):
            nonlocal ddl
            z=perf_counter_ns()
            if ddl is None: ddl=prep.schema(c)
            st,_,rows=observed[s];assert st=='ok'
            p=prep.prompt(ddl,q['question'],sqls[s],rows)
            tokens=forward.tokens(t,p);result=forward.forward(model,tokens,labels);mx.synchronize()
            result.update(slot=s,prompt_sha=digest(p),tokens=len(tokens),paid_ms=ms(z))
            vp.append(result)
            assert result['prompt_sha']==scores[s]['prompt_sha'] and len(tokens)==scores[s]['prompt_tokens']
            return result['p_yes']
        selected,trace,_,_=serve(sqls,kind,goal,order,{},read,buy)
        returned=sqls[selected];c.close();elapsed=ms(start)
        return {'db':db,'qid':str(q['qid']),'goal':goal,'order':order,'mode':kind,'slot':selected,'sha':digest(returned),'ms':elapsed,
                'x':xp,'v':vp,'trace':trace,'same_archived_logits':all((x['yes_logit'],x['no_logit'])==(scores[x['slot']]['yes_logit'],scores[x['slot']]['no_logit']) for x in vp)}
    with (output/'clock.jsonl').open('w') as f:
        for i,(db,idq) in enumerate(selection):
            b=banks[idq];q=public[int(idq)];assert q['db_id']==db
            # Uniform warmup doubles as independent live native reference for ALL group scores.
            ref=service(q,b,'R','source','native')
            ref.update(kind='warm_reference',index=0);print(packed(ref),file=f,flush=True)
            goals=['G','R'] if i%2==0 else ['R','G']
            for j,goal in enumerate(goals):
                orders=['source','mass','mass','source']
                if (i+j)%2:orders=orders[::-1];orders=['mass' if x=='source' else 'source' for x in orders]
                for k,order in enumerate(orders):
                    obs=service(q,b,goal,order,'classic')
                    assert obs['sha']==ref['sha']
                    obs.update(kind='timed',index=4*j+k+1)
                    print(packed(obs),file=f,flush=True)
            gc.collect()
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('runtime',type=Path);a.add_argument('model',type=Path);a.add_argument('output',type=Path);v=a.parse_args()
    run(v.runtime.resolve(),v.model.resolve(),v.output)
