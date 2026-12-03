"""Project frozen original SQL-only inputs without loading comparison results."""
import collections
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import urllib.request

from zip_source import archive

HERE = Path(__file__).resolve().parent
SOURCE = HERE
HERE = RT = Path.cwd()
MODEL = 'OmniSQL_eval_results/OmniSQL-7B_test_spider2_sqlite/'
URLS = {
    'qa': 'ZhuiyiTechnology/TableQA/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c/test/test.json',
    'db': 'ZhuiyiTechnology/TableQA/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c/test/test.db',
    'tables': 'ZhuiyiTechnology/TableQA/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c/test/test.tables.json',
    'ted': 'Ted469/Games_NL2SQL/5c5c26af995f1f09aa00bd8d339eb4031b91a0ea/baseline/pred.json',
    'yang': 'yangj96/nl2sql/2cb0a38f56bee44d207072136a9f1c31419ece83/submission.json',
}
def sha(x):
    return hashlib.sha256(x.encode() if isinstance(x,str) else x).hexdigest()

def lines(path):
    return list(map(json.loads,path.read_bytes().splitlines()))

def dumps(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'))

def save(path,data):
    path.write_text(dumps(data)+'\n')

def translate(db,s):
    # Publisher DBEngine's SQL assembler; original predicted structure is also hashed.
    ag=['','AVG','MAX','MIN','COUNT','SUM'];op=['>','<','==','!=']
    conn=['',' AND ',' OR '][s['cond_conn_op']]
    if len(s['conds'])>1 and not conn or not s['conds'] or not s['sel'] or not s['agg']:
        # The publisher rejects these input structures before SQLite. Submit a
        # distinct guaranteed-invalid SQL spelling for this secondary interface.
        return 'TABLEQA_INVALID '+dumps(s)
    sel=','.join(f'{ag[a]}(col_{i+1})' for i,a in zip(s['sel'],s['agg']))
    w=conn.join(f'col_{i+1} {op[o]} "{v}"' for i,o,v in s['conds'])
    return f'SELECT {sel} FROM Table_{db} WHERE {w}'

def materialize():
    RT.mkdir(exist_ok=True); sources={}
    for name,url in URLS.items():
        path=RT/name
        if not path.exists():path.write_bytes(urllib.request.urlopen('https://raw.githubusercontent.com/'+url).read())
        sources[name]=sha(path.read_bytes())
    qa=lines(RT/'qa');teds=lines(RT/'ted');yangs=lines(RT/'yang')
    tables={r['id']:r for r in lines(RT/'tables')}
    import collections
    content=collections.defaultdict(list)
    for db,t in tables.items():content[sha(dumps([t['header'],t['types'],t['rows']]))].append(db)
    save(HERE/'clusters.json',{db:min(members) for members in content.values() for db in members})
    rows=[]
    for j,(q,t,y) in enumerate(zip(qa,teds,yangs,strict=True)):
        db=q['table_id']
        hs=[sha(dumps(v)) for v in (t,y)]
        rows.append(dict(panel='TableQA',db=db,family=db,id=str(j),sql=[translate(db,v) for v in [t,y]],
                         image='db',qsha=sha(q['question']),structure=hs))
    # Use original archive members without substitution; prediction sampling is answer-blind.
    with archive('data',RT) as z:
        qb=z.read('data/spider2_sqlite/test.json')
        qs=json.loads(qb)
        prior=json.loads((SOURCE/'spider2-prior.json').read_text())
        ids={q['db_id'] for q in qs if not prior[q['instance_id']]}
        for db in sorted(ids):
            dest=RT/(db+'.sqlite')
            if not dest.exists():dest.write_bytes(z.read(f'data/spider2_sqlite/databases/{db}/{db}.sqlite'))
            sources[db]=sha(dest.read_bytes())
        sources['omni-questions']=sha(qb)
    with archive('pred',RT) as z:
        b=z.read(MODEL+'sampling_.json');sources['omni-candidates']=sha(b)
        ps=json.loads(b)
    for q,p in zip(qs,ps,strict=True):
        uid=q['instance_id'];db=q['db_id']
        if prior[uid]:continue
        assert len(p['pred_sqls'])==8 and q['question'] in p['input_seq']
        rows.append(dict(panel='Spider2',db=db,family='sakila' if db.lower() in ['pagila','sqlite-sakila'] else db,
                         id=uid,sql=p['pred_sqls'],image=db+'.sqlite',qsha=sha(q['question'])))
    by=collections.defaultdict(list)
    for r in rows:by[r['panel'],r['db']].append(r)
    sel=[]; index=[]
    for key,arr in sorted(by.items()):
        for r in arr:r['key']=sha('identity-cost-v1|'+r['db']+'|'+r['id'])
        for r in sorted(arr,key=lambda x:x['key'])[:12]:
            hs=[sha(v) for v in r['sql']]
            freq=collections.Counter(hs)
            stratum='single' if len(freq)==1 else 'top-first' if freq[hs[0]]==max(freq.values()) else 'top-later'
            sel.append(r);index.append({k:r[k] for k in ['panel','db','family','id','qsha','key']}|dict(slots=hs,stratum=stratum,structure=r.get('structure')))
    def write_lines(path,rows):
        path.write_text(''.join(dumps(r)+'\n' for r in rows))
    write_lines(RT/'requests.jsonl',sel)
    import gzip
    with (HERE/'panel.jsonl.gz').open('wb') as f, gzip.GzipFile(filename='',mode='wb',fileobj=f,mtime=0) as z:
        for r in index:z.write((dumps(r)+'\n').encode())
    sources['tableqa_tables']=len(tables)
    sources['tableqa_tasks']=len(qa)
    sources['eligible_before_cap']={k:sum(len(a) for (p,_),a in by.items() if p==k) for k in ['TableQA','Spider2']}
    sources['tableqa_dbs_with_requests']=sum(1 for k in by if k[0]=='TableQA')
    sources['after_cap']=dict(collections.Counter(r['panel'] for r in index))
    sources['intake']={p:dict(collections.Counter(r['stratum'] for r in index if r['panel']==p)) for p in ['TableQA','Spider2']}
    sources['manifest_sha']=sha((HERE/'panel.jsonl.gz').read_bytes())
    save(HERE/'sources.json',sources)
    if sources != json.loads((SOURCE/'expected-source-hashes.json').read_text()):
        raise ValueError('Source bytes or pool selection differ from the pinned intake')
    print(sources,flush=True)

if __name__=='__main__':materialize()
