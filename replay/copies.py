"""SQLite copy construction used for Section 6. All changes target new files."""

import argparse
import shutil
import sqlite3 as sq
from contextlib import closing
from hashlib import sha256
from pathlib import Path


def read(path):
    db = sq.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True, cached_statements=0)
    db.text_factory = lambda b: b.decode("utf-8", "replace")
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    return db


def ident(t):
    return '"' + t.replace('"', '""') + '"'


FAMILIES = ("repeat", "record", "tie", "update", "missing")
INSERTS = FAMILIES[:3]
PARTS = 5
ISO = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"


def missing_parents(db, table):
    """Check each link when a parent key is not declared UNIQUE.

    This tests existence, not uniqueness of the parent. A NULL in any
    component exempts a child. Use the parent's collation and affinity.
    """
    keys = {}
    for key, seq, parent, child, target, *_ in db.execute(
        f"PRAGMA main.foreign_key_list({ident(table)})"
    ):
        keys.setdefault((key, parent), []).append((seq, child, target))
    if not keys:
        raise ValueError(f"Cannot inspect foreign keys in {table}")
    bad = set()
    for (key, parent), fields in keys.items():
        cols = sorted(fields)
        targets = [c for _, _, c in cols]
        if any(c is None for c in targets):
            pk = sorted(
                (r[5], r[1]) for r in db.execute(f"PRAGMA main.table_info({ident(parent)})") if r[5]
            )
            if len(pk) != len(cols) or any(c is not None for c in targets):
                raise ValueError(f"Cannot resolve {table} -> {parent}")
            targets = [c for _, c in pk]
        children = [f"c.{ident(c)}" for _, c, _ in cols]
        present = " AND ".join(f"{c} IS NOT NULL" for c in children)
        match = " AND ".join(f"p.{ident(t)} = +{c}" for t, c in zip(targets, children))
        sql = (
            f"SELECT c.rowid FROM main.{ident(table)} c WHERE {present} "
            f"AND NOT EXISTS (SELECT 1 FROM main.{ident(parent)} p WHERE {match})"
        )
        bad.update((table, rid, parent, key) for (rid,) in db.execute(sql))
    return bad


def violations(db):
    """A malformed declaration in one table must not hide other violations."""
    bad = set()
    for (table,) in db.execute(
        "SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*'"
    ):
        try:
            rows = db.execute(f"PRAGMA main.foreign_key_check({ident(table)})").fetchall()
        except sq.Error as exc:
            if "foreign key mismatch" not in str(exc).lower():
                raise
            rows = missing_parents(db, table)
        bad.update(rows)
    return bad


def schema(db):
    return db.execute(
        "select type,name,tbl_name,sql from sqlite_master order by type,name"
    ).fetchall()


