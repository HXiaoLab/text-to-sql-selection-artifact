"""Native batch service and stopping certificate from the E2 worker."""
from collections import defaultdict
import math
import struct
import time
from native_helpers import prompt
from scoring import f32, ulp32
from policy import guard, sha, serial

T=time.perf_counter_ns

def pk(ids):return sha(struct.pack('>'+str(len(ids))+'I',*ids))
def logp_hash(vals):return sha(b''.join(struct.pack('>f',v) for v in vals))
def state_label(db,text,certs):
    v=certs.get((db,text))
    return ('rows',v['ordered']) if v and v['status']=='ok' else ('literal',text)

def render(q,scorer):
    programs=q['programs']; formatted=[prompt(q['question'],p) for p in programs]
    with scorer.tokenizer_lock:
        tokens=list(map(tuple,scorer.tok(formatted,truncation=True,max_length=512)['input_ids']))
    priors=[f32(p['gen_prob']) for p in programs];groups=defaultdict(list)
    for i,k in enumerate(tokens):groups[k].append(i)
    order=list(dict.fromkeys(tokens[j] for j in sorted(range(len(tokens)),key=lambda j:-priors[j])))
    return dict(texts=[p['code'] for p in programs],tokens=tokens,priors=priors,groups=groups,order=order,
                previews=[None if isinstance(p['exec_result'],str) else serial(p['exec_result']) for p in programs])
def live(m,observed):
    priors=m['priors'];values={i:f32(priors[i]+v) for k,v in observed.items() for i in m['groups'][k]}
    winner=max(values,key=lambda i:(values[i],-i)) if values else None
    floor=(values[winner],-winner) if values else (-math.inf,-len(priors))
    viable=[] if winner is None else [winner]
    for k,ix in m['groups'].items():
        if k in observed:continue
        top=max(priors[i] for i in ix);eps=2*ulp32(max(abs(floor[0]),abs(top))) if observed else math.inf
        earlier=-math.inf
        for i in ix:
            if priors[i]>earlier and top-priors[i]<=eps and (priors[i],-i)>floor:viable.append(i)
            earlier=max(earlier,priors[i])
    return viable

def solve(q,m,B,arm,certs,getcert,forward,audit_tail=False):
    texts=m['texts'];db=q['db'];order=m['order'];seen={};blocks=[];reads=[];exec_ns=0
    def fetch(i):
        nonlocal exec_ns
        k=db,texts[i]
        if k not in certs:
            t=T();v,d=getcert(k); exec_ns+=T()-t;certs[k]=v
            reads.append((i,d))
    if arm=='U':
        for i in range(len(texts)):fetch(i)
    def endpoint(vis,do_gate):
        viable=live(m,vis);rep=min(viable)
        if arm in ('PR','R'):
            ok=all(texts[i]==texts[rep] for i in viable)
        else:
            labels=[state_label(db,texts[i],certs) for i in viable]
            ok=all(label==labels[0] for label in labels)
        if not ok and arm=='S' and do_gate:
            distinct={texts[i]:i for i in reversed(sorted(viable))}
            ix=sorted(distinct.values())
            missing=[i for i in ix if (db,texts[i]) not in certs]
            known=[state_label(db,texts[i],certs) for i in ix if i not in missing]
            if (0<len(missing)<=2-len(reads) and len(set(known))<=1 and not any(l[0]=='literal' for l in known)
                and all(m['previews'][i] is not None and m['previews'][i]==m['previews'][rep] for i in ix)
                and not any(guard(texts[i]) for i in missing)):
                for i in missing:fetch(i)
                labels=[state_label(db,texts[i],certs) for i in viable];ok=all(x==labels[0] for x in labels)
        return rep if ok else None
    while True:
        rep=endpoint(seen,True)
        if rep is not None:break
        chunk=order[len(seen):len(seen)+B];assert chunk
        scores,gpu,wait,pad=forward(chunk)
        tail=0
        if audit_tail:
            partial=dict(seen)
            for pos,(key,value) in enumerate(zip(chunk,scores)):
                partial[key]=value
                if endpoint(partial,False) is not None:
                    tail=len(chunk)-pos-1;break
        blocks.append(dict(tail=tail,inputs=[m['groups'][k][0] for k in chunk],scores=scores,forward_ns=gpu,wait_ns=wait,pad_tokens=pad))
        seen.update(zip(chunk,scores))
    return dict(slot=rep,batches=blocks,sql=[i for i,d in reads if d],exec_ns=exec_ns)
