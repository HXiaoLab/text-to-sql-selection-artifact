"""Materialize raw votes and independently execute the author's formatted delivery interface."""
import argparse
from collections import Counter
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

DATA = HERE = Path.cwd()

# Keep every token boundary, including the presence of any separating trivia.
# Ignore only SQLite whitespace/comments outside quoted literals and identifiers.
LEX = re.compile(r"""(?:[ \t\r\n\f]+|--[^\n]*|/\*[\s\S]*?\*/|'(?:[^']|'')*'|"(?:""|[^"])*"|`(?:``|[^`])*`|\[[^\]]*\]|[^\s/'"`[\-]+|/|-)""")
LIMIT = re.compile(r"\blimit\b",re.I)
CLOCK = re.compile(r"""\b(?:random|randomblob|current_date|current_time|current_timestamp|changes|last_insert_rowid|total_changes)\b|['"](?:now|localtime|utc)['"]|\b(?:datetime|date|time|julianday|unixepoch|timediff)\s*\(\s*\)""",re.I)

def spaced(sql):
    parts = []
    end = 0
    for match in LEX.finditer(sql):
        if match.start() != end:
            return None
        end = match.end()
        token = match.group()
        if token.startswith(("--","/*")) or token[0] in " \t\r\n\f":
            if parts and parts[-1] != " ":
                parts.append(" ")
        else:
            parts.append(token)
    if end != len(sql):
        return None
    return "".join(parts).strip(" ")

# Whitelist SQLite's ordinary ASCII lexical forms. Decline named parameters,
# exotic identifiers, numeric separators, and ambiguous malformed input.
TOKEN=re.compile(r"""(?P<space>[ \t\r\n\f]+|--[^\n]*|/\*[\s\S]*?\*/)|(?P<blob>[xX]'[0-9a-fA-F]*')|(?P<quoted>'(?:[^']|'')*'|"(?:""|[^"])*"|`(?:``|[^`])*`|\[[^\]]*\])|(?P<num>0[xX][0-9a-fA-F]+|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)|(?P<word>[A-Za-z_][A-Za-z0-9_$]*)|(?P<op>->>|->|!=|==|<>|<=|>=|<<|>>|\|\||[-+*/%.,;()=<>~&|])""")
def lex(sql):
    seq=[]
    i=0
    while i<len(sql):
        match=TOKEN.match(sql,i)
        if match is None or (sql.startswith("/*",i) and match.lastgroup!="space"):
            return None
        i=match.end()
        if match.lastgroup=="num" and i<len(sql) and (sql[i].isalnum() or sql[i] in "_$"):
            return None
        if match.lastgroup!="space":
            seq.append((match.lastgroup,match.group()))
    return tuple(seq)

def fmt(sql):
    sql = re.sub(r"/\*.*?\*/","",sql.strip(),flags=re.S)
    sql = re.sub(r"--.*$","",sql,flags=re.M)
    return sql.replace("\n"," ").replace("\t"," ").strip() or "Error SQL"

def order_sensitive(sql):
    """Look for adjacent unquoted ORDER and BY tokens, including nested queries."""
    tokens = lex(sql)
    if tokens is None:
        # The restricted lexer can reject an entire candidate. Rule out order
        # only if even a possible keyword prefix is absent. After ORDER and
        # ASCII whitespace, allow BY, either comment opener or non-ASCII
        # trivia. Ignore word boundaries and quoting here to err on the
        # side of requiring a sequence.
        return bool(re.search(r"order[ \t\r\n\f]*(?:by|--|/\*|[^\x00-\x7f])", sql, re.I | re.ASCII))
    previous_order = False
    for kind, value in tokens:
        if previous_order and kind == "word" and value.lower() == "by":
            return True
        previous_order = kind == "word" and value.lower() == "order"
    return False


def requires_order(texts):
    """The entire list uses sequence equality if a raw or delivered query may sort."""
    for sql in texts:
        if order_sensitive(sql):
            return True
        rendered = fmt(sql)
        if rendered != sql and order_sensitive(rendered):
            return True
    return False


def static(sql):
    import sqlglot
    from sqlglot import exp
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
    import sqlglot
    try:
        trees=sqlglot.parse(sql,read="sqlite")
        return any(not isinstance(q.parent,exp.Query) or not q.parent.args.get("order")
                   for root in trees if root for q in root.find_all(exp.Limit))
    except (ValueError,RecursionError,sqlglot.errors.SqlglotError):
        return True

