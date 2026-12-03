"""Frozen finite-completion certificate policy for cold execution voting."""
FAIL=-1
NEW=-2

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
                return width>0 and width==anchor["width"]
            return (not anchor["numeric"] and distinct and anchor["native_rows"]==anchor["rows"] and
                    (not anchor["ordered"] or anchor["rows"]<=1))
        if all(same(i,k) for i,k in opts):
            return (weak,d,None)
    return (weak,None,None)
