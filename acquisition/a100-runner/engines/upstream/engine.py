"""Engine-native complete-result acquisition for immutable datasets. Hash order and typed values."""
from datetime import date,datetime,time as date_time
from decimal import Decimal
import hashlib,json,math,os,struct,threading,time
from time import perf_counter_ns as now
from pathlib import Path
import duckdb,psycopg,sqlglot
from sqlglot import exp


def translated(sql, engine):
    try:
        statements=sqlglot.parse(sql,read="sqlite")
        if len(statements)!=1 or not isinstance(statements[0],exp.Query):
            return None,"rejected_nonquery"
        ast=statements[0]
        lowered=ast.copy()
        for node in lowered.find_all(exp.Identifier):
            if node.args.get("quoted"):
                node.set("this",node.name.lower())
        return lowered.sql(dialect='postgres' if engine=='pg' else 'duckdb'),"translated"
    except (sqlglot.errors.SqlglotError,ValueError,RecursionError):
        if sql.lstrip().lower().startswith('select ') and ';' not in sql.strip().strip(';'):
            return sql,"native_fallback"
        return None,"untranslated"

def sha(b):return hashlib.sha256(b).hexdigest()

def typed(v):
    if v is None:return 0,b''
    if type(v) is bool:return 7,(b'1' if v else b'0')
    if type(v) is int:
        if -(1<<63)<=v<(1<<63):return 1,struct.pack('>q',v)
        return 8,str(v).encode()
    if type(v) is float:return 2,struct.pack('>d',v)
    if isinstance(v,str):return 3,v.encode('utf-8')
    if isinstance(v,(bytes,bytearray,memoryview)):return 4,bytes(v)
    if isinstance(v,Decimal):
        # Normalise mathematically equal decimals, preserving distinction from INTEGER and REAL.
        return 5,(format(v.normalize(),'f') if v else '0').encode()
    if isinstance(v,(datetime,date,date_time)):return 6,(type(v).__name__+':'+v.isoformat()).encode()
    return 9,(type(v).__name__+':'+str(v)).encode()

def result(rows,n):
    h=hashlib.sha256(struct.pack('>I',n));size=0
    for row in rows:
        buf=bytearray()
        for v in row:
            tag,bs=typed(v);buf.extend(struct.pack('>BI',tag,len(bs)));buf.extend(bs)
        h.update(buf);size+=len(buf)
    return dict(status='ok',arity=n,rows=len(rows),ordered=h.hexdigest()),size

class Watchdog:
    def __init__(self,conn):
        self.conn=conn;self.cv=threading.Condition();self.deadline=None;self.stop=False
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def run(self):
        with self.cv:
            while not self.stop:
                if self.deadline is None:self.cv.wait();continue
                rem=self.deadline-time.monotonic()
                if rem>0:self.cv.wait(rem);continue
                self.deadline=None;self.conn.interrupt()
    def set(self,active):
        with self.cv:
            self.deadline=time.monotonic()+2 if active else None;self.cv.notify()
    def close(self):
        with self.cv:self.stop=True;self.cv.notify()
        self.thread.join()

class Engine:
    def __init__(self,kind,root,db,scale,dsn):
        self.kind=kind;schema=db.lower() if kind=='pg' else 'main'
        if scale>1:schema='rev'+str(scale)+'_'+db.lower()
        if kind=='pg':
            self.c=psycopg.connect(dsn,autocommit=True)
            self.c.execute('set search_path to "'+schema+'"')
            self.c.execute('set default_transaction_read_only=on')
            self.c.execute('set statement_timeout=2000');self.watch=None
        else:
            self.c=duckdb.connect(str(root/(db+'.duckdb')),read_only=True)
            self.c.execute('set threads=1');self.c.execute("set memory_limit='256MB'")
            self.c.execute("set enable_external_access=false");self.c.execute("set schema='"+schema+"'")
            self.watch=Watchdog(self.c)
    def capture(self,sql):
        t=now();m=t;size=0
        if sql is None:return {'status':'untranslated'},0,0,0
        try:
            if self.watch:self.watch.set(True)
            cur=self.c.execute(sql)
            rows=cur.fetchmany(200001);n=len(cur.description);m=now()
            if len(rows)>200000:stat={'status':'cap'}
            else:stat,size=result(rows,n)
        except (psycopg.Error,duckdb.Error,OverflowError,UnicodeError) as e:
            m=now();stat={'status':'timeout' if 'interrupt' in str(e).lower() or 'timeout' in str(e).lower() else 'error','error_type':type(e).__name__}
            if getattr(e,'sqlstate',None):stat['sqlstate']=e.sqlstate
        finally:
            if self.watch:self.watch.set(False)
        return stat,m-t,now()-m,size
    def close(self):
        if self.watch:self.watch.close()
        self.c.close()
