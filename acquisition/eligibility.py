"""Check Table 1 result classes and accuracy labels against the two corresponding source snapshots.

Execution is independent of model scores. A fresh mismatch is reported by qid and field.
"""

import argparse
import filecmp
import gzip
import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare import BIRD, PINS, check, stage_bird
from prepare_picker import frozen_clock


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


def query(c, stmt, limit, cap):
    start = time.monotonic()
    c.set_progress_handler(lambda: time.monotonic() - start > limit, 1000)
    try:
        cur = c.execute(stmt)
        if not cur.description:
            return "error", None, None
        cols = [d[0] for d in cur.description]
        rows = []
        for row in cur:
            if (cap is not None and len(rows) >= cap) or time.monotonic() - start > limit:
                return "cap", None, None
            rows.append(row)
        return "ok", cols, rows
    except sqlite3.Error as e:
        return ("cap" if "interrupt" in str(e) else "error"), None, None
    finally:
        c.set_progress_handler(None, 0)


def typed(v):
    if v is None:
        return ["n"]
    if isinstance(v, bytes):
        return ["b", v.hex()]
    if isinstance(v, str):
        return ["s", v]
    if isinstance(v, int):
        return ["i", v]
    if isinstance(v, float):
        return ["f", v.hex()]
    raise TypeError(type(v).__name__)


def dev_candidate(conn, sql, path):
    """Dev capture writes the complete ordered, typed result within 30 seconds."""
    deadline = time.monotonic() + 30
    conn.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
    try:
        cur = conn.execute(frozen_clock(sql))
        if not cur.description:
            raise ValueError("No result")
        h = hashlib.sha256()
        values = set()
        with path.open("wb") as f:

            def save(value):
                b = (json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n").encode()
                h.update(b)
                f.write(b)

            save(len(cur.description))
            for row in cur:
                if time.monotonic() > deadline:
                    raise TimeoutError()
                save([typed(v) for v in row])
                values.add(row)
        return h.hexdigest(), values
    except (sqlite3.Error, TimeoutError, ValueError):
        return None, None
    finally:
        conn.set_progress_handler(None, 0)


def capture(conn, texts, reference, mini, out):
    # The same 30-second clock applies to the two panels. Only the Mini-Dev
    # check has a row cap. Dev results can be substantially larger.
    cap = 200_000 if mini else None
    gold = None
    if reference is not None:
        state, _, ref = query(conn, reference, 30, cap)
        if state == "cap":
            state, _, ref = query(conn, reference, 120, cap)
        if state == "ok":
            gold = set(ref)
        del ref
    groups = []
    ex = []
    top = []
    with TemporaryDirectory(dir=out) as folder:
        directory = Path(folder)
        seen = {}
        for j, sql in enumerate(texts):
            if mini:
                state, columns, rows = query(conn, sql, 30, cap)
                if state == "ok":
                    key = (len(columns), hashlib.sha256(repr(rows).encode()).digest())
                    values = set(rows)
                else:
                    key, values = None, None
            else:
                key, values = dev_candidate(conn, sql, directory / str(j))
            if key is None:
                groups.append(None)
                top.append([j, 0, j])
                ex.append(None if gold is None else 0)
                continue
            first = seen.setdefault(key, j)
            if first != j and not mini:
                assert filecmp.cmp(directory / str(first), directory / str(j), shallow=False)
            groups.append(first)
            ex.append(None if gold is None else int(values == gold))
            top.append([j, 2 if values else 1, first])
            del values
    return groups, ex, top


def validate(source, out, panel, database, require_match):
    os.umask(0o077)
    mini = panel == "DPC"
    images = source / ("mini-db" if mini else "db")
    if mini:
        for key in ("annotations", "candidates"):
            check(source / (key + ".json"), PINS[key]["sha256"])
        dev = {r["question_id"]: r for r in json.loads((source / "annotations.json").read_bytes())}
        draws = json.loads((source / "candidates.json").read_bytes())
        for f, h in PINS["mini"]["images"].items():
            if not database or Path(f).stem == database:
                check(images / f, h)
    else:
        stage_bird(source)
        check(source / "preds.json", PINS["preds"])
        dev = json.loads((source / "dev.json").read_bytes())
        draws = {
            str(i): x["pred_sqls"]
            for i, x in enumerate(json.loads((source / "preds.json").read_bytes()))
        }
    with gzip.open(BIRD, "rt") as f:
        rows = [
            x
            for x in map(json.loads, f)
            if x["panel"] == panel and (not database or x["db"] == database)
        ]
    out.mkdir(parents=True, exist_ok=True)
    differences = []
    total = 0
    for db in sorted({x["db"] for x in rows}):
        with closing(open_db(images / (db + ".sqlite"))) as conn:
            for r in (x for x in rows if x["db"] == db):
                i = r["qid"]
                assert dev[i]["db_id"] == db and dev[i]["question_id"] == i
                texts = list(dict.fromkeys(draws[str(i)]))
                raw = [texts.index(s) for s in draws[str(i)]]
                assert raw == r["draw"]
                # The paper excludes 701 from EX on both panels, retaining its work.
                ref = None if i == 701 else dev[i]["SQL"]
                groups, ex, top = capture(conn, texts, ref, mini, out)
                obs = dict(qid=i, db=db, groups=groups, ex=ex)
                if not mini:
                    obs["grade"] = [top[j] for j in raw]
                fields = [k for k in obs if obs[k] != r[k]]
                if fields:
                    differences.append((i, fields))
                total += len(texts)
                (out / f"{panel}-{i:05}.json").write_text(json.dumps(obs) + "\n")
        print(db, "checked", flush=True)
    print(panel, sqlite3.sqlite_version, len(rows), "lists", total, "distinct candidates")
    print("Differences by question and field", differences)
    if differences:
        print("Fresh observations differ. No archived labels were changed.")
        if require_match:
            raise SystemExit("Strict label comparison failed. See acquisition/README.md.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("panel", choices=("DPC", "OmniSQL"))
    p.add_argument("--database", choices=sorted(PINS["images"]))
    p.add_argument(
        "--require-match",
        action="store_true",
        help="Exit with an error if any fresh label differs from the archive.",
    )
    validate(**vars(p.parse_args()))