def run(path,sql):
    with closing(sqlite3.connect(f"file:{path}?mode=ro&immutable=1",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        start=time.monotonic()
        steps=0
        def progress():
            nonlocal steps
            steps+=1000
            return steps>=20_000_000 or time.monotonic()-start>10
        db.set_progress_handler(progress,1000)
        try:
            cur=db.execute(sql)
            rows=cur.fetchmany(100001)
            if len(rows)>100000:
                return "cap",0,()
            return "ok",len(cur.description or ()),tuple(rows)
        except (sqlite3.Error,ValueError) as e:
            return ("limit" if "interrupt" in str(e) else "error"),0,()

def typed(rows):
    return tuple(tuple((type(x).__name__,x) for x in r) for r in rows)

def group(mapping,key):
    return mapping.setdefault(key,len(mapping))

def sh(s):
    return hashlib.sha256(s.encode()).hexdigest()

def observe(size,row,author):
    q=row["samples"]
    texts=list(dict.fromkeys(q))
    ix={s:i for i,s in enumerate(texts)}
    path=DATA/"db"/(row["db"]+".sqlite")
    forms=[fmt(s) for s in texts]
    ordered=requires_order(texts)
    unstable=bool(any(CLOCK.search(s) for s in texts))
    ndlimit=any(risky_limit(s) for s in texts)
    cache={}
    def value(s):
        if s not in cache:
            cache[s]=run(path,s)
        return cache[s]
    native,bag,seq,storage,forms_seen,lex_seen,space_seen={},{},{},{},{},{},{}
    obs=[]
    for s,f in zip(texts,forms):
        st,width,raw=value(s)
        fs,fw,rows=value(f)
        tokens=lex(s)
        space=spaced(s)
        safe=(s==f or (tokens is not None and tokens==lex(f)) or (space is not None and space==spaced(f)))
        shape=static(s)
        if st=="ok":
            assert not shape[0] or shape[0]==width,(size,row["id"],shape,width)
            assert not shape[1] or len(raw)<=1
            assert not shape[2] or len(raw)==len(set(raw)),(size,row["id"])
        if safe:
            assert (st,width,raw)==(fs,fw,rows) or unstable,(size,row["id"])
        def code(d,key):
            return group(d,key) if fs=="ok" else -1
        b=code(bag,(fw,frozenset(Counter(rows).items())))
        e=code(seq,(fw,rows))
        trows=typed(rows)
        t=code(storage,(fw,trows if ordered else frozenset(Counter(trows).items())))
        obs.append(dict(native=group(native,frozenset(raw)) if st=="ok" else -1,
                        full=e if ordered else b,bag=b,seq=e,typed=t,form=group(forms_seen,f),
                        lexical=group(lex_seen,("lex",tokens) if tokens is not None and safe and not unstable and not ndlimit else ("raw",s)),
                        spaced=group(space_seen,("space",space) if space is not None and safe and not unstable and not ndlimit else ("raw",s)),
                        safe=safe,shape=shape,status=st,fstatus=fs,
                        rows=len(raw),native_rows=len(set(raw)),width=width,
                        rawhash=sh(s),formhash=sh(f)))
    counts=Counter()
    for s in q:
        g=obs[ix[s]]["native"]
        if g>=0:counts[g]+=1
    leader=max(counts,key=counts.get) if counts else -1
    win=next((i for i,v in enumerate(obs) if v["native"]==leader),-1) if leader>=0 else -1
    returned=forms[win] if win>=0 else "Error SQL"
    return dict(size=size,id=row["id"],db=row["db"],slots=[ix[s] for s in q],u=obs,
                ordered=ordered,clock=unstable,unordered_limit=ndlimit,
                all_buys=len(texts),evaluator_extra=len(cache)-len(texts),
                native_rep=win,author_match=returned==author,
                author_hash=sh(author),delivery_hash=sh(returned))

def writegz(path,rows):
    with path.open("wb") as out,gzip.GzipFile(filename="",mode="wb",fileobj=out,mtime=0) as f:
        for r in rows:
            f.write((json.dumps(r,sort_keys=True,separators=(",",":"))+"\n").encode())

def readgz(path):
    with gzip.open(path,"rt") as f:
        for l in f:
            yield json.loads(l)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("size",type=int)
    size=parser.parse_args().size
    author=json.loads((DATA/f"author{size}.json").read_text())["vote"]
    rows=(json.loads(l) for l in (DATA/f"omni{size}.jsonl").open())
    writegz(HERE/f"observed{size}.jsonl.gz",(observe(size,r,author[r["id"]]) for r in rows))
