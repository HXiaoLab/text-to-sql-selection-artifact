"""Real BF16 MLX next-token inference. Keep only numeric output in the repository."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import time

from certificate import certain, descending
from prepare import readlines, sample_key

def load_model(path):
    import mlx.core as mx
    from mlx_lm import load
    m,t=load(str(path))
    ids=[t.encode(x,add_special_tokens=False) for x in ['Yes','No']]
    assert all(len(x)==1 for x in ids),ids
    mx.eval(m.parameters())
    return m,t,[a[0] for a in ids]

def tokens(t,prompt):
    s=t.apply_chat_template([{'role':'user','content':prompt}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
    return t.encode(s,add_special_tokens=False)

def forward(model, ids, labels):
    import mlx.core as mx
    x=mx.array([ids])
    mx.eval(x)
    start=time.perf_counter()
    lm=model.language_model
    h=lm.model(x)[:, -1:, :]
    if lm.args.tie_word_embeddings:
        logits=lm.model.embed_tokens.as_linear(h)
    else:
        logits=lm.lm_head(h)
    pair=logits[0,-1,labels].astype(mx.float32)
    mx.eval(pair)
    ms=(time.perf_counter()-start)*1000
    a,b=map(float,pair.tolist())
    return dict(yes_logit=a,no_logit=b,p_yes=1/(1+math.exp(b-a)),ms=ms)

def pack(group,tok):
    g={k:v for k,v in group.items() if k!='prompt'}
    g.update(prompt_sha=hashlib.sha256(group['prompt'].encode()).hexdigest(),prompt_tokens=len(tok))
    return g

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['ledger','bench']); parser.add_argument('model',type=Path)
    parser.add_argument('prompts',type=Path);parser.add_argument('out',type=Path)
    args=parser.parse_args(); src=readlines(args.prompts)
    model,t,labels=load_model(args.model)
    # Warm up on a non-study prompt; exclude this from task latency.
    warm=forward(model,tokens(t,'Reply Yes or No.'),labels); print('warm ms',round(warm['ms']),flush=True)
    isbench=args.mode=='bench'
    if isbench: src=sorted([q for q in src if q['panel']=='primary' and len(q['groups'])>1],key=sample_key)[:6]
    existing=readlines(args.out) if args.out.exists() else []
    done={q['qid'] for q in existing}
    with args.out.open('a') as out:
        for idx,q in enumerate(src):
            if q['qid'] in done:continue
            gs=q['groups']
            tokenized=[tokens(t,g['prompt']) for g in gs]
            base={k:v for k,v in q.items() if k!='groups'}
            if not isbench:
                result=[]
                for g,ids in zip(gs,tokenized):
                    rec=pack(g,ids)
                    rec.update(forward(model,ids,labels) if len(gs)>1 else {'p_yes':None,'ms':0})
                    result.append(rec)
                base['groups']=result
            else:
                base['trials']=[]
                for name in (['full','bound'] if idx%2==0 else ['bound','full']):
                    known={};actions=[]
                    start=time.perf_counter()
                    for j in (range(len(gs)) if name=='full' else descending(gs)):
                        if name=='bound' and certain(gs,known) is not None: break
                        score=forward(model,tokenized[j],labels)
                        known[j]=score['p_yes'];actions.append(dict(group=j,**score))
                    win=certain(gs,known);assert win is not None
                    base['trials'].append(dict(method=name,slot=gs[win]['slot'],ms=(time.perf_counter()-start)*1000,actions=actions))
            out.write(json.dumps(base,separators=(',',':'))+'\n');out.flush()
            if idx % 25==0:print(idx+1,'/',len(src),flush=True)

if __name__=='__main__': main()
