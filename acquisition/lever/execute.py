import hashlib
import json
import re
import sqlite3
import time
from collections import Counter


def packed(x):
    return json.dumps(x, separators=(",", ":"), sort_keys=True)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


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


def collect(sql, conn, seconds=2):
    start = time.monotonic()
    conn.set_progress_handler(lambda: time.monotonic() - start > seconds, 1000)
    try:
        cur = conn.execute(sql)
        if cur.description is None:
            return {"status": "error"}
        arity = len(cur.description)
        rows = []
        for row in cur:
            if len(rows) >= 200000 or time.monotonic() - start > seconds:
                return {"status": "cap"}
            rows.append(repr(row))
        return {
            "status": "ok",
            "nrows": len(rows),
            "arity": arity,
            "ord": digest(packed([arity, rows])),
            "bag": digest(packed([arity, sorted(Counter(rows).items())])),
        }
    except sqlite3.Error as e:
        return {"status": "wall" if "interrupt" in str(e) else "error"}
    finally:
        conn.set_progress_handler(None, 0)
