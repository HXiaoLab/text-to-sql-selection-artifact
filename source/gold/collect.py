"""Independently check the per-candidate EX labels for voting and GradeSQL."""
import argparse
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "a100/quality/data"
sys.path.insert(0, str(ROOT / "source/flash"))
from raw_capture import connection, materialize


def check(path, digest):
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError(f"Unexpected input {path.name}")


def fmt(sql):
    sql = re.sub(r"/\*.*?\*/", "", sql.strip(), flags=re.S)
    sql = re.sub(r"--.*$", "", sql, flags=re.M)
    return sql.replace("\n", " ").replace("\t", " ").strip() or "Error SQL"


def read(db, sql, seconds, *, streaming=False, extended=False):
    # The original BIRD collector used a dedicated read-only connection per query.
    with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as con:
        con.execute("PRAGMA query_only=ON")
        if extended:
            con.execute("PRAGMA cache_size=-262144")
        deadline = time.monotonic() + seconds
        con.set_progress_handler(lambda: int(time.monotonic() >= deadline), 100000 if extended else 1000)
        try:
            cursor = con.execute(sql)
            if cursor.description is None:
                return "no_result", None
            if not streaming:
                rows = cursor.fetchmany(200001)
                return ("cap", None) if len(rows) > 200000 else ("ok", set(rows))
            rows = set()
            while chunk := cursor.fetchmany(4096):
                t = time.monotonic()
                rows.update(chunk)
                deadline += time.monotonic() - t
            return "ok", rows
        except (ValueError, sqlite3.Error) as e:
            return ("timeout" if "interrupt" in str(e) else "error"), None


def hash_list(sqls):
    return [hashlib.sha256(s.encode()).hexdigest() for s in sqls]


def bird(src, slots, ids, extended):
    meta = json.loads((ROOT / "source/bird/inputs/sources.json").read_bytes())
    for file in ("dev.json", "preds.json"):
        check(src / file, meta["files"][file])
    dev, pred = [json.loads((src / name).read_bytes()) for name in ("dev.json", "preds.json")]
    with gzip.open(DATA/"vote-ex.jsonl.gz") as stream:
        vote = {x["q"]: x["ex"] for x in map(json.loads, stream)}
    assert len(slots) == len(vote) == len(dev) == len(pred) == 1534
    verified = set()
    for i in sorted(ids if ids is not None else slots):
        row = dev[i]
        assert i == row["question_id"]
        db = row["db_id"]
        path = src / "db" / (db + ".sqlite")
        if db not in verified:
            check(path, meta['images'][db]['sha256'])
            verified.add(db)
        raw = pred[i]["pred_sqls"]
        assert hash_list(raw) == slots[i]["hashes"]
        gold = row["SQL"]
        if extended:
            assert i == 701
            extra = json.loads((DATA/"provenance.json").read_bytes())["extended_gold"]
            assert hash_list([gold])[0] == extra["gold_sha"]
            status, ref = read(path, gold, 1000, extended=True)
            assert status == "ok"
            # Independent check of the exceptional gold result.
            with closing(connection(path)) as conn:
                users = list(conn.execute("select Id, Reputation from users"))
                top = max(r for _, r in users if r is not None)
                leaders = {k for k, r in users if r == top}
                posts = [s for k, s in conn.execute("select OwnerUserId,Score from posts") if k in leaders]
                assert ref == {(sum(s is not None and s > 50 for s in posts)*100./len(posts),)}
        else:
            status, ref = read(path, gold, 120)
        big = status == "cap"
        if big:
            status, ref = read(path, gold, 120, streaming=True)
        cache = {}
        for kind, draws in (("raw", raw), ("form", list(map(fmt, raw)))):
            for sql in dict.fromkeys(draws):
                if sql in cache:
                    continue
                st, got = read(path, sql, 10, streaming=big)
                if st == "cap":
                    st, got = read(path, sql, 10, streaming=True)
                cache[sql] = None if ref is None else int(st == "ok" and got == ref)
            expected = slots[i]["ex"] if kind == "raw" else vote[i]
            if extended:
                assert hash_list(draws) == [x["sha"] for x in extra[kind]]
                expected = [x["ex"] for x in extra[kind]]
            yield dict(q=i, mode=kind, gold=status, ex=[cache[t] for t in draws], archived=expected)


def spider(src, slots, ids, yale):
    pins = json.loads((ROOT/"source/omni/inputs.json").read_bytes())
    check(src/"omni7.jsonl", pins["projections"]["7"])
    check(yale, pins["yale_sha256"])
    with ZipFile(yale) as z:
        dev = json.loads(z.read("spider_data/test.json"))
    with (src/"omni7.jsonl").open() as stream:
        candidates = list(map(json.loads, stream))
    images = {x["family"]: x["sha256"] for x in json.loads(
        (ROOT/"source/gradesql/evidence/source.json").read_bytes())}
    assert len(slots) == 120
    verified = set()
    for i in sorted(ids if ids is not None else slots):
        row = candidates[i]
        assert row["id"] == i and row["db"] == dev[i]["db_id"] and row["q"] == dev[i]["question"]
        db = row["db"]
        path = src / "db" / (db + ".sqlite")
        if db not in verified:
            check(path, images[db])
            verified.add(db)
        sqls = row["samples"]
        assert hash_list(sqls) == slots[i]["hashes"]
        with closing(connection(path)) as conn:
            status, _, gold = materialize(conn, dev[i]["query"])
            cache = {}
            for sql in dict.fromkeys(sqls):
                st, _, rows = materialize(conn, sql)
                cache[sql] = None if gold is None else int(st == "ok" and set(gold) == set(rows))
        yield dict(q=i, mode="raw", gold=status, ex=[cache[t] for t in sqls], archived=slots[i]["ex"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=["bird", "spider", "extended"])
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--yale", type=Path, help="Original Spider archive for the Spider panel")
    p.add_argument("--ids", nargs="+", type=int, help="Optional subset of zero-based question IDs")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if not __debug__ or sys.version_info < (3, 11):
        p.error("Use Python 3.11+ with assertions enabled")
    if a.panel == "extended" and a.ids:
        p.error("The extended check only uses question 701")
    panel = "grade_spider" if a.panel == "spider" else "grade_bird"
    with gzip.open(DATA/"slot-ex.jsonl.gz") as stream:
        slots = {r["q"]:r for r in map(json.loads, stream) if r["panel"] == panel}
    if a.ids and (len(set(a.ids)) != len(a.ids) or any(i not in slots for i in a.ids)):
        p.error("Duplicate or out-of-sample question ID")
    if a.panel == "spider":
        rows = spider(a.source, slots, a.ids, a.yale or a.source/"spider_data.zip")
    else:
        ext = a.panel == "extended"
        rows = bird(a.source, slots, [701] if ext else a.ids, ext)
    n = differences = 0
    with a.output.open("x", encoding="utf8") as out:
        for row in rows:
            n += 1
            differences += int(row["ex"] != row["archived"])
            print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
            if n % 100 == 0:
                print(n, "question and format combinations checked", flush=True)
    print("SQLite", sqlite3.sqlite_version, "records", n, "EX vectors changed", differences)
    if differences:
        raise SystemExit("Differences retained. Inspect the numerical output and timeout statuses.")


if __name__ == "__main__":
    main()
