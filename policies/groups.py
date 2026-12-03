"""Online service with only paid execute/score callbacks and preloaded complete results."""
from collections import Counter
from functools import lru_cache

def firsts(texts):
    slots={}
    for i,s in enumerate(texts):slots.setdefault(s,i)
    count=Counter(texts)
    return {i:count[s] for s,i in slots.items()}

def entries(seen,weights):
    groups={}
    for slot,(identity,answer) in seen.items():
        if identity is None:continue
        n,first=groups.get(identity,(0,slot))
        groups[identity]=(n+weights[slot],min(first,slot))
    return groups

def bounds(groups,remain,paid):
    if not remain and len(groups)<2:return next((rep for n,rep in groups.values()),0)
    m=sum(remain.values())
    first=min(remain,default=float('inf'))
    for ident,(n,rep) in groups.items():
        if first<rep:continue
        low=(n*paid.get(rep,0),n,-rep)
        if m and low<=(m,m,-first):continue
        for other,(k,r) in groups.items():
            if other==ident:continue
            # Paid representatives are stable; other representatives may change.
            top=((k+m)*paid.get(r,1),k+m,-min(first,r))
            if low<=top:break
        else:return rep
    return None

@lru_cache(maxsize=None)
def leaves(unknown,ngroups):
    if unknown==0:return 1
    if unknown>8:return 601
    return min(601,(ngroups+1)*leaves(unknown-1,ngroups)+leaves(unknown-1,ngroups+1))

def feasible(groups,paid):
    if not groups:return [0]
    if len(groups)==1:return [groups[0][1]]
    low=[(n*paid.get(r,0),n,-r) for n,r in groups]
    return [r for j,(n,r) in enumerate(groups)
            if all(i==j or (n*paid.get(r,1),n,-r)>v for i,v in enumerate(low))]

def exact(weights,seen,remain,paid,goal):
    groups=entries(seen,weights)
    if len(weights)>8 or leaves(len(remain),len(groups))>600:return None,False
    admissible=set(weights)
    tail=list(remain.items())
    def walk(gs,j):
        if not admissible:return
        if j==len(tail):
            for win in feasible(gs,paid):
                # Nonidentical, unopened texts can differ on multiplicity/arity even within
                # a native set. A different failed text is not the native fallback marker.
                choices={win}
                if goal=='G' and win in seen and seen[win][0] is not None:
                    choices.update(s for s,(k,v) in seen.items() if k is not None and v==seen[win][1])
                admissible.intersection_update(choices)
            return
        s,w=tail[j]
        walk(gs,j+1) # failed SQL
        for i,(n,r) in enumerate(gs):
            if not admissible:return
            new=gs.copy();new[i]=(n+w,min(r,s));walk(new,j+1)
        if admissible:walk(gs+[(w,s)],j+1)
    walk(list(groups.values()),0)
    return min(admissible,default=None),True

def stop(weights,seen,remain,paid,goal):
    if len(weights)==1:return 0,True
    win=bounds(entries(seen,weights),remain,paid)
    if win is not None:return win,True
    return exact(weights,seen,remain,paid,goal)

def safe_purchase(groups,remaining,paid):
    if len(groups)<2:return None
    first=min(remaining);m=sum(remaining.values())
    order=sorted(((-n,r) for n,r in groups.values() if r<first and r not in paid))
    if not order:return None
    neg,rep=order[0];n=-neg
    if not any(r!=rep and (r not in paid or paid[r]>0) for k,r in groups.values()):return None
    cap=(n,n,-rep)
    if cap<=(m,m,-first):return None
    for k,r in groups.values():
        if r!=rep and cap<=((k+m)*paid.get(r,1),k+m,-min(first,r)):return None
    return rep

def serve(texts,mode,goal,order,prepaid,execute,score,annotate=False):
    weights=firsts(texts);seen=dict(prepaid);paid={};trace=[];firstlock={};skipped=set()
    remain={s:w for s,w in weights.items() if s not in seen}
    while True:
        groups=entries(seen,weights)
        decisions={}
        for target in ('G','R') if annotate else (goal,):
            r,solved=stop(weights,seen,remain,paid,target)
            decisions[target]=r
            if not solved:skipped.add(len(trace))
            if r is not None and target not in firstlock:
                firstlock[target]=[len(trace),r,sum(s<r for s in remain)]
        win=decisions[goal]
        if len(weights)==1:return 0,trace,firstlock,len(skipped)
        if mode=='native':
            if not remain and (len(groups)<=1 or len(paid)==len(groups)):
                assert win is not None
                return win,trace,firstlock,len(skipped)
        elif win is not None and (mode=='classic' or not remain):
            return win,trace,firstlock,len(skipped)
        rep=None
        if not remain:
            pending=[(n,r) for n,r in groups.values() if r not in paid]
            rep=min(r for _,r in pending) if mode=='native' else min(pending,key=lambda x:(-x[0],x[1]))[1]
        elif mode=='classic':rep=safe_purchase(groups,remain,paid)
        if rep is not None:
            assert rep in seen and rep<min(remain,default=float('inf'))
            paid[rep]=score(rep)
            trace.append(['v',rep])
        else:
            slot=min(remain) if order=='source' else min(remain,key=lambda s:(-remain[s],s))
            seen[slot]=execute(slot)
            del remain[slot]
            trace.append(['x',slot])
