"""Execute the recorded G and R strings directly on pinned read-only databases."""
import argparse
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import threading
import time
from zipfile import ZipFile

from freeze import FILE_URL, HERE, get, save, sha


def packed(value):
    return json.dumps(value, separators=(',',':'), sort_keys=True).encode()


def observed(rows, arity):
    texts = [repr(row) for row in rows]
    def numeric_compatible(x):
        if isinstance(x, (date, datetime)):
            return x.isoformat(' ') if isinstance(x, datetime) else x.isoformat()
        if isinstance(x, Decimal):
            return int(x) if x == x.to_integral_value() else float(x)
        if type(x) is float and x.is_integer():
            return int(x)
        return x
    loose = [repr(tuple(numeric_compatible(x) for x in row)) for row in rows]
    return dict(status='ok', arity=arity, rows=len(rows),
                ord=sha(packed([arity,texts])), bag=sha(packed([arity,sorted(Counter(texts).items())])),
                compatible_ord=sha(packed([arity,loose])),
                compatible_bag=sha(packed([arity,sorted(Counter(loose).items())])))


def read_sqlite(path):
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)
    db.text_factory = lambda b: b.decode('utf-8', 'replace')
    db.execute('PRAGMA trusted_schema=OFF')
    db.execute('PRAGMA query_only=ON')
    return db


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def inventory(path):
    db = read_sqlite(path)
    try:
        tables = [x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        counts = {t: db.execute('SELECT count(*) FROM ' + quoted(t)).fetchone()[0] for t in tables}
        fks = sum(len(db.execute('PRAGMA foreign_key_list(' + quoted(t) + ')').fetchall()) for t in tables)
        quick = db.execute('PRAGMA quick_check').fetchall() == [('ok',)]
        try:
            violations = sum(1 for _ in db.execute('PRAGMA foreign_key_check'))
            fk_status = 'ok' if violations == 0 else 'violations'
        except sqlite3.DatabaseError:
            fk_status, violations = 'check_error', None
        return dict(tables=counts, fk_columns=fks, foreign_keys=fk_status,
                    violations=violations, quick_check=quick)
    finally:
        db.close()


def db_content(path, tables):
    db = read_sqlite(path)
    try:
        return {t: Counter(repr(row) for row in db.execute('SELECT * FROM ' + quoted(t))) for t in tables}
    finally:
        db.close()


def sqlite_pair(path, sql):
    conn = read_sqlite(path)
    results = {}
    for role, text in sql.items():
        started = time.monotonic()
        conn.set_progress_handler(lambda: time.monotonic()-started > 2, 1000)
        try:
            cur = conn.execute(text)
            arity, rows = len(cur.description), []
            for row in cur:
                if len(rows) >= 200_000 or time.monotonic() - started > 2:
                    results[role] = dict(status='cap')
                    break
                rows.append(row)
            else:
                results[role] = observed(rows, arity)
        except sqlite3.DatabaseError as e:
            results[role] = dict(status='timeout' if 'interrupt' in str(e).lower() else 'error',
                                 error=type(e).__name__)
        finally:
            conn.set_progress_handler(None,0)
    conn.close()
    return results


def duck_pair(path, sql):
    import duckdb
    db = duckdb.connect()
    try:
        db.execute('LOAD sqlite')
        db.execute("SET threads=1")
        db.execute("ATTACH '" + str(path.resolve()).replace("'", "''") + "' AS imported (TYPE SQLITE, READ_ONLY)")
        db.execute('USE imported')
        results = {}
        for role,text in sql.items():
            timer = threading.Timer(10, db.interrupt)
            timer.start()
            try:
                cur = db.execute(text)
                arity = len(cur.description)
                rows = cur.fetchmany(200_001)
                results[role] = dict(status='cap') if len(rows)>200_000 else observed(rows, arity)
            except duckdb.Error as e:
                results[role] = dict(status='timeout' if isinstance(e,duckdb.InterruptException) else 'error',
                                     error=type(e).__name__)
            finally:
                timer.cancel()
                timer.join()
        return results
    finally:
        db.close()


def database_path(root, db):
    return next(p for p in (root/(db+'.sqlite'),root/db/(db+'.sqlite')) if p.is_file())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lever-zip', type=Path, required=True)
    p.add_argument('--db-dir', type=Path, required=True)
    p.add_argument('--suite-cache', type=Path, required=True)
    p.add_argument('--fetch', action='store_true', help='Download missing pinned alternative images.')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    import duckdb
    manifest = json.loads((HERE/'manifest.json').read_bytes())
    assert sha(a.lever_zip.read_bytes()) == manifest['lever_zip_sha256']
    with ZipFile(a.lever_zip) as archive:
        member = archive.read(manifest['source_member'])
    assert sha(member) == manifest['source_member_sha256']
    source = member.splitlines()
    files = {}
    inventories = {}
    for db,sig in manifest['d0'].items():
        loc = database_path(a.db_dir,db)
        assert sha(loc.read_bytes()) == sig
        files[db] = loc
        inventories[db] = inventory(loc)
    a.suite_cache.mkdir(parents=True, exist_ok=True)
    for info in manifest['images']:
        name,db = info['name'],info['db']
        path = a.suite_cache/name
        if not path.is_file() and a.fetch:
            raw = get(FILE_URL.format(info['source_id']))
            assert sha(raw) == info['sha256']
            path.write_bytes(raw)
        assert sha(path.read_bytes()) == info['sha256']
        files[name] = path
        stats = inventory(path)
        counts = stats['tables']
        if counts != inventories[db]['tables']:
            stats['data_change_from_d0'] = 'table_counts'
        elif db_content(path,counts) != db_content(files[db],counts):
            stats['data_change_from_d0'] = 'table_values'
        else:
            stats['data_change_from_d0'] = 'unchanged'
        inventories[name] = stats
    records = []
    for pair in manifest['pairs']:
        key, db = pair['id'],pair['db']
        raw = json.loads(source[key])
        assert raw['metadata']['db_id'] == db
        sql = {r:raw['generated_programs'][pair[r]['slot']]['code'] for r in ('G','R')}
        assert all(sha(text.encode())==pair[r]['sql_sha256'] for r,text in sql.items())
        base = sqlite_pair(files[db],sql)
        records.append(dict(id=key, db=db, engine='sqlite', image=db, panels=['d0'], results=base))
        port = duck_pair(files[db],sql)
        records.append(dict(id=key, db=db, engine='duckdb', image=db, panels=['d0'], results=port))
        for info in manifest['images']:
            if info['db'] != db:
                continue
            panels = []
            if info['query_index']==pair['query_index']:
                panels.append('matched')
            if info['version']==0 and info['query_index'] in range(5):
                panels.append('fixed')
            if panels:
                name = info['name']
                records.append(dict(id=key, db=db, engine='sqlite',image=name,panels=panels,
                                    results=sqlite_pair(files[name],sql)))
    save(a.output, dict(images=inventories,records=records,
                        versions=dict(sqlite=sqlite3.sqlite_version,duckdb=duckdb.__version__)))

if __name__=='__main__':
    main()
