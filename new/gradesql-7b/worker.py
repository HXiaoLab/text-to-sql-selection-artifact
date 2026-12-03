"""Worker only. Execute the independent exhaustive reference and release numeric outcomes."""
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sqlite3
import struct
import time

import torch
from transformers import AutoTokenizer
from loader import load
from screen import dump
from native_scalar import score

def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    root=Path(os.environ['GRADE_BASE']); started=time.monotonic()
    assert sha(root/'model.safetensors')=='dbdd444b3233a3decb600547c8d3cda0e0118c7cfe8085b68a05c519b0e80b01'
    assert sha('weights/adapter/adapter_model.safetensors')=='18464fc6679d9a52a5f6a0252ead20e9f613a7947f60b2f2dabf65e64980c636'
    assert sha('weights/adapter/adapter_config.json')=='50e21e1921cd6ae2a487522ff20bf355b02590d4782105a96740acedff331644'
    captures=json.loads(Path('capture.json').read_bytes());priv=json.loads(Path('private.json').read_bytes())
    tok=AutoTokenizer.from_pretrained(root);yes,no=[tok.convert_tokens_to_ids(t) for t in ('ĠYes','ĠNo')]
    model,placement=load()
    assert model.dtype==torch.float16
    dump('environment.json',dict(parameters=model.num_parameters(),dtype=str(model.dtype),placement=placement,setup_seconds=time.monotonic()-started,sqlite=sqlite3.sqlite_version,cuda=torch.version.cuda,device=torch.cuda.get_device_name(),versions={p:importlib.metadata.version(p) for p in ('torch','transformers','peft','accelerate')},decoding=model.generation_config.to_diff_dict()))
    score_dir=Path('score-log');score_dir.mkdir(exist_ok=True)
    first={k:next(row['q'] for row in captures if row['role']==k) for k in {r['role'] for r in captures}}
    ledger=[]
    for rec,p in zip(captures,priv,strict=True):
        assert rec['q']==p['q']
        known={};verified=[]
        for text,sql in enumerate(p['programs']):
            prompt='Question: '+p['question']+'\n'+p['schema']+'\n'+p['question']+'\nSQL: '+sql+'\nIs the SQL correct?'
            inputs=tok(prompt,return_tensors='pt');ids=tuple(inputs.input_ids[0].tolist())
            if ids not in known:
                key=len(known);known[ids]=key;dig=hashlib.sha256(struct.pack('<'+'I'*len(ids),*ids)).hexdigest()
                dest=score_dir/f"{rec['q']}-{key}.json"
                if dest.exists():
                    v=json.loads(dest.read_bytes());assert v['hash']==dig
                else:
                    seed=int(dig[:8],16)%2147483647;inputs=inputs.to('cuda')
                    value,pos,count,secs=score(model,inputs,yes,no,seed)
                    v=dict(key=key,hash=dig,tokens=len(ids),score=value,decision_position=pos,decoded_length=count,seconds=secs,prior_question=None)
                    if rec['q']==first[rec['role']] and key==0:
                        other=score(model,inputs,yes,no,seed,full=True)
                        v.update(repeat_score=other[0],repeat_position=other[1],repeat_length=other[2],repeat_seconds=other[3])
                        assert other[:2]==(value,pos)
                    dump(dest,v)
                verified.append(v)
            for s in rec['slots']:
                if s['text']==text:s['key']=known[ids]
        assert len(verified)==len(known)
        rec['verifications']=verified;ledger.append(rec)
        dump('progress.json',dict(arrivals=len(ledger),total=len(captures),scores=sum(len(r['verifications']) for r in ledger),seconds=time.monotonic()-started))
    dump('ledger.json',ledger);print('oracle complete',len(ledger),flush=True)
if __name__=='__main__':main()
