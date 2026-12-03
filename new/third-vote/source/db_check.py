"""Remote verification of materialized family structure and the source's FK hints."""
import json
import sqlite3
from pathlib import Path
from zipfile import ZipFile
from source_identity import h,norm
from intake import save


def main():
    z=ZipFile('source.zip');meta={h(norm(r['db_id'])):r for r in json.loads(z.read('DuSQL/db_schema.json'))}
    selected=json.loads(Path('split.json').read_bytes())['selected'];audit=[]
    for i,f in enumerate(selected):
        schema=meta[f['db']];names=schema.get('table_names_original') or schema['table_names']
        columns=schema.get('column_names_original') or schema['column_names'];conn=sqlite3.connect(Path('db-'+str(i)+'.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
        declared={r[0].casefold():{c[1].casefold() for c in conn.execute('SELECT * FROM pragma_table_info(?)',(r[0],))} for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        mapped=[]
        for a,b in schema.get('foreign_keys',[]):
            def found(x):
                ti,name=columns[x]
                return names[ti].casefold() in declared and name.casefold() in declared[names[ti].casefold()]
            mapped.append(found(a) and found(b))
        audit.append(dict(family=i,fk_hints=len(mapped),both_columns_resolve=sum(mapped),missing_hint_columns=len(mapped)-sum(mapped),actual_table_count=len(declared),integrity_ok=conn.execute('PRAGMA integrity_check').fetchone()[0]=='ok'))
        conn.close()
    save('db-check.json',audit)
    print('families',len(audit),'FK hints',sum(r['fk_hints'] for r in audit),'unresolved',sum(r['missing_hint_columns'] for r in audit))


if __name__=='__main__':main()
