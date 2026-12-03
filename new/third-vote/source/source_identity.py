"""Remote, source-only fingerprints. Never opens candidate outputs or any SQL reference."""
from collections import Counter,defaultdict
from decimal import Decimal,InvalidOperation
from hashlib import sha256
import json,unicodedata,zipfile,re
from pathlib import Path
from urllib.request import urlopen


def norm(v):
 return ' '.join(unicodedata.normalize('NFKC',str(v)).casefold().split())
def h(v):return sha256(json.dumps(v,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def numeric(v):
 s=norm(v)
 if re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?',s):
  try:return str(Decimal(s).normalize())
  except InvalidOperation:pass
 return s

def prints(header,rows):
 vals=[[numeric(v) for v in row] for row in rows];return dict(header=h([norm(x) for x in header]),body=h(sorted(sorted(r) for r in vals)),full=h([[norm(x) for x in header],sorted(vals)]),rows=len(vals),columns=len(header))

def main():
 z=zipfile.ZipFile('source.zip');data=json.loads(z.read('DuSQL/db_content.json'));qs=json.loads(z.read('DuSQL/test.json'));tqa=defaultdict(set);qq=set();src='https://raw.githubusercontent.com/ZhuiyiTechnology/TableQA/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c/'
 tables=[]
 for sp in ('train','val','test','final'):
  root=sp+'/'+('final_test' if sp=='final' else sp)
  for ext in ('.tables.json','.json'):
   try:
    path=Path('prior-'+sp+ext)
    if not path.exists():path.write_bytes(urlopen(src+root+ext,timeout=50).read())
    records=[json.loads(s) for s in path.read_bytes().splitlines() if s.strip()]
   except Exception as e:
    if sp=='final' and ext=='.json':continue
    raise
   if ext=='.tables.json':
    for rec in records:
     a=prints(rec['header'],rec['rows']);tables.append(a)
     for k in ('header','body','full'):tqa[k].add(a[k])
   else:
    for rec in records:
     if rec.get('question'):qq.add(h(norm(rec['question'])))
 byfamily=[];tq=defaultdict(list)
 for pos,r in enumerate(qs):tq[r['db_id']].append(dict(i=pos,q=h(norm(r['question'])),id=h(norm(r['question_id'])),overlap=h(norm(r['question'])) in qq))
 for r in data:
  ts=[]
  for k,t in r['tables'].items():
   a=prints(t['header'],t['cell']);a['table']=h(norm(k));ts.append(a)
  byfamily.append(dict(db=h(norm(r['db_id'])),tables=ts,questions=tq[r['db_id']],shared_tableqa={k:sum(t[k] in tqa[k] for t in ts) for k in ('header','body','full')}))
 out=dict(tableqa_tables=len(tables),tableqa_questions=len(qq),source_databases=len(data),source_test=len(qs),families=byfamily);Path('identity-ledger.json').write_text(json.dumps(out,separators=(',',':')));live=[r for r in byfamily if r['questions']];print('publisher',len(data),len(qs),'test families',len(live),'all prior tables',len(tables),'unique prior questions',len(qq));print('exact hits', {k:sum(r['shared_tableqa'][k] for r in live) for k in ('header','body','full')},'Q hits',sum(x['overlap'] for r in live for x in r['questions']));print('db/test usable',sum(len(r['questions'])>=3 and not r['shared_tableqa']['body'] for r in live))

if __name__=='__main__':main()
