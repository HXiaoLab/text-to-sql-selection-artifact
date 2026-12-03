"""Assemble private prompts from the gold-free candidate projection. No reference inputs."""
import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time

def readlines(path):
    return [json.loads(s) for s in Path(path).read_text().splitlines()]

def lines(path, records):
    with Path(path).open('w') as output:
        for rec in records:
            print(json.dumps(rec, ensure_ascii=False, separators=(',', ':')), file=output)

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def sample_key(q):
    return digest('mv1|' + str(q['qid']))

def connect(path):
    con=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    con.execute('PRAGMA query_only=ON')
    con.execute('PRAGMA trusted_schema=OFF')
    con.text_factory=lambda b:b.decode('utf8','replace')
    return con

def execute(con, sql):
    start=time.monotonic()
    con.set_progress_handler(lambda: time.monotonic()-start>30, 2000)
    rows=[]
    try:
        for row in con.execute(sql):
            if len(rows)>=200000 or time.monotonic()-start>30:
                return None,'cap'
            rows.append(row)
        return rows,'ok'
    except sqlite3.Error as error:
        return None, 'wall' if 'interrupt' in str(error) else 'error'
    finally:
        con.set_progress_handler(None,0)

def schema(con):
    entries=con.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*' ORDER BY name").fetchall()
    blocks=[]
    for name,ddl in entries:
        quoted='"'+name.replace('"','""')+'"'
        rows=con.execute('SELECT * FROM '+quoted+' LIMIT 3').fetchall()
        blocks.append(ddl+'\n/* 3 example rows:\n'+'\n'.join(map(repr,rows))+'\n*/')
    return '\n\n'.join(blocks)

def prompt(ddl, question, sql, rows):
    return f"""Task Overview:
You are a data science expert. Below, you are provided with a database schema, a natural language question, a candidate SQL query and the result of executing it. Your task is to decide whether the candidate SQL query answers the question correctly.

Database Engine:
SQLite

Database Schema:
{ddl}
This schema describes the database's structure, including tables, columns, primary keys, foreign keys, and any relevant relationships or constraints.

Question:
{question}

Candidate SQL:
```sql
{sql}
```

Execution result ({len(rows)} rows, first 5 shown):
{chr(10).join(map(repr, rows[:5]))}

Does the candidate SQL query answer the question correctly, returning exactly the requested information? Answer with one word: Yes or No."""

def source_questions(source, omni=None):
    questions=readlines(source/'policy.jsonl')
    if omni:
        slots={q['id']:q for q in readlines(omni)}
        for q in questions:
            o=slots[q['qid']]
            assert (o['q'],o['db'])==(q['question'],q['db_id'])
            q['candidates']=o['samples']
    return questions

def prepare(source, out, omni=None):
    out.mkdir(parents=True,exist_ok=True)
    questions=source_questions(source,omni)
    width,primary,extra_cap=(8,2,0) if omni else (5,12,4)
    assert len(questions)==2147 and all(set(q)=={'qid','db_id','question','candidates'} and len(q['candidates'])==width for q in questions)
    by_db=defaultdict(list)
    for q in questions: by_db[q['db_id']].append(q)
    assert len(by_db)==40
    panel=[]; costs=[]
    for db, qs in sorted(by_db.items()):
        dbpath=source/'original'/db/(db+'.sqlite')
        with closing(connect(dbpath)) as con:
            start=time.perf_counter()
            ddl=schema(con)
            schema_ms=1000*(time.perf_counter()-start)
            cache={}; extra=0; visited=0
            for pos,q in enumerate(sorted(qs,key=sample_key)):
                if pos>=primary and extra>=extra_cap: break
                visited+=1
                groups=[]; keys=[]; status=[]
                for i,s in enumerate(q['candidates']):
                    if s not in cache:
                        start=time.perf_counter(); rows,state=execute(con,s)
                        cache[s]=(rows,state)
                        costs.append(dict(db_id=db,sql_sha=digest(s),status=state,ms=1000*(time.perf_counter()-start)))
                    rows,state=cache[s]; status.append(state)
                    if rows is None: continue
                    key=frozenset(rows)
                    if key in keys:
                        groups[keys.index(key)]['slots'].append(i)
                    else:
                        keys.append(key)
                        groups.append(dict(slot=i,slots=[i],nrows=len(rows),prompt=prompt(ddl,q['question'],s,rows)))
                contested=len(groups)>1
                if pos>=primary and not contested: continue
                if pos>=primary: extra+=1
                for g in groups:
                    g['votes']=len(g['slots'])
                panel.append(dict(qid=q['qid'],db_id=db,panel='primary' if pos<primary else 'contested',groups=groups,status=status))
            costs.append(dict(db_id=db,schema_ms=schema_ms,visited=visited))
    lines(out/'prompts.jsonl',sorted(panel,key=lambda q:(q['panel']!='primary',q['qid'])))
    lines(out/'cache-cost.jsonl',costs)
    print(len(panel),sum(len(r['groups']) for r in panel if len(r['groups'])>1),len(costs),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path);parser.add_argument('out',type=Path)
    parser.add_argument('--omni',type=Path)
    args=parser.parse_args();prepare(args.source,args.out,args.omni)
