"""Worker-only materialization of the selected publicly released DuSQL snapshots."""
from contextlib import closing
from hashlib import sha256
import io
import json
from pathlib import Path
import sqlite3
from urllib.request import urlopen
import zipfile
from source_identity import h, norm, prints


def sha(value): return sha256(value.encode()).hexdigest()
def save(path,value): Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def ident(x): return '"'+x.replace('"','""')+'"'
def affinity(v):
    t=norm(v)
    return 'NUMERIC' if t in ('number','real','integer','numeric','float','int','double') else 'TEXT'


def main():
    root=Path.cwd()
    source=root/'source.zip'
    if not source.exists():
        source.write_bytes(urlopen('https://dataset-bj.cdn.bcebos.com/qianyan/DuSQL.zip',timeout=60).read())
    payload=source.read_bytes()
    assert sha256(payload).hexdigest()=='292a3e8b3d0084e1d03323c0f849bf823749a62ca4f1fcf57399772735f3d0ff'
    z=zipfile.ZipFile(io.BytesIO(payload))
    data=json.loads(z.read('DuSQL/db_content.json'));metadata=json.loads(z.read('DuSQL/db_schema.json'));qs=json.loads(z.read('DuSQL/test.json'))
    bydb={h(norm(x['db_id'])):x for x in data}
    schemas={h(norm(x['db_id'])):x for x in metadata}
    selected=json.loads((root/'split.json').read_bytes())['selected']
    inputs=[]; receipts=[]
    for fi,family in enumerate(selected):
        dbid=family['db'];raw=bydb[dbid];meta=schemas[dbid];path=root/f'db-{fi}.sqlite';ddls=[];checked=[];cells=0
        assert not path.exists()
        with closing(sqlite3.connect(path)) as db:
            for name,table in raw['tables'].items():
                header=table['header'];types=table['type'];rows=table['cell']
                assert len(header)==len(types) and len(rows)==5
                orig=prints(header,rows)
                matched=next(t for t in family['tables'] if t['table']==h(norm(name)))
                assert all(matched[k]==v for k,v in orig.items())
                fields=[ident(col)+' '+affinity(typ) for col,typ in zip(header,types,strict=True)]
                ddl=f'CREATE TABLE {ident(name)} ('+', '.join(fields)+')'
                db.execute(ddl); db.executemany('INSERT INTO '+ident(name)+' VALUES ('+','.join('?' for _ in header)+')',rows)
                got=db.execute('SELECT * FROM '+ident(name)+' ORDER BY rowid').fetchall()
                assert len(got)==len(rows) and all(len(r)==len(header) for r in got)
                # SQLite numeric affinity may canonicalize numeric strings (e.g. a leading 0).
                # Independent typed round trip uses the SQLite engine's own parameter affinity.
                for j,typ in enumerate(types):
                    check=sqlite3.connect(':memory:')
                    check.execute('CREATE TABLE ref(x '+affinity(typ)+')')
                    check.executemany('INSERT INTO ref VALUES(?)',[(r[j],) for r in rows])
                    assert [r[j] for r in got]==[r[0] for r in check.execute('SELECT x FROM ref ORDER BY rowid')]
                    check.close()
                cells+=sum(len(r) for r in got);checked.append(orig['full']);ddls.append(ddl+';')
            db.commit()
            assert db.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        assert len(checked)==len(family['tables'])
        # Publisher's foreign key metadata is provided as an annotation on the schema.
        names=meta.get('table_names_original') or meta['table_names']
        cols=meta.get('column_names_original') or meta['column_names']
        relations=[]
        for a,b in meta.get('foreign_keys',[]):
            ia,ca=cols[a];ib,cb=cols[b];relations.append(ident(names[ia])+'.'+ident(ca)+' = '+ident(names[ib])+'.'+ident(cb))
        schema='\n'.join(ddls)+ ('\nForeign key relationships: '+', '.join(relations) if relations else '')
        receipts.append(dict(family=fi, db=dbid, tables=len(checked), rows=5*len(checked), cells=cells, fks=len(relations), database_sha=sha256(path.read_bytes()).hexdigest()))
        for frozen in family['questions']:
            src=qs[frozen['i']];assert h(norm(src['question']))==frozen['q'] and h(norm(src['question_id']))==frozen['id'] and h(norm(src['db_id']))==dbid
            prompt='Write one short, executable SQLite SELECT answering the question. Use the exact physical table and column identifiers from the schema. Return only a fenced SQL block.\n\n'+schema+'\n\nQuestion:\n'+src['question']
            inputs.append(dict(id=frozen['i'],db=dbid,cluster=fi,seed=int(sha('third-vote-v1|generation|'+frozen['q'])[:8],16),prompt=prompt,prompt_sha=sha(prompt)))
    assert len(inputs)==48
    save(root/'inputs-private.json',inputs);save(root/'materialized.json',receipts)
    print('created images',len(receipts),'inputs',len(inputs),'tables',sum(r['tables'] for r in receipts),flush=True)

if __name__=='__main__': main()
