"""Small, atomic, auditable records. No prompt contents in receipts."""
from pathlib import Path
import csv,hashlib,json,os,time,uuid
from server import outfile,sha_file

HOME=Path(__file__).resolve().parent
def read(p):
    return json.loads(p.read_bytes())

def stamp(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def check(b,msg):
    if not b: raise ValueError(msg)

def bind(p,x):
    if p.exists():
        check(read(p)==x,'配置不匹配，禁止混用结果目录 '+str(p))
    else: outfile(p,x)

def put(p,record):
    outfile(p,{'data':record,'sha256':stamp(record)})

def get(p):
    a=read(p)
    check(a['sha256']==stamp(a['data']),f'校验失败 {p}')
    return a['data']

def writecsv(p,rows):
    if not rows: raise ValueError('empty report '+str(p))
    tmp=p.with_suffix('.tmp')
    with tmp.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows(rows)
    tmp.replace(p)

def manifest():
    p=HOME/'SHA256SUMS.json'
    for name,h in read(p).items():
        src=(HOME/name).resolve()
        check(src.is_relative_to(HOME) and sha_file(src)==h,'输入文件改变 '+name)
    return sha_file(p)

def progress(name,count,total,start,base=0):
    elapsed=time.monotonic()-start
    minutes=elapsed*(total-count)/max(1,count-base)/60
    frac=count*20//total
    print(f'{name} [{"█"*frac}{"·"*(20-frac)}] {count}/{total} · 本阶段预计剩余 {minutes:.1f} 分钟',flush=True)

def job_id():
    return uuid.uuid4().hex
