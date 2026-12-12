"""Import and verify one full BIRD source image in two fresh, confined databases."""
import argparse
from collections import Counter
from hashlib import file_digest
import json
import os
from pathlib import Path
import sqlite3

import duckdb
import pandas as pd
import psycopg

ROOT = Path(__file__).resolve().parent

def ident(name):
    return '"' + name.replace('"', '""') + '"'

class InvalidText(str):
    pass

def decode(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return InvalidText(raw.decode("utf-8", "replace"))

def target_type(kinds, decl):
    kinds = set(kinds) - {"NoneType"}
    if not kinds:
        if "INT" in decl.upper():
            return "bigint"
        if any(s in decl.upper() for s in ("REAL", "DOUB", "FLOA")):
            return "double precision"
        return "text"
    if kinds == {"int"}:
        return "bigint"
    if kinds <= {"int", "float"}:
        return "double precision"
    if kinds == {"bytes"}:
        return "bytea"
    return "text"

def schema_indexes(src, table, meta):
    keys = {}
    primary = tuple(row[1].lower() for row in sorted((r for r in meta if r[5]),key=lambda r:r[5]))
    if primary:
        keys[primary] = True
    for ix in src.execute("pragma index_list(" + ident(table) + ")"):
        assert not ix[4], "partial index requires explicit amendment"
        cols = []
        for row in src.execute("pragma index_xinfo(" + ident(ix[1]) + ")"):
            if row[5]:
                assert row[1] >= 0 and not row[3] and row[4].upper()=="BINARY"
                cols.append(row[2].lower())
        keys[tuple(cols)] = bool(ix[2]) or keys.get(tuple(cols), False)
    return keys,primary

def load(args):
    db = args.image.stem
    pins = args.pins
    with args.image.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == pins["sha256"]
    assert args.image.stat().st_size == pins["bytes"]
    src = sqlite3.connect(args.image.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    names = [r[0] for r in src.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name")]
    src.text_factory = decode
    target = args.work/(db+".duckdb")
    assert not target.exists()
    du = duckdb.connect(str(target))
    pg = psycopg.connect(args.dsn,autocommit=True)
    assert pg.execute("select current_database()").fetchone()[0] == "research_native"
    pg.execute("create schema "+ident(db.lower()))
    pg.execute("set search_path to "+ident(db.lower()))
    pg.execute("set maintenance_work_mem='128MB'")
    du.execute("set threads=1")
    du.execute("set memory_limit='768MB'")
    rec = {"db":db, "source_sha256":pins["sha256"],"source_bytes":pins["bytes"],"tables":{}}
    for idx,name in enumerate(names):
        nt = ident(name.lower())
        meta = list(src.execute("pragma table_info("+ident(name)+")"))
        cols = [m[1].lower() for m in meta]
        storage = [Counter() for _ in cols]
        nul, invalid = Counter(), Counter()
        scan = "select * from "+ident(name)
        for row in src.execute(scan):
            for col, v in enumerate(row):
                storage[col][type(v).__name__ if type(v) != InvalidText else "str"] += 1
                if isinstance(v,str):
                    if "\0" in v: nul[cols[col]] += 1
                    if type(v)==InvalidText: invalid[cols[col]] += 1
        types = [target_type(c,m[2]) for c,m in zip(storage,meta)]
        textcols = [i for i,t in enumerate(types) if t == "text"]
        ddl = ", ".join(ident(c)+" "+t for c,t in zip(cols,types))
        # Read-only native service. UNLOGGED avoids charging disk for a second WAL copy.
        pg.execute("create unlogged table "+nt+" ("+ddl+")")
        du.execute("create table "+nt+" ("+ddl+")")
        keys,primary = schema_indexes(src,name,meta)
        batchrows = src.execute(scan)
        count = 0
        with pg.cursor() as cur, cur.copy("copy "+nt+" from stdin") as dest:
            while rows:=batchrows.fetchmany(6000):
                for i,row in enumerate(rows):
                    line=list(row)
                    for j in textcols:
                        if line[j] is not None:
                            line[j]=str(line[j]).replace("\0","\ufffd")
                    rows[i]=line
                    dest.write_row(line)
                incoming = pd.DataFrame(rows,columns=cols,dtype=object)
                du.register("_incoming_bird",incoming)
                du.execute("insert into "+nt+" select * from _incoming_bird")
                du.unregister("_incoming_bird")
                count+=len(rows)
        expected = []
        for k,(sig,unique) in enumerate(sorted(keys.items())):
            ixname=f"bird_{idx}_{k}"
            statement="create "+("unique " if unique else "")+"index "+ident(ixname)+" on "+nt+" ("+",".join(map(ident,sig))+")"
            for engine in (pg,du): engine.execute(statement)
            expected.append(ixname)
        dkeys = sorted(row[0] for row in du.execute("select index_name from duckdb_indexes() where table_name=?",[name.lower()]).fetchall())
        pkeys = sorted(row[0] for row in pg.execute("select indexname from pg_indexes where schemaname=%s and tablename=%s",(db.lower(),name.lower())).fetchall())
        assert sorted(expected) == dkeys == pkeys
        for engine in (pg,du):
            engine.execute("analyze "+nt)
            assert count == engine.execute("select count(*) from "+nt).fetchone()[0]
        assert count == src.execute("select count(*) from "+ident(name)).fetchone()[0]
        rec["tables"][name] = dict(rows=count,columns=cols,declared=[m[2] for m in meta],types=types,storage=storage,
            primary_columns=primary,indexes=[dict(columns=sig,unique=val) for sig,val in sorted(keys.items())],
            native_indexes_checked=len(expected),invalid_utf8_fields=invalid,embedded_nul_fields=nul)
        print(db,name,count,flush=True)
    du.close()
    rec["duck_bytes"] = target.stat().st_size
    rec["pg_table_index_bytes"] = pg.execute("select coalesce(sum(pg_total_relation_size(c.oid)),0)::bigint from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname=%s and c.relkind='r'",(db.lower(),)).fetchone()[0]
    pg.close()
    src.close()
    args.report.write_text(json.dumps(rec,sort_keys=True,indent=1)+"\n")
