"""SQLite projection and Flash prompt format used by the capture."""
import sqlite3
import time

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
