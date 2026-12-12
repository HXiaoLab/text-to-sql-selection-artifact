"""Read-only CPU check of both snapshots from the pinned public releases."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import struct
import sys

SOURCE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(SOURCE / "rebuild"), str(SOURCE / "lever")]
from build import IMAGES, PINS, check, sha
from execute import unordered_limit
from read_sqlite import open_db, query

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


def verify(work, panel, tape):
    source = work / "source"
    for name in ("annotations", "candidates"):
        check(source / (name + ".json"), PINS[name]["sha256"])
    draws = json.loads((source / "candidates.json").read_bytes())
    questions = {q["question_id"]: q for q in json.loads((source / "annotations.json").read_bytes())}
    assert len(draws) == len(questions) == 500
    print("Checking pinned releases with SQLite", sqlite3.sqlite_version, flush=True)
    for db, ids in panel.items():
        filename = db + ".sqlite"
        a, b = source / "db" / filename, source / "mini-db" / filename
        check(a, IMAGES["images"][db]["sha256"])
        check(b, PINS["transfer"]["images"][filename])
        with closing(open_db(a)) as full, closing(open_db(b)) as mini:
            full.text_factory = SQLText
            for qid, item in ids.items():
                question = questions[qid]
                assert question["db_id"] == db
                texts = draws[str(qid)]
                assert [sha(t.encode()) for t in texts] == [s["sha"] for s in item["slots"]]
                status, _, gold = query(mini, question["SQL"], 30)
                if status == "cap":
                    status, _, gold = query(mini, question["SQL"], 120)
                assert status == item["gold_status"] == "ok", (qid, "gold", status)
                target = set(gold)
                for i, sql in enumerate(dict.fromkeys(texts)):
                    slot = item["slots"][texts.index(sql)]
                    result = full_result(full, sql)
                    assert result == tape[str(qid)][slot["sha"]], (qid, i, "full", result["status"])
                    status, columns, rows = query(mini, sql, 30)
                    assert status == slot["status"], (qid, i, "mini", status)
                    if status == "ok":
                        assert sha(repr((len(columns), rows)).encode()) == slot["ord"], (qid, i, "mini rows")
                    assert int(status == "ok" and set(rows) == target) == slot["ex"], (qid, i, "EX")
        print(db, len(ids), "lists verified", flush=True)
