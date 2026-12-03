"""Execute the WTA pair on two real source revisions of its sole input relation."""
import argparse
import csv
import io
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from freeze import HERE, get, save, sha
from replay import database_path, observed, read_sqlite

REVISIONS = {
    '2017-09-14': ('992ae8e84e2a87073e0f7d9d4223321b22dd46ce','14f2a48c64724c80226c24f6b070f7dc87bf7bbb589c70a2ffa6cd67804c9d57'),
    '2024-12-30': ('225f6afd12d906cbe9bfab507551cdc5f346a540','c954c4048bac099134721fcf60d19982910f6dd7392e0b77e11a17db14628feb'),
}
URL = 'https://raw.githubusercontent.com/Haz22537/JEFFSM_tennis_wta/{}/wta_players.csv'


def capture(db, sql):
    rows = {r[0]:r for r in db.execute('SELECT * FROM players')}
    results = {}
    for role,text in sql.items():
        cursor = db.execute(text)
        results[role] = observed(cursor.fetchall(),len(cursor.description))
    return rows,results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('lever-zip','db-dir','cache','output'):
        p.add_argument('--'+name, required=True, type=Path)
    a = p.parse_args()
    a.cache.mkdir(parents=True,exist_ok=True)
    manifest = json.loads((HERE/'manifest.json').read_bytes())
    pair, = [r for r in manifest['pairs'] if r['id']==475]
    path = database_path(a.db_dir,pair['db'])
    assert sha(path.read_bytes())==manifest['d0'][pair['db']]
    assert sha(a.lever_zip.read_bytes())==manifest['lever_zip_sha256']
    with ZipFile(a.lever_zip) as zipfile:
        src = zipfile.read(manifest['source_member'])
    assert sha(src)==manifest['source_member_sha256']
    row = json.loads(src.splitlines()[pair['id']])
    sql = {arm:row['generated_programs'][pair[arm]['slot']]['code'] for arm in ('G','R')}
    assert all(sha(text.encode())==pair[arm]['sql_sha256'] for arm,text in sql.items())
    original = read_sqlite(path)
    ddl = original.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='players'").fetchone()[0]
    base,d0 = capture(original,sql)
    original.close()
    assert all(r['ord']==pair['ordered_d0'] for r in d0.values())
    output = dict(id=pair['id'],d0=dict(player_count=len(base),results=d0),rosters={})
    for day,(commit,target) in REVISIONS.items():
        path = a.cache/(commit+'.csv')
        if not path.is_file():
            data = get(URL.format(commit))
            assert sha(data)==target
            path.write_bytes(data)
        data = path.read_bytes()
        assert sha(data)==target
        reader = csv.reader(io.StringIO(data.decode('utf-8-sig','replace'),newline=''))
        if day=='2024-12-30':
            header = next(reader)
            assert header[:6]==['player_id','name_first','name_last','hand','dob','ioc']
        conn = sqlite3.connect(':memory:')
        conn.execute(ddl)
        count = 0
        for r in reader:
            assert r[0].isdigit() and len(r)>=6
            conn.execute('INSERT INTO players VALUES (?,?,?,?,?,?)',r[:6])
            count += 1
        rows,results = capture(conn,sql)
        common = set(rows)&set(base)
        assert len(rows)==count
        assert conn.execute('PRAGMA quick_check').fetchall()==[('ok',)]
        assert not conn.execute('PRAGMA foreign_key_check').fetchall()
        conn.close()
        output['rosters'][day] = dict(commit=commit, source_sha256=target, source_bytes=len(data),
                 rows=count, common_ids=len(common),matching_rows=sum(rows[i]==base[i] for i in common),
                 matching_country_codes=sum(rows[i][5]==base[i][5] for i in common),results=results)
    save(a.output,output)

if __name__=='__main__':
    main()
