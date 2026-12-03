"""Count public base-table rows and pin the original SQLite images used by the native reference."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from stage_sources import YALE

def describe(yale):
    assert sha256(yale.read_bytes()).hexdigest()==YALE
    out=[]
    with ZipFile(yale) as z, TemporaryDirectory() as tmp:
        rows=json.loads(z.read('spider_data/test.json'))
        for db in sorted({r['db_id'] for r in rows}):
            blob=z.read(f'spider_data/test_database/{db}/{db}.sqlite')
            p=Path(tmp)/f'{db}.sqlite';p.write_bytes(blob)
            con=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
            names=[r[0] for r in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
            counts=[con.execute('select count(*) from "'+n.replace('"','""')+'"').fetchone()[0] for n in names]
            con.close();p.unlink()
            out.append(dict(family=db,requests=sum(r['db_id']==db for r in rows),bytes=len(blob),sha256=sha256(blob).hexdigest(),base_tables=len(names),base_rows=sum(counts)))
    return out
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('yale',type=Path);ap.add_argument('output',type=Path);a=ap.parse_args()
    a.output.write_text(json.dumps(describe(a.yale),sort_keys=True,indent=2)+'\n')
