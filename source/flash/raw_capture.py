import argparse
import collections
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

HERE=Path(__file__).resolve().parent
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def lines(path):
    with (gzip.open if path.suffix=='.gz' else open)(path,'rt') as f:
        return [json.loads(s) for s in f]
def packed(x): return json.dumps(x,separators=(',',':'),sort_keys=True)
def connection(path):
    c=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    c.execute('PRAGMA query_only=ON')
    c.execute('PRAGMA trusted_schema=OFF')
    c.text_factory=lambda b:b.decode('utf-8','replace')
    return c
def materialize(c,sql):
    start=time.monotonic()
    c.set_progress_handler(lambda: time.monotonic()-start>30,2000)
    try:
        cursor=c.execute(sql)
        if cursor.description is None: return 'error',None,None
        cols=len(cursor.description)
        rows=[]
        for row in cursor:
            if len(rows)>=200000 or time.monotonic()-start>30: return 'cap',None,None
            rows.append(row)
        return 'ok',cols,rows
    except sqlite3.Error as e:
        return ('wall' if 'interrupt' in str(e) else 'error'),None,None
    finally: c.set_progress_handler(None,0)
