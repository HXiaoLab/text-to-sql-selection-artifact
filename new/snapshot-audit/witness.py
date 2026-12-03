"""Run the separately registered null-key existence check on a disposable database."""
import argparse
import json
import sqlite3
from pathlib import Path
from zipfile import ZipFile

from freeze import HERE, save, sha
from replay import database_path, observed, read_sqlite


def capture(db, sql):
    counts = {}
    for table in ('employee','evaluation'):
        counts[table] = db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
    result = {}
    for arm, text in sql.items():
        cursor = db.execute(text)
        result[arm] = observed(cursor.fetchall(),len(cursor.description))
    return dict(tables=counts, null_employee_ids=db.execute(
                'SELECT count(*) FROM evaluation WHERE Employee_ID IS NULL').fetchone()[0],
                fk_check_rows=len(db.execute('PRAGMA foreign_key_check').fetchall()),
                quick_check=[r[0] for r in db.execute('PRAGMA quick_check')], results=result)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('lever-zip','db-dir','output'):
        p.add_argument('--' + name, required=True, type=Path)
    a = p.parse_args()
    manifest = json.loads((HERE/'manifest.json').read_bytes())
    pair, = [r for r in manifest['pairs'] if r['id']==282]
    db_name = pair['db']
    src = database_path(a.db_dir,db_name)
    assert sha(src.read_bytes())==manifest['d0'][db_name]
    assert sha(a.lever_zip.read_bytes())==manifest['lever_zip_sha256']
    with ZipFile(a.lever_zip) as z:
        member = z.read(manifest['source_member'])
    assert sha(member)==manifest['source_member_sha256']
    row = json.loads(member.splitlines()[pair['id']])
    sql = {k:row['generated_programs'][pair[k]['slot']]['code'] for k in ('G','R')}
    assert all(sha(text.encode())==pair[k]['sql_sha256'] for k,text in sql.items())
    db = sqlite3.connect(':memory:')
    original = read_sqlite(src)
    original.backup(db)
    original.close()
    db.execute('PRAGMA foreign_keys=ON')
    assert db.execute('PRAGMA foreign_keys').fetchone()==(1,)
    before = capture(db,sql)
    assert all(r['ord']==pair['ordered_d0'] for r in before['results'].values())
    ddl = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='evaluation'").fetchone()[0]
    db.execute('INSERT INTO evaluation (Employee_ID, Year_awarded, Bonus) '
               'SELECT NULL, Year_awarded, Bonus FROM evaluation ORDER BY rowid LIMIT 1')
    db.commit()
    assert db.total_changes==1
    after = capture(db,sql)
    db.close()
    save(a.output,dict(id=pair['id'],schema=ddl,foreign_keys_enabled=True,affected_rows=1,
                       before=before, after=after))

if __name__=='__main__':
    main()
