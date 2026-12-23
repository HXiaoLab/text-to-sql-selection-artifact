"""Execute registered pairs on benchmark copies. Private files go under --work only."""

import json
import os
import re
import sqlite3 as sq
import struct
import time
from hashlib import sha256

CLOCK = re.compile(r"'now'|\bcurrent_(?:timestamp|date)\b", re.IGNORECASE)
LIMITED = re.compile(r"\b(?:LIMIT|OFFSET)\b", re.IGNORECASE)
AS_OF = "2026-12-11 06:09:00"


def sha(p):
    s = sha256()
    with p.open("rb") as f:
        while b := f.read(2**20):
            s.update(b)
    return s.hexdigest()


def write(path, obj):
    tmp = path.with_suffix(".pending")
    with tmp.open("w") as f:
        json.dump(obj, f, sort_keys=True, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def fixed(sql):
    return CLOCK.sub(lambda m: repr(AS_OF[:10] if m[0].lower() == "current_date" else AS_OF), sql)


def read(path):
    db = sq.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True, cached_statements=0)
    db.text_factory = lambda b: b.decode("utf-8", "replace")
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    return db


ALLOWED = {sq.SQLITE_SELECT, sq.SQLITE_READ, sq.SQLITE_FUNCTION, sq.SQLITE_RECURSIVE}


def permit(action, a, b, *_):
    if action not in ALLOWED or (
        action == sq.SQLITE_FUNCTION
        and str(b).lower()
        in {
            "load_extension",
            "readfile",
            "writefile",
            "shell",
            "fts3_tokenizer",
            "edit",
            "eval",
        }
    ):
        return sq.SQLITE_DENY
    return sq.SQLITE_OK


def answer(db, sql, seconds=45, row_cap=200000):
    deadline = time.monotonic() + seconds
    db.set_authorizer(permit)
    db.set_progress_handler(lambda: time.monotonic() > deadline, 10000)
    try:
        cur = db.execute(fixed(sql))
        assert cur.description
        width = struct.pack(">I", len(cur.description))
        ordered = sha256(width)
        bag = []
        ex = set()
        for i, row in enumerate(cur):
            if i >= row_cap:
                return "row_cap", None
            if time.monotonic() > deadline:
                return "timeout", None
            line = repr(tuple((type(x).__name__, x) for x in row)).encode() + b"\n"
            ordered.update(line)
            bag.append(sha256(line).digest())
            ex.add(row)
        return "ok", (
            ordered.hexdigest(),
            sha256(width + b"".join(sorted(bag))).hexdigest(),
            frozenset(ex),
        )
    except (sq.Error, ValueError, OverflowError) as exc:
        if time.monotonic() >= deadline:
            return "timeout", None
        return getattr(exc, "sqlite_errorname", type(exc).__name__), None
    finally:
        db.set_progress_handler(None, 0)
        db.set_authorizer(None)


def ident(t):
    return '"' + t.replace('"', '""') + '"'


def observe(db, q, commands):
    clusters = [{}, {}, {}]
    rows = {}
    gold = ""
    for k, sql in sorted(commands.items()):
        state, a = answer(db, sql)
        labels = (
            [d.setdefault(v, len(d)) for d, v in zip(clusters, a, strict=True)] if a else [""] * 3
        )
        if k == -1 and a:
            gold = a[0]
        rows[str(k)] = [int(LIMITED.search(sql) is not None), state, *labels]
    return [gold, rows]
