"""Exhaustive blinded acquisition, checkpointed per question. No service claims."""
import asyncio, itertools, time, hashlib, math
from pathlib import Path
from common import check,put,get,stamp,progress,job_id,writecsv
from panel import USER,SUFFIX
from server import outfile

PANELS={'dpc':(500,4138),'ops':(1534,22568)}
JUDGES=('q7','phi','q14','q32')

def native(raw,model):
    if model!='phi':return raw
    header='<|im_start|>system\n'
    check(raw.startswith(header) and raw.endswith(SUFFIX),'ChatML envelope')
    system,user=raw[len(header):-len(SUFFIX)].split(USER,1)
    return ('<|im_start|>system<|im_sep|>'+system+'<|im_end|>'
            '<|im_start|>user<|im_sep|>'+user+'<|im_end|><|im_start|>assistant<|im_sep|>')

def panels(name,smoke):
    from expanded import iter_panel
    it=iter(iter_panel(name))
    if not smoke:yield from it;return
    yielded=0
    for q in it:
        if len(q.pairs)>=1 and (yielded==0 or len(q.texts)==(5 if name=='dpc' else 8)):
            yield q
            yielded+=1
            if yielded==2:return
    raise ValueError('smoke data missing')

def prompt_list(q,model):
    return [native(p[key],model) for p in q.pairs for key in ('prompt','reverse')]

def tokencheck(tok,raw,model):
    h='<|im_start|>system\n'
    system,user=raw[len(h):-len(SUFFIX)].split(USER,1)
    expected=tok.apply_chat_template([dict(role='system',content=system),dict(role='user',content=user)],
                                     tokenize=False,add_generation_prompt=True)
    check(native(raw,model)==expected,'chat template mismatch')

def spec(q,model,name):
    prompts=prompt_list(q,model)
    return dict(model=model,panel=name,qid=q.qid,db=q.db,n=len(q.texts),first5=q.first5,
                pairs=len(q.pairs),inputs=stamp([hashlib.sha256(p.encode()).hexdigest() for p in prompts]),
                layout=stamp([q.labels,[(p['i'],p['j'],p['a'],p['b']) for p in q.pairs]]))

def location(out,name,q):
    return out/name/f'q{q.qid:05}.json'

def unpack(q,meta,row):
    check(row['input']==meta,'input mismatch')
    check(len(row['observations'])==2*len(q.pairs),'partial matrix')
    result=[]
    for j,p in enumerate(q.pairs):
        pair=[]
        for k,rev in enumerate((False,True)):
            a=row['observations'][2*j+k]
            check(a['label'] in ('A','B') and 0<a['tokens']<=8191 and
                  a['elapsed_ns']>=0 and a['ordinal']==2*j+k,'invalid response')
            pair.append(p['a' if (a['label']=='A')!=rev else 'b'])
        result.append(pair)
    check(result==row['wins'],'orientation drift')
    return result

async def collect(client,q,model,name,session,salt,gate,tokenizer=None):
    prompts=prompt_list(q,model)
    # Fast byte bound for the byte-level tokenizers, exact length on larger inputs.
    if tokenizer is not None:
        for s in prompts:
            if len(s.encode())>=8192:
                check(len(tokenizer.encode(s,add_special_tokens=False))<8192,'input exceeds context, no truncation')
    async def ask(i,s):
        async with gate:
            ans=await client.ask([s],salt)
        check(len(ans['labels'])==1 and ans['usage']['completion_tokens']==1,'bad output')
        return dict(ordinal=i,label=ans['labels'][0],tokens=ans['usage']['prompt_tokens'],
                    elapsed_ns=ans['client_observed_ns']-ans['issue_ns'])
    obs=await asyncio.gather(*(ask(i,s) for i,s in enumerate(prompts)))
    wins=[[p[obs[2*j]['label'].lower()],p['b' if obs[2*j+1]['label']=='A' else 'a']]
          for j,p in enumerate(q.pairs)]
    row=dict(input=spec(q,model,name),observations=obs,wins=wins,session=session,utc_ns=time.time_ns())
    unpack(q,row['input'],row)
    return row

