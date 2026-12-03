"""Same completion and conservative shape rules as the concurrent frozen identity-vote study.
The source version is vendored so this branch runs independently.
"""
import re
import sqlglot
from sqlglot import exp

ORDER = re.compile(r"\border\s+by\b",re.I)
LIMIT = re.compile(r"\blimit\b",re.I)
CLOCK = re.compile(r"""\b(?:random|randomblob|current_date|current_time|current_timestamp|changes|last_insert_rowid|total_changes)\b|['"](?:now|localtime|utc)['"]|\b(?:datetime|date|time|julianday|unixepoch|timediff)\s*\(\s*\)""",re.I)

def static(sql):
    # Direct aggregate projections avoid subquery, correlated or window ambiguity.
    try:
        tree = sqlglot.parse(sql,read="sqlite")
        if len(tree)!=1 or not isinstance(tree[0],exp.Select):
            return (0,False,False)
        q=tree[0]
        pp=[p.this if isinstance(p,exp.Alias) else p for p in q.expressions]
        width=0 if any(p.is_star for p in pp) else len(pp)
        limit=q.args.get("limit")
        one=bool(limit and limit.expression and isinstance(limit.expression,exp.Literal)
                 and not limit.expression.is_string and limit.expression.this in ("0","1"))
        scalar=any(isinstance(p,(exp.Count,exp.Sum,exp.Avg,exp.Min,exp.Max))
                   and not p.expressions for p in pp)
        one=one or (not q.args.get("from_") and not q.args.get("joins")) or (scalar and not q.args.get("group"))
        return (width,one,one or bool(q.args.get("distinct")))
    except (ValueError,RecursionError,sqlglot.errors.SqlglotError):
        return (0,False,False)

def risky_limit(sql):
    if not LIMIT.search(sql):
        return False
    try:
        trees=sqlglot.parse(sql,read="sqlite")
        return any(not isinstance(q.parent,exp.Query) or not q.parent.args.get("order")
                   for root in trees if root for q in root.find_all(exp.Limit))
    except (ValueError,RecursionError,sqlglot.errors.SqlglotError):
        return True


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
            return (distinct and anchor["native_rows"]==anchor["rows"] and
                    (not anchor["ordered"] or anchor["rows"]<=1))
        if all(same(i,k) for i,k in opts):
            return (weak,d,None)
    return (weak,None,None)

