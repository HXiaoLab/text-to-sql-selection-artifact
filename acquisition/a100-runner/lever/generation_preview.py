"""Original E5 native five-row preview and full typed certificate in one scan."""
from hashlib import sha256
import sqlite3
import struct
import time
from policy import guard, SQLText
T=time.perf_counter_ns

def preview(sql,conn):
    t=T();text=sql;v=guard(text)
    # A confirmed guarded query may be rejected as a certificate and still needs its native preview.
    clk=time.monotonic();conn.set_progress_handler(lambda:time.monotonic()-clk>2,1000)
    execution_start=T()
    try:
        cur=conn.execute(sql)
        if cur.description is None:raise sqlite3.OperationalError('no result')
        columns=[str(c[0]) for c in cur.description];h=sha256(struct.pack('>I',len(columns)))
        n=0;rows=[]
        for row in cur:
            if n>=200000 or time.monotonic()-clk>2:raise TimeoutError
            cells=[]
            for val in row:
                if val is None:k,b=0,b''
                elif type(val) is int:k,b=1,struct.pack('>q',val)
                elif type(val) is float:k,b=2,struct.pack('>d',val)
                elif isinstance(val,SQLText):k,b=3,val
                elif isinstance(val,bytes):k,b=4,val
                else:raise TypeError(type(val))
                h.update(struct.pack('>BI',k,len(b)));h.update(b)
                if n<5:cells.append(val.decode('utf8',errors='replace') if k==3 else str(val) if k==4 else val)
            if n<5: rows.append(cells)
            n+=1
        shape=dict(status='ok',ordered=h.hexdigest(),rows=n,arity=len(columns))
        result=dict(index=list(range(len(rows))),columns=columns,data=rows,index_names=[None],column_names=[None])
    except (sqlite3.Error,TimeoutError,UnicodeError,OverflowError):
        result='ERROR';shape={'status':'error'}
    finally:conn.set_progress_handler(None,0)
    return result,({'status':v} if v else shape),T()-execution_start
