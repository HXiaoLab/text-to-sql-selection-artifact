"""Archived float32 candidate-score replay. First occurrence breaks ties."""
from collections import defaultdict
from math import isfinite
import math
import struct

def f32(x):return struct.unpack('<f',struct.pack('<f',x))[0]
def eligible(upper,observed):
    if not observed:return list(range(len(upper)))
    first=max(observed,key=lambda j:(observed[j],-j))
    return [first]+[j for j,u in enumerate(upper) if j not in observed and (u,-j)>(observed[first],-first)]
def endpoints(upper,scoring,order,classes):
    paid={};stops={}
    for t in range(len(upper)+1):
        plausible=eligible(upper,paid);choose=min(plausible)
        for k,out in classes.items():
            if k not in stops and all(out[s]==out[choose] for s in plausible):stops[k]=[t,choose]
        if len(stops)==len(classes):return stops
        j=order[t];paid[j]=scoring(j)
    raise AssertionError
def oracle(upper,scores,labels,win):
    c=labels[win];rivals=[i for i,co in enumerate(labels) if co!=c]
    if not rivals:return [0,None,[]]
    candidates=[]
    for a,co in enumerate(labels):
        if co!=c:continue
        key=(scores[a],-a)
        if any((scores[j],-j)>key for j in rivals):continue
        paid=[j for j in rivals if (upper[j],-j)>key]
        candidates.append((1+len(paid),a,paid))
    return list(min(candidates))
def record(q):
    slots=q['slots'];texts=[s['sha'] for s in slots]
    priors=[f32(s['prior']) for s in slots]
    score=[f32(g+f32(s['logyes'])) for g,s in zip(priors,slots)]
    assert all(isfinite(v) and v<=u for u,v in zip(priors,score))
    win=max(range(len(score)),key=lambda s:score[s])
    dwin=max(range(len(score)),key=lambda i:slots[i]['logyes']+slots[i]['prior'])
    assert dwin==q['old_single']
    verified=[s['status']=='ok' and not s['volatile'] and not s['unordered_limit'] for s in slots]
    def result(k):return [('answer',s[k]) if yes else ('text',s['sha']) for s,yes in zip(slots,verified)]
    classes={'R':texts,'G':result('ord'),'bag':result('bag')}
    strata='unknown_present' if not all(verified) else ('one' if len(set(classes['G']))==1 else 'multiple')
    decisions={}
    for name,order in [('source',list(range(len(slots)))),('prior',sorted(range(len(slots)),key=lambda i:-priors[i]))]:
        val=endpoints(priors,score.__getitem__,order,classes)
        assert all(classes[k][j]==classes[k][win] for k,(n,j) in val.items())
        assert val['G'][0]<=val['R'][0]
        decisions[name]=val
    minima={k:oracle(priors,score,vals,win) for k,vals in classes.items() if k!='bag'}
    for k,(v,a,paid) in minima.items():
        assert v<=min(z[k][0] for z in decisions.values())
        obs={j:score[j] for j in ([] if a is None else [a,*paid])}
        assert all(classes[k][j]==classes[k][win] for j in eligible(priors,obs))
    return {'id':q['id'],'db':q['db'],'n':len(slots),'winner':win,'winner_sha':texts[win],'old_single':dwin,
        'winner_certified_full':verified[win],'stratum':strata,'distinct_text':len(set(texts)),'known_answer_classes':len(set(classes['G'])),
        'plans':decisions,'minimum':minima}

def ulp32(z):
    a=abs(f32(z))
    bits=struct.unpack('<I',struct.pack('<f',a))[0]
    return struct.unpack('<f',struct.pack('<I',bits+1))[0]-a

def shared(texts,answers,priors,keys,buy,goal,order='prior'):
    bykey=defaultdict(list)
    for i,k in enumerate(keys):bykey[k].append(i)
    observed={};charges=[];klass=answers if goal=='G' else texts
    indices=list(range(len(keys)))
    if order=='prior':indices.sort(key=lambda i:-priors[i])
    while True:
        incumbent=max(observed,key=lambda i:(observed[i],-i)) if observed else None
        floor=(observed[incumbent],-incumbent) if observed else (-math.inf,-len(keys))
        viable=[] if incumbent is None else [incumbent]
        for c,members in bykey.items():
            if members[0] in observed:continue
            prior_top=max(priors[j] for j in members)
            # A later, lower-prior slot cannot beat an earlier >= prior slot with
            # identical log verifier value, even under float32 rounding and first tie.
            earlier=-math.inf
            eps=2*ulp32(max(abs(floor[0]),abs(prior_top))) if observed else math.inf
            for j in members:
                if priors[j]>earlier and prior_top-priors[j]<=eps and (priors[j],-j)>floor:
                    viable.append(j)
                earlier=max(earlier,priors[j])
        assert viable
        output=min(viable)
        if all(klass[j]==klass[output] for j in viable):return output,charges
        j=next(i for i in indices if i not in observed)
        val=buy(j);charges.append(j)
        for m in bykey[keys[j]]:observed[m]=f32(priors[m]+val)
