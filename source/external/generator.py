"""Seal the sampled inputs, then generate eight short original SQLite predictions."""
import argparse
import gzip
import json
import re
import sys
from pathlib import Path
from time import perf_counter

from frame import HERE,RT,dumps,lines,save,sha

def plan():
    source=lines(RT/'qa'); tables={r['id']:r for r in lines(RT/'tables')}
    base=[r for r in lines(RT/'requests.jsonl') if r['panel']=='TableQA']
    selected=sorted({r['db'] for r in base},key=lambda d:sha('identity-cost-v1|'+d))[:16]
    rows=[]
    for db in selected:
        t=tables[db]
        visible='CREATE TABLE '+t['name']+' ('+', '.join('col_'+str(i+1)+' '+typ for i,typ in enumerate(t['types']))+');\nColumn names from the source table:\n'+'\n'.join(f'col_{i+1} = {h}' for i,h in enumerate(t['header']))
        for r in sorted((r for r in base if r['db']==db),key=lambda r:r['key'])[:2]:
            prompt='Write one short, executable SQLite SELECT answering the question. Use the exact physical table and column identifiers from the schema. Return only a fenced SQL block.\n\n'+visible+'\n\nQuestion:\n'+source[int(r['id'])]['question']
            seed=int(sha('identity-cost-v1|generation|'+db+'|'+r['id'])[:8],16)
            rows.append(dict(db=db,id=r['id'],physical=t['name'],seed=seed,prompt=prompt))
    save(HERE/'gen-intake.json',[{k:r[k] for k in ('db','id','physical','seed')}|dict(prompt_sha=sha(r['prompt'])) for r in rows])
    save(RT/'generation-inputs.json',rows)

def generate(model,helpers):
    import mlx.core as mx
    from mlx_lm.generate import batch_generate
    sys.path.insert(0,str(helpers));from model import Flash
    # Use the same top-20, p=.95, unit-temperature sampling code as the locked prior.
    import importlib.util
    spec=importlib.util.spec_from_file_location('identity_locked_sampler',helpers/'generate.py')
    old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
    mx.set_cache_limit(768*1024**2)
    m=Flash(model);m.warm()
    dest=RT/'generated.jsonl';done={(r['db'],r['id']) for r in lines(dest)} if dest.exists() else set()
    for row in json.loads((RT/'generation-inputs.json').read_text()):
        if (row['db'],row['id']) in done:continue
        start=perf_counter();mx.random.seed(row['seed']);ids=m.tokens(row['prompt']);prefix=m.prefill(ids[:-1])
        res=batch_generate(m.model,m.tokenizer,[[ids[-1]]]*8,prompt_caches=[prefix]*8,max_tokens=224,sampler=old.sample,prefill_batch_size=8,completion_batch_size=8,return_token_ids=True)
        mx.synchronize(); elapsed=(perf_counter()-start)*1000
        texts=res.texts;sql=[]
        for s in texts:
            blocks=re.findall(r'```sql\s*(.*?)```',s,re.I|re.S)
            sql.append(blocks[-1].strip() if blocks else '')
        rec=dict(db=row['db'],id=row['id'],sql=sql,completions=texts,input_tokens=len(ids),output_tokens=list(map(len,res.token_ids)),seed=row['seed'],ms=elapsed)
        with dest.open('a') as f:f.write(dumps(rec)+'\n')
        print(row['id'],len(done)+1,round(elapsed),flush=True);done.add((row['db'],row['id']))
    raw=lines(dest);assert len(raw)==len(json.loads((RT/'generation-inputs.json').read_text()))
    save(HERE/'generated-seal.json',[{k:v for k,v in r.items() if k not in ('sql','completions')}|{'sql_hashes':list(map(sha,r['sql'])),'completion_hashes':list(map(sha,r['completions']))} for r in raw])

    expected=json.loads(Path(__file__).with_name('expected-generation-hashes.json').read_text())
    observed=json.loads((HERE/'generated-seal.json').read_text())
    assert len(expected)==len(observed)==32
    def hashes(row):return (row['db'],row['id'],row['sql_hashes'],row['completion_hashes'])
    if sorted(map(hashes,observed)) != sorted(map(hashes,expected)):
        raise ValueError('Fresh generated pool differs from the archived SQL/completion hashes')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['plan','generate']);p.add_argument('--model',type=Path);p.add_argument('--helpers',type=Path)
    a=p.parse_args();plan() if a.mode=='plan' else generate(a.model,a.helpers)
