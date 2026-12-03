"""SSH worker only. Release class IDs, opaque keys, costs and scalar numeric evidence."""
from collections import defaultdict
import filecmp
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import sqlite3
import struct
from tempfile import TemporaryDirectory
import time

import torch
from transformers import AutoTokenizer, StoppingCriteria, StoppingCriteriaList
from acquire import write


def typed(v):
    if v is None: return ['n']
    if isinstance(v,bytes): return ['b',v.hex()]
    if isinstance(v,str): return ['s',v]
    if isinstance(v,int): return ['i',v]
    if isinstance(v,float): return ['f',v.hex()]
    raise TypeError(type(v).__name__)


def execute(conn,text,path):
    t=time.monotonic();limit=t+30;conn.set_progress_handler(lambda:int(time.monotonic()>limit),1000)
    try:
        if not text: raise ValueError('empty extraction')
        c=conn.execute(text)
        if c.description is None: raise ValueError('no result')
        h=sha256();n=0
        with path.open('wb') as f:
            def save(value):
                b=(json.dumps(value,ensure_ascii=True,separators=(',',':'))+'\n').encode();h.update(b);f.write(b)
            save(len(c.description))
            for row in c:
                if time.monotonic()>limit: raise TimeoutError()
                save([typed(v) for v in row]);n+=1
        return (2 if n else 1,h.hexdigest(),n),time.monotonic()-t
    except (sqlite3.Error,TimeoutError,ValueError):
        return (0,None,0),time.monotonic()-t
    finally: conn.set_progress_handler(None,0)


def local_id(xs,x):
    if x not in xs: xs.append(x)
    return xs.index(x)


class AtDecision(StoppingCriteria):
    def __init__(self,yes,no): self.yes,self.no=yes,no
    def __call__(self,input_ids,scores,**kwargs):
        return (input_ids[:,-1]==self.yes) | (input_ids[:,-1]==self.no)


def score(model,inputs,yes,no,seed,*,full=False):
    torch.manual_seed(seed);torch.cuda.manual_seed_all(seed);torch.cuda.synchronize();started=time.monotonic()
    with torch.inference_mode():
        extra={} if full else dict(stopping_criteria=StoppingCriteriaList([AtDecision(yes,no)]))
        out=model.generate(**inputs,max_new_tokens=10,return_dict_in_generate=True,output_scores=True,use_cache=False,**extra)
    torch.cuda.synchronize();secs=time.monotonic()-started
    ids=out.sequences[0,inputs.input_ids.shape[1]:].tolist()
    for idx,token in enumerate(ids):
        if token==yes:return torch.softmax(out.scores[idx],dim=-1)[0,yes].item(),idx+1,len(ids),secs
        if token==no:return 0.,idx+1,len(ids),secs
    return .5,0,len(ids),secs


def main():
    start=time.monotonic()
    tok=AutoTokenizer.from_pretrained('weights/base');yes,no=[tok.convert_tokens_to_ids(t) for t in ('ĠYes','ĠNo')]
    from stream_bf16 import load
    m,placement=load()
    write('environment.json',dict(seconds=time.monotonic()-start,versions={k:importlib.metadata.version(k) for k in ['torch','transformers','peft']},cuda=torch.version.cuda,device=torch.cuda.get_device_name(),dtype=str(m.dtype),parameters=m.num_parameters(),sqlite=sqlite3.sqlite_version,placement=placement,scoring=m.generation_config.to_diff_dict()))
    rows=json.loads(Path('private-input.json').read_bytes());pools=json.loads(Path('private-pools.json').read_bytes()); ledger=[];allkeys={}
    for row,slots in zip(rows,pools,strict=True):
        q=row['q'];dest=Path('verified')/f'{q}.json';dest.parent.mkdir(exist_ok=True)
        if not row['available']:
            ledger.append(dict(q=q,family=row['family'],missing=True,slots=[],executions=[],verifications=[]));continue
        if dest.exists():
            old=json.loads(dest.read_bytes()); ledger.append(old);allkeys.update({v['hash']:q for v in old['verifications']});continue
        sql_meta=[];vmeta=[];programs=[];keys=[];complete=[];params=[];slotids=[];checked={}
        conn=sqlite3.connect(Path('data',f"{row['family']}.db").resolve().as_uri()+'?mode=ro',uri=True);conn.execute('PRAGMA query_only=ON')
        with TemporaryDirectory() as tdir:
            root=Path(tdir)
            for text in slots:
                tid=local_id(programs,text);path=root/str(tid)
                if tid not in checked:
                    (tier,digest,nrows),seconds=execute(conn,text,path)
                    out_id=tid
                    if tier:
                        for earlier,(etier,edigest,ecid) in checked.items():
                            if etier and digest==edigest and filecmp.cmp(path,root/str(earlier),shallow=False):out_id=ecid;break
                    checked[tid]=(tier,digest,out_id);sql_meta.append(dict(text=tid,tier=tier,result=out_id,result_hash=digest,rows=nrows,issued=bool(text),seconds=seconds,sql_hash=sha256(text.encode()).hexdigest()))
                tier,_,out_id=checked[tid]
                prompt='Question: '+row['question']+'\n'+row['ddl']+'\n'+row['question']+'\nSQL: '+text+'\nIs the SQL correct?'
                input_obj=tok(prompt,return_tensors='pt');item=tuple(input_obj.input_ids[0].tolist());key=local_id(keys,item)
                if key==len(params): params.append(input_obj)
                slotids.append(dict(text=tid,key=key,tier=tier,result=out_id))
        conn.close()
        for key,(ids,inputs) in enumerate(zip(keys,params,strict=True)):
            digest=sha256(struct.pack('<'+'I'*len(ids),*ids)).hexdigest();seed=int(digest[:8],16)%2147483647
            # An across-request cache hit would require separate accounting; flag any for review.
            other=allkeys.get(digest);allkeys[digest]=q
            print('oracle request',q,key,flush=True)
            inputs=inputs.to('cuda');value,position,length,seconds=score(m,inputs,yes,no,seed)
            print('finished scalar',q,key,round(seconds,2),flush=True)
            item=dict(key=key,hash=digest,tokens=len(ids),score=value,decision_position=position,decoded_length=length,seconds=seconds,prior_question=other)
            if key==0 and q%8==0:
                check=score(m,inputs,yes,no,seed,full=True);item.update(repeat_score=check[0],repeat_position=check[1],repeat_length=check[2],repeat_seconds=check[3]);assert check[:2]==(value,position)
            vmeta.append(item)
        report=dict(q=q,family=row['family'],slots=slotids,executions=sql_meta,verifications=vmeta);write(dest,report);ledger.append(report)
        if (q+1)%8==0:print('verified arrivals',q+1,flush=True)
    assert len(ledger)==64;write('ledger.json',ledger)
    from supplement import supplement
    supplement(m)

if __name__=='__main__':main()
