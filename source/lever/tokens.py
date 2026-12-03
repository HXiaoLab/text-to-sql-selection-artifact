"""Reconstruct author T5 prompts/512-token vectors and original question-local physical batches."""
from collections import defaultdict
import argparse
import json
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile
import pandas as pd
from transformers import AutoTokenizer
from execute import digest,packed
import gzip
def lines(path):
    with gzip.open(path,"rt") as f:return [json.loads(s) for s in f]
def compact(path,rows):
    with gzip.open(path,"wt") as f:
        for r in rows:f.write(packed(r)+"\n")

def prompt(q,p):
    raw=p['exec_result']
    result=raw if isinstance(raw,str) else pd.DataFrame.from_dict(raw,orient='tight').to_string(index=False)[:5000]
    return f"-- question: {q}\n-- SQL:\n{p['lower_code']}\n-- exec result:\n/*\n{result}\n*/".replace('\n','|')
def rank(q):return digest('identity-clock-v1|'+q['db']+'|'+str(q['id']))
def run(work,out,private):
    model=work/'lever-model';tok=AutoTokenizer.from_pretrained(str(model),use_fast=True)
    selected={};public=[];private_rows=[];tape=lines(out/'lever-tape.jsonl.gz')
    for q in tape:
        if q['db'] not in selected or rank(q)<rank(selected[q['db']]):selected[q['db']]=q
    panel_ids={q['id'] for q in selected.values()}
    with ZipFile(work/'lever.zip') as z,z.open('spider/spider_codex_verification_dev.jsonl') as f:
        for q,encoded in zip(tape,f,strict=True):
            row=json.loads(encoded);started=perf_counter()
            full=[prompt(row['metadata']['question'],p) for p in row['generated_programs']]
            ts=tok(full,truncation=True,max_length=512)['input_ids'];prep_time=(perf_counter()-started)*1000
            order=sorted(range(len(ts)),key=lambda j:len(ts[j]));batch={j:k//12 for k,j in enumerate(order)}
            sig=[digest(packed(s)) for s in ts]
            public.append({'id':q['id'],'db':q['db'],'tokens':sig,'tokens_n':[len(v) for v in ts],
                        'prompt':[digest(p) for p in full],'batch':[batch[j] for j in range(len(ts))]})
            if q['id'] in panel_ids:
                private_rows.append({'id':q['id'],'db':q['db'],'sql':[p['code'] for p in row['generated_programs']],
                      'tokens':ts,'token_shas':sig,'prior':[s['prior'] for s in q['slots']],
                      'output':[('ok',s['ord']) if s['status']=='ok' and not s['volatile'] and not s['unordered_limit'] else ('raw',s['sha']) for s in q['slots']],
                      'prep_ms':prep_time,'archive_winner':q['old_single']})
    assert sum(sum(r['tokens_n']) for r in public)==2033633
    compact(out/'lever-tokens.jsonl.gz',public)
    private.write_text('\n'.join(packed(x) for x in private_rows)+'\n')
    seal=[{'db':r['db'],'id':r['id'],'hash':rank(r),'inputs':digest(packed({k:v for k,v in r.items() if k not in ('prep_ms','archive_winner')}))} for r in sorted(private_rows,key=rank)]
    assert seal == json.loads(Path(__file__).with_name('lever-clock-manifest.json').read_text())
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('work',type=Path);p.add_argument('out',type=Path);p.add_argument('private',type=Path);a=p.parse_args();run(a.work,a.out,a.private)
