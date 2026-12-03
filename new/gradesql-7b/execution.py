"""Unchanged shared routines from contract-secondver/verify_worker.py for standalone review."""
from hashlib import sha256
import json
import sqlite3
import time


def typed(v):
    if v is None: return ['n']
    if isinstance(v,bytes): return ['b',v.hex()]
    if isinstance(v,str): return ['s',v]
    if isinstance(v,int): return ['i',v]
    if isinstance(v,float): return ['f',v.hex()]
    raise TypeError(type(v).__name__)


def execute(conn,text,path):
    t=time.monotonic();limit=t+30;conn.set_progress_handler(lambda:int(time.monotonic()>limit),1000)
    try:
        if not text: raise ValueError('empty extraction')
        c=conn.execute(text)
        if c.description is None: raise ValueError('no result')
        h=sha256();n=0
        with path.open('wb') as f:
            def save(value):
                b=(json.dumps(value,ensure_ascii=True,separators=(',',':'))+'\n').encode();h.update(b);f.write(b)
            save(len(c.description))
            for row in c:
                if time.monotonic()>limit: raise TimeoutError()
                save([typed(v) for v in row]);n+=1
        return (2 if n else 1,h.hexdigest(),n),time.monotonic()-t
    except (sqlite3.Error,TimeoutError,ValueError):
        return (0,None,0),time.monotonic()-t
    finally: conn.set_progress_handler(None,0)
