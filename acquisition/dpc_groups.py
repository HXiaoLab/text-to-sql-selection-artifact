"""Optional audit of the 368 DPC Dev groupings. No inference or gold SQL.

The read-only execution, LIMIT screen and digest routines below come from
source/rebuild/read_sqlite.py, source/lever/execute.py and
source/snapshots/rebuild.py of this artifact at 0916ef494816.
"""

import argparse
import gzip
import hashlib
import json
import re
import sqlite3
import struct
import time
from contextlib import closing
from pathlib import Path

from prepare import check, PINS, HERE


def open_db(path):
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.text_factory = lambda b: b.decode("utf-8", "replace")
    safe = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_RECURSIVE,
    }
    conn.set_authorizer(
        lambda action, a, b, db, t: (
            sqlite3.SQLITE_OK
            if action in safe
            and not (
                action == sqlite3.SQLITE_FUNCTION
                and str(b).lower() in {"load_extension", "readfile", "writefile"}
            )
            else sqlite3.SQLITE_DENY
        )
    )
    return conn


def query(c, stmt, limit):
    start = time.monotonic()
    c.set_progress_handler(lambda: time.monotonic() - start > limit, 1000)
    try:
        cur = c.execute(stmt)
        if not cur.description:
            return "error", None, None
        cols = [d[0] for d in cur.description]
        rows = []
        for row in cur:
            if len(rows) >= 200000 or time.monotonic() - start > limit:
                return "cap", None, None
            rows.append(row)
        return "ok", cols, rows
    except sqlite3.Error as e:
        return ("cap" if "interrupt" in str(e) else "error"), None, None
    finally:
        c.set_progress_handler(None, 0)


LEX = re.compile(
    r"""--[^\n]*|/\*.*?\*/|'(?:''|[^'])*'|"(?:""|[^"])*"|`[^`]*`|\[[^\]]*\]|[a-z_][a-z_0-9]*|[()]""",
    re.I | re.S,
)


def unordered_limit(sql):
    frames = [False]
    prior = ""
    for match in LEX.finditer(sql):
        word = match.group().upper()
        if word.startswith(("--", "/*")):
            continue
        if word == "(":
            frames.append(False)
        elif word == ")" and len(frames) > 1:
            frames.pop()
        elif word in ("SELECT", "VALUES", "UNION", "EXCEPT", "INTERSECT"):
            frames[-1] = False
        elif word == "BY" and prior == "ORDER":
            frames[-1] = True
        elif word == "LIMIT" and not frames[-1]:
            return True
        prior = word
    return False


# Historical lexical prefilter. A match skips execution, even for a false positive.
VOLATILE = re.compile(
    r"""\b(?:current_(?:date|time|timestamp)|random(?:blob)?|changes|total_changes|last_insert_rowid)\b"""
    r"""|['"](?:now|localtime|utc)['"]|\b(?:datetime|date|time|julianday|unixepoch|timediff)\s*\(\s*\)""",
    re.I,
)


class SQLText(bytes):
    """SQLite TEXT with original bytes, distinct from BLOB."""


def encode(value):
    if value is None:
        return 0, b""
    if isinstance(value, int):
        return 1, struct.pack(">q", value)
    if isinstance(value, float):
        return 2, struct.pack(">d", value)
    if isinstance(value, SQLText):
        return 3, value
    if isinstance(value, bytes):
        return 4, value
    raise TypeError(type(value))


def full_result(db, sql):
    if VOLATILE.search(sql):
        return dict(status="volatile")
    if unordered_limit(sql):
        return dict(status="unordered_limit")
    status, columns, rows = query(db, sql, 2)
    if status != "ok":
        return dict(status=status)
    digest = hashlib.sha256(struct.pack(">I", len(columns)))
    for row in rows:
        for value in row:
            kind, raw = encode(value)
            digest.update(struct.pack(">BI", kind, len(raw)))
            digest.update(raw)
    return dict(status="ok", arity=len(columns), rows=len(rows), ordered=digest.hexdigest())


def compare(z, obs):
    keys = [
        (x["arity"], x["rows"], x["ordered"]) if x["status"] == "ok" else ("sql", j)
        for j, x in enumerate(obs)
    ]
    return [x["status"] for x in obs] == z["status"] and [keys.index(k) for k in keys] == z[
        "groups"
    ]


def main(source, execute):
    if not __debug__:
        raise RuntimeError("Run without -O")
    check(source / "candidates.json", PINS["candidates"]["sha256"])
    draws = json.loads((source / "candidates.json").read_bytes())
    with gzip.open(HERE.parent / "data/lists.jsonl.gz", "rt", encoding="utf-8") as f:
        panel = [z for z in map(json.loads, f) if z["panel"] == "dpc" and not z["old"]]
    assert len(panel) == 368
    tasks = {}
    for name, pin in sorted(PINS["images"].items()):
        image = source / "db" / (name + ".sqlite")
        check(image, pin["sha256"])
        tasks[image] = []
        for row in sorted((z for z in panel if z["db"] == name), key=lambda z: z["qid"]):
            raw = draws[str(row["qid"])]
            unique = list(dict.fromkeys(raw))
            assert [unique.index(sql) for sql in raw] == row["draws"]
            assert [hashlib.sha256(sql.encode()).hexdigest() for sql in unique] == row["hashes"]
            tasks[image].append((row, unique))
    assert sum(map(len, tasks.values())) == 368
    assert sum(len(sqls) for pairs in tasks.values() for _, sqls in pairs) == 1646
    print("Checked 11 images and 1,646 candidates on 368 DPC lists.")
    if not execute:
        print("Input check only. No SQL executed.")
        return
    mismatches = []
    for image, pairs in tasks.items():
        with closing(open_db(image)) as db:
            db.text_factory = SQLText
            for row, sqls in pairs:
                if not compare(row, [full_result(db, sql) for sql in sqls]):
                    mismatches.append(row["qid"])
    if mismatches:
        raise SystemExit("Dev status or group differs on questions " + str(mismatches))
    print("All statuses and group assignments matched.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument(
        "--execute", action="store_true", help="Run pinned candidates on read-only Dev images"
    )
    opt = parser.parse_args()
    main(opt.source, opt.execute)
