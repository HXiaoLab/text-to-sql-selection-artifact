"""Finite completion certificates. No mask reads an unpaid native or full outcome."""
import argparse
from collections import Counter
from functools import lru_cache
import itertools

FAIL=-1
NEW=-2

def prepare(row, interface):
    obs=row["u"]
    mapping={}
    reps=[]
    translated=[]
    for i,item in enumerate(obs):
        key=i if interface=="raw" else item["spaced" if interface=="space" else "lexical"]
        if key not in mapping:
            mapping[key]=len(reps)
            reps.append(i)
        rep=reps[mapping[key]]
        assert obs[rep]["native"]==item["native"] and obs[rep]["full"]==item["full"]
        translated.append(mapping[key])
    slots=[translated[i] for i in row["slots"]]
    return [obs[i] for i in reps], [slots.count(i) for i in range(len(reps))], reps

def completion_winners(u,weights,seen):
    """Exact feasible (representative, native group) in a width/cap black-box relaxation.
    Unknowns can fail. To make j the rep of a group, put every admissible
    unobserved member after j in that group. Earlier unobserved members fail.
    These choices jointly maximize its score and minimize every rival score.
    """
    unseen=[i for i in range(len(u)) if i not in seen]
    known={}
    for i in sorted(seen):
        k=u[i]["native"]
        if k>=0:
            known.setdefault(k,[]).append(i)
    opts=set()
    if not known:
        opts.add((FAIL,FAIL))
    fixed={k:sum(weights[i] for i in ids) for k,ids in known.items()}
    # An empty native row set accommodates queries of different projection widths.
    # A fresh nonempty singleton accommodates unknown/star projections or one width.
    classes=[(k, u[ids[0]]["native_rows"], u[ids[0]]["width"]) for k,ids in known.items()]
    if not any(n==0 for _,n,_ in classes):
        classes.append((NEW,0,0))
    widths={u[i]["shape"][0] for i in unseen} or {0}
    classes.extend((NEW,1,width) for width in widths)
    for k,nrows,width in classes:
        def admits(i):
            w,one,_=u[i]["shape"]
            return (not nrows or not w or w==width) and (not one or nrows<=1)
        available=[i for i in unseen if admits(i)]
        fixedfirst=known[k][0] if k in known else len(u)
        contender=max(((v,-known[g][0]) for g,v in fixed.items() if g!=k),default=(0,-len(u)))
        remaining=sum(weights[i] for i in available if i>fixedfirst)
        if fixedfirst<len(u) and (fixed[k]+remaining,-fixedfirst)>=contender:
            opts.add((fixedfirst,k))
        for i in reversed(available):
            if i>fixedfirst:
                continue
            remaining+=weights[i]
            if (fixed.get(k,0)+remaining,-i)>=contender:
                opts.add((i,k))
    return opts

def certificates(u,weights,mask,dynamic):
    seen={i for i in range(len(u)) if mask & (1<<i)}
    opts=completion_winners(u,weights,seen)
    assert opts
    if opts=={(FAIL,FAIL)}:
        return (FAIL,FAIL,FAIL)
    if (FAIL,FAIL) in opts:
        return (None,None,None)
    reps=sorted({i for i,k in opts})
    r=reps[0] if len({u[i]["form"] for i in reps})==1 else None
    groups={k for i,k in opts}
    weak=None
    if len(groups)==1 and NEW not in groups:
        group=next(iter(groups))
        weak=next(i for i in sorted(seen) if u[i]["native"]==group)
    if r is not None or dynamic:
        return (weak,r,r)
    if len({u[i]["lexical"] for i in reps})==1:
        return (weak,reps[0],None)
    # Deliver a paid concrete SQL. Unknowns can all fail, ruling out an unpaid
    # arbitrary answer. A universal same-text or same-token output was handled above.
    for d in sorted(seen):
        anchor=u[d]
        if anchor["native"]<0 or not anchor["safe"]:
            continue
        def same(i,k):
            v=u[i]
            if v["form"]==anchor["form"] or v["lexical"]==anchor["lexical"]:
                return True
            if not v["safe"]:
                return False
            if i in seen:
                return v["full"]==anchor["full"]
            if k!=anchor["native"]:
                return False
            width,one,distinct=v["shape"]
            if not anchor["native_rows"]:
                return width > 0 and width == anchor["width"]
            return (distinct and anchor["native_rows"]==anchor["rows"] and
                    (not anchor["ordered"] or anchor["rows"]<=1))
        if all(same(i,k) for i,k in opts):
            return (weak,d,None)
    return (weak,None,None)

def compute(row,interface):
    u,w,reps=prepare(row,interface)
    for v in u: v["ordered"]=row["ordered"]
    n=len(u)
    allmask=(1<<n)-1
    dynamic=row["clock"] or row["unordered_limit"]
    cert=lru_cache(None)(lambda mask:certificates(u,w,mask,dynamic))
    orders={"first":list(range(n)),"freq":sorted(range(n),key=lambda i:(-w[i],i))}
    orders["interleave"]=orders["freq"]
    orders["full"]=orders["first"]
    winner=row["native_rep"]
    target=row["u"][winner] if winner>=0 else None
    def check(i):
        if i==FAIL:
            assert target is None
            return [1]*7
        v=u[i]
        assert target
        return [int(reps[i]==winner),int(v["form"]==target["form"]),int(v["native"]==target["native"]),
                int(v["full"]==target["full"] and v["fstatus"]=="ok"),int(v["seq"]==target["seq"] and v["fstatus"]=="ok"),
                int(v["typed"]==target["typed"] and v["fstatus"]=="ok"),int(v["rawhash"]==target["rawhash"])]
    # Raw, delivered format, native and dense outcomes retain separate checks.
    result={}
    for cname,initial in (("cold",0),("first",1),("hot",allmask)):
        plans={}
        minima=[n]*3
        for mask in range(1<<n):
            if mask&initial!=initial:continue
            cost=(mask^initial).bit_count()
            for j,pick in enumerate(cert(mask)):
                if pick is not None:minima[j]=min(minima[j],cost)
        for name,order in orders.items():
            mask=initial
            trace=[]
            stops={}
            while True:
                weak,g,r=cert(mask)
                for tag,pick in (("w",weak),("g",g),("r",r)):
                    if tag in stops or pick is None or (name=="full" and mask!=allmask):
                        continue
                    count=0 if pick<0 else len({u[i]["form"] for i in range(pick) if not(mask&(1<<i)) and u[i]["form"]!=u[pick]["form"]})
                    stops[tag]=[len(trace),reps[pick] if pick>=0 else -1,count,check(pick)]
                if "r" in stops:
                    assert "g" in stops
                    break
                rank=orders["first"] if name=="interleave" and weak is not None else order
                j=next(i for i in rank if not mask&(1<<i))
                trace.append(reps[j]);mask|=1<<j
            assert stops["r"][3][1]
            assert stops["g"][3][1] or (stops["g"][3][3] and not dynamic)
            plans[name]=dict(trace=trace,stops=stops)
        result[cname]={"build":initial.bit_count(),"min":minima,"plans":plans}
    return result