async def run(out,model,client,session,smoke=False,tokenizer=None):
    gate=asyncio.Semaphore(32)
    for name,(n,edges) in PANELS.items():
        total=2 if smoke else n
        start=time.monotonic()
        it=iter(panels(name,smoke))
        pos=charged=base=0
        salt=job_id()+job_id()
        if tokenizer:tokencheck(tokenizer,next(p for q in panels(name,smoke) for p in prompt_list(q,'q7')),model)
        while chunk:=list(itertools.islice(it,8)):
            async def process(q):
                dest=location(out,name,q)
                if dest.exists():
                    unpack(q,spec(q,model,name),get(dest))
                    return False
                row=await collect(client,q,model,name,session,salt,gate,tokenizer)
                put(dest,row)
                return True
            changes=await asyncio.gather(*(process(q) for q in chunk))
            base+=changes.count(False)
            pos+=len(chunk)
            charged+=sum(len(q.pairs)*2 for q in chunk)
            if pos==total or pos%40==0 or pos==8:
                progress(model+' '+name,pos,total,start,base)
        check(pos==total and (smoke or charged==2*edges),'inventory changed')

def verify(out,model,smoke=False,analyze=False,sessions=None):
    stats={}
    for name,(n,edges) in PANELS.items():
        seen=set()
        billed=tokens=0
        rows=[]
        for q in panels(name,smoke):
            if analyze and len(seen)%200==0:print('CPU 回放',model,name,len(seen),'/',n,flush=True)
            check(q.qid not in seen,'repeated question')
            seen.add(q.qid)
            row=get(location(out,name,q))
            if sessions is not None:check(row['session'] in sessions,'acquisition session mismatch')
            wins=unpack(q,spec(q,model,name),row)
            billed+=len(row['observations'])
            tokens+=sum(v['tokens'] for v in row['observations'])
            if analyze:
                import replay
                for draws in ([5] if name=='dpc' else [5,8]):
                    records=replay.analyze(q,wins,draws)
                    replay.add_minima(records,q,wins,draws)
                    for result in records:
                        rows.append({**result,'panel':name,'model':model})
        check(len(seen)==(2 if smoke else n) and (smoke or billed==2*edges),'missing judgments')
        check(len(list((out/name).glob('q*.json')))==len(seen),'extra questions')
        stats[name]=dict(questions=len(seen),calls=billed,prompt_tokens=tokens)
        if rows:
            writecsv(out/(name+'-questions.csv'),rows)
            writecsv(out/(name+'-summary.csv'),replay.summarize(rows))
    return stats

def selfcheck():
    from panel import load_panel
    import tempfile
    class Fake:
        async def ask(self,prompts,salt):
            return dict(labels=['A'],usage=dict(prompt_tokens=10,completion_tokens=1),issue_ns=2,client_observed_ns=4)
    with tempfile.TemporaryDirectory() as tmp:
        q=next(q for q in load_panel() if len(q.texts)==5)
        q.first5=5
        for model in ('q7','phi'):
            p=Path(tmp)/'one.json'
            row=asyncio.run(collect(Fake(),q,model,'dpc','fixture','s',asyncio.Semaphore(32)))
            put(p,row)
            wins=unpack(q,spec(q,model,'dpc'),get(p))
            assert wins==[[v['a'],v['b']] for v in q.pairs]
            row['wins'][0].reverse()
            try:unpack(q,spec(q,model,'dpc'),row)
            except ValueError:pass
            else:raise AssertionError()
    for name,(n,edges) in PANELS.items():
        count=billed=old=five=0
        seen=set()
        for q in panels(name,False):
            assert q.qid not in seen and 1<=q.first5<=min(5,len(q.texts)) and len(q.texts)<=8
            seen.add(q.qid)
            count+=1; billed+=len(q.pairs); old+=q.old; five+=math.comb(q.first5,2)
        assert (count,billed,old,five)==(n,edges,132 if name=='dpc' else 0,4138 if name=='dpc' else 9436)
        print(name,count,'题',billed*2,'双向调用/模型')