def describe(path):
    """Decide from the original alone how each table takes part in each family."""
    with closing(read(path)) as db:
        assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        assert not any(r[0] in ("trigger", "view") for r in schema(db))
        tables = [r[1] for r in schema(db) if r[0] == "table" and not r[1].startswith("sqlite_")]
        cols = {t: db.execute(f"PRAGMA table_info({ident(t)})").fetchall() for t in tables}
        named = {t.lower(): t for t in tables}
        child, parent = {t: set() for t in tables}, {t: set() for t in tables}
        for t in tables:
            for r in db.execute(f"PRAGMA foreign_key_list({ident(t)})"):
                child[t].add(r[3].lower())
                up = named[r[2].lower()]
                key = [c[1] for c in cols[up] if c[5]] if r[4] is None else [r[4]]
                parent[up].update(k.lower() for k in key)
        out = {}
        for t in tables:
            q = ident(t)
            pk = [c[1] for c in sorted(cols[t], key=lambda c: c[5]) if c[5]]
            unique = [
                [c[2] for c in db.execute(f"PRAGMA index_info({ident(r[1])})")]
                for r in db.execute(f"PRAGMA index_list({q})")
                if r[2]
            ]
            keys = [k for i, k in enumerate([pk, *unique]) if k and k not in [pk, *unique][:i]]
            n = db.execute(f"select count(*) from {q}").fetchone()[0]
            kind, name = {}, {}
            for c in cols[t]:
                x = ident(c[1])
                full, numbers, whole, dates = db.execute(
                    f"select count({x}), total(typeof({x}) in ('integer','real')), total(typeof({x})='integer'),"
                    f" total(typeof({x})='text' and {x} glob '{ISO}*') from {q}"
                ).fetchone()
                kind[c[1]] = (
                    "integer"
                    if full and whole == full
                    else "number"
                    if numbers > full / 2
                    else "date"
                    if dates > full / 2
                    else "text"
                )
                name[c[1]] = False
                if kind[c[1]] == "text" and full:
                    name[c[1]] = (
                        db.execute(f"select count(distinct {x}) from {q}").fetchone()[0] >= full / 2
                    )
            fresh, blocked = {}, False
            for key in keys:
                if any(k in fresh for k in key):
                    continue
                free = [k for k in key if k.lower() not in child[t]]
                pick = next(
                    (k for kinds in ("integer", "date") for k in free if kind[k] == kinds), None
                )
                if pick is None and len(key) == 1 and free and kind[key[0]] == "text":
                    pick = key[0]
                if pick is None:
                    blocked = True
                    break
                x = ident(pick)
                if kind[pick] == "integer":
                    lo, hi = db.execute(f"select min({x}), max({x}) from {q}").fetchone()
                    fresh[pick] = ("integer", hi - lo + 1)
                elif kind[pick] == "date":
                    span = db.execute(
                        f"select julianday(max({x})) - julianday(min({x})) from {q}"
                    ).fetchone()[0]
                    fresh[pick] = ("date", int(span) + 1)
                else:
                    fresh[pick] = ("text", 0)
            locked = {k.lower() for key in keys for k in key} | child[t] | parent[t]
            out[t] = dict(
                rows=n,
                columns=[c[1] for c in cols[t]],
                kind=kind,
                fresh=None if blocked else fresh,
                names=[c for c in kind if name[c] and c.lower() not in locked],
                measures=[c for c in kind if kind[c] != "text" and c.lower() not in locked],
                cells=[c[1] for c in cols[t] if c[1].lower() not in locked],
                nullable=[c[1] for c in cols[t] if c[1].lower() not in locked and not c[3]],
            )
        bad = violations(db)
        return dict(schema=schema(db), tables=out, bad=sorted(map(list, bad), key=repr))


def assign(db, name, family, t, n):
    """Give every row of the original one of five parts and a donor."""
    rids = [r[0] for r in db.execute(f"select rowid from src.{ident(t)} order by rowid")]
    assert len(rids) == n
    prefix = f"perturb-v1|{family}|{name}|{t}|".encode()

    def rows():
        for i, rid in enumerate(rids):
            h = sha256(prefix + str(rid).encode()).digest()
            donor = rids[(i + 1 + int.from_bytes(h[8:16], "big") % (n - 1)) % n]
            yield rid, int.from_bytes(h[:8], "big") % PARTS, donor

    db.execute("drop table if exists temp.m")
    db.execute("create temp table m(rid integer primary key, part int, donor int)")
    db.executemany("insert into temp.m values (?,?,?)", rows())


def fresh_value(column, rule):
    kind, span = rule
    x = "r." + ident(column)
    if kind == "integer":
        return f"{x}+{span}"
    if kind == "date":
        return f"date({x},'+{span} days')"
    return f"{x}||'~'"


def perturb(db, name, family, b, info):
    """Change one copy in place and return rows or cells changed per table."""
    changed = {}
    for t, d in info["tables"].items():
        q = ident(t)
        if d["rows"] < 2 or (family in INSERTS and d["fresh"] is None):
            continue
        cells = {"update": d["cells"], "missing": d["nullable"]}.get(family)
        if cells == []:
            continue
        assign(db, name, family, t, d["rows"])
        if family in INSERTS:
            donated = {"repeat": [], "record": d["measures"], "tie": d["names"]}[family]
            values = [
                fresh_value(c, d["fresh"][c])
                if c in d["fresh"]
                else ("d." if c in donated else "r.") + ident(c)
                for c in d["columns"]
            ]
            broken = {r[1] for r in info["bad"] if r[0] == t}
            db.execute("create temp table if not exists broken(rid integer primary key)")
            db.execute("delete from temp.broken")
            db.executemany("insert into temp.broken values (?)", ((k,) for k in broken))
            cur = db.execute(
                f"insert into main.{q} ({','.join(map(ident, d['columns']))}) select {','.join(values)}"
                f" from temp.m m join src.{q} r on r.rowid=m.rid join src.{q} d on d.rowid=m.donor"
                " where m.part=? and m.rid not in (select rid from temp.broken) order by m.rid",
                (b,),
            )
            changed[t] = cur.rowcount
        else:

            def new(c):
                return "null" if family == "missing" else "d." + ident(c)

            sets = ",".join(
                f"{ident(c)}=case when (m.part+{i})%{PARTS}={b} then {new(c)} else {q}.{ident(c)} end"
                for i, c in enumerate(cells)
            )
            db.execute(
                f"update main.{q} set {sets} from temp.m m join src.{q} d on d.rowid=m.donor"
                f" where m.rid={q}.rowid"
            )
            changed[t] = None
    return changed


