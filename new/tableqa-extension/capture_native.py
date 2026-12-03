"""Frozen original SQLite and structural observations."""
from collections import Counter
import re,sqlite3
from time import monotonic
import sqlglot
from sqlglot import exp

ORDER = re.compile(r"\border\s+by\b",re.I)

CLOCK = re.compile(r"""\b(?:random|randomblob|current_date|current_time|current_timestamp|changes|last_insert_rowid|total_changes)\b|['"](?:now|localtime|utc)['"]|\b(?:datetime|date|time|julianday|unixepoch|timediff)\s*\(\s*\)""",re.I)

LIMIT = re.compile(r"\blimit\b",re.I)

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

def live_read(db,sql):
    deadline=monotonic()+10
    db.set_progress_handler(lambda:monotonic()>deadline,1000)
    try:
        c=db.execute(sql);rows=tuple(c.fetchall())
        return ('ok',len(c.description or ()),rows)
    except (ValueError,sqlite3.Error) as exc:
        message=str(exc)
        return ('timeout' if 'interrupt' in message else 'error',0,())
    finally:db.set_progress_handler(None,0)

def connect(path):
    con=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True,cached_statements=0)
    con.execute('PRAGMA query_only=ON');con.execute('PRAGMA trusted_schema=OFF')
    allow={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE}
    def authorize(action,a,b,db,src):
        if action not in allow or action==sqlite3.SQLITE_FUNCTION and b in ('load_extension','writefile','readfile'):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    con.set_authorizer(authorize);return con

def plan(sqls,panel):
    uniq=list(dict.fromkeys(sqls)); index={s:i for i,s in enumerate(uniq)}
    slots=[index[s] for s in sqls];w=[slots.count(i) for i in range(len(uniq))]
    # The TableQA publisher's grammar has no LIMIT, ORDER BY or clock functions.
    # A two-slot panel always follows its first slot. Neither stronger bounds nor
    # cross-text equivalence can improve its common earliest guaranteed stop.
    if panel=='TableQA':
        shapes=[(0,False,False)]*len(uniq);dynamic=False;ordered=False
    else:
        shapes=list(map(static,uniq));ordered=any(ORDER.search(s) for s in uniq)
        dynamic=any(CLOCK.search(s) or risky_limit(s) for s in uniq)
    u=[dict(form=i,lexical=i,shape=sh,safe=True,ordered=ordered) for i,sh in enumerate(shapes)]
    return uniq,w,slots,u,dynamic,ordered

def acquire(u,ix,obs,groups):
    st,width,rows=obs
    if st=='ok':
        weak=frozenset(rows);assert not u[ix]['shape'][0] or u[ix]['shape'][0]==width
        assert not u[ix]['shape'][1] or len(rows)<=1
        assert not u[ix]['shape'][2] or len(rows)==len(weak)
        native=groups.setdefault(weak,len(groups))
        full=(width,rows if u[ix]['ordered'] else frozenset(Counter(rows).items()))
    else:
        native=-1;full=None;weak=()
    u[ix].update(native=native,native_rows=len(weak),width=width,rows=len(rows),full=full)