def audit(db, family, info, changed):
    """The original rows survive, and only the planned cells differ."""
    out = {}
    for t, d in info["tables"].items():
        q = ident(t)
        differ = "+".join(f"(o.{ident(c)} is not s.{ident(c)})" for c in d["columns"])
        kept, cells = db.execute(
            f"select count(*), total({differ}) from src.{q} s join main.{q} o on o.rowid=s.rowid"
        ).fetchone()
        n = db.execute(f"select count(*) from main.{q}").fetchone()[0]
        assert kept == d["rows"]
        if family in INSERTS:
            assert cells == 0 and n == d["rows"] + changed.get(t, 0)
            out[t] = changed.get(t, 0)
        else:
            assert n == d["rows"] and (cells == 0 or t in changed)
            keys = [c for c in d["columns"] if c not in d["cells"]]
            if keys and t in changed:
                moved = "+".join(f"(o.{ident(c)} is not s.{ident(c)})" for c in keys)
                assert not db.execute(
                    f"select total({moved}) from src.{q} s join main.{q} o on o.rowid=s.rowid"
                ).fetchone()[0]
            out[t] = int(cells)
    return out


def inspect(db):
    assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
    schema = db.execute(
        "select type,name,tbl_name,sql from sqlite_master order by type,name"
    ).fetchall()
    assert not any(typ == "trigger" for typ, *_ in schema)
    tabs = [t for typ, t, *_ in schema if typ == "table" and not t.startswith("sqlite_")]
    refs = {
        r[2].lower() for t in tabs for r in db.execute("PRAGMA foreign_key_list(" + ident(t) + ")")
    }
    leaves = [t for t in tabs if t.lower() not in refs]
    counts = {}
    for t in tabs:
        if t in leaves:
            fields = [r[1].lower() for r in db.execute("PRAGMA table_info(" + ident(t) + ")")]
            assert "rowid" not in fields
            db.execute("select rowid from " + ident(t) + " limit 0")
        counts[t] = db.execute("select count(*) from " + ident(t)).fetchone()[0]
    assert leaves
    return schema, leaves, counts, violations(db)


def copy_db(name, path, tmp, b, info):
    schema, leaves, counts, violations = info
    if b >= 0:
        shutil.copyfile(path, tmp)
        with closing(sq.connect(tmp)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("PRAGMA journal_mode=MEMORY")
            with db:
                for t in leaves:
                    prefix = f"rg20-v1|{name}|{t}|".encode()

                    def bucket(k, s=prefix):
                        return int.from_bytes(sha256(s + str(k).encode()).digest()[:8], "big") % 5

                    db.create_function("bucket", 1, bucket, deterministic=True)
                    db.execute("delete from " + ident(t) + " where bucket(rowid)=?", (b,))
        with closing(read(tmp)) as db:
            after = inspect(db)
        assert after[0] == schema and after[1] == leaves
        assert after[3] <= violations
        differences = {t: c - after[2][t] for t, c in counts.items()}
        assert all(v >= 0 and (t in leaves or v == 0) for t, v in differences.items())
    else:
        differences = {t: 0 for t in counts}
    return {
        "leaf_count": len(leaves),
        "leaf_rows": sum(counts[t] for t in leaves),
        "removed": [differences[t] for t in leaves],
        "fk_ok": int(violations is not None),
        "existing_fk": None if violations is None else len(violations),
    }


def make_copy(source, dest, family, index):
    """Use the original database stem as the published partition key."""
    if not __debug__:
        raise RuntimeError("Run Python without -O so the database checks are enabled")
    if not source.is_file() or not 0 <= index < PARTS or family not in (*FAMILIES, "deletion"):
        raise ValueError("Expected a database, a family and copy index 0 to 4")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    if family == "deletion":
        with closing(read(source)) as db:
            info = inspect(db)
        return copy_db(source.stem, source, dest, index, info)
    info = describe(source)
    shutil.copyfile(source, dest)
    with closing(sq.connect(dest, isolation_level=None, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("ATTACH ? AS src", (source.resolve().as_uri() + "?mode=ro&immutable=1",))
        counts = perturb(db, source.stem, family, index, info)
        return audit(db, family, info, counts)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("dest", type=Path)
    ap.add_argument("family", choices=("deletion", *FAMILIES))
    ap.add_argument("index", type=int, choices=range(PARTS))
    print(make_copy(**vars(ap.parse_args())))
