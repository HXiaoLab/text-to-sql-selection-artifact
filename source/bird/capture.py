"""Capture labels on the pinned images. Run in a private worker directory."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
import gzip
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'omni'))
import observe as spider


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    # Exact producer of the legacy 600-arrival set, bag and sequence hashes.
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return ["nonfinite", str(value)]
        return ["number", *value.as_integer_ratio()]
    if isinstance(value, bytes):
        return ["blob", value.hex()]
    return value


def packed(row):
    return json.dumps([canonical(v) for v in row], ensure_ascii=False,
                      separators=(",", ":")).encode()


def hash_rows(enc):
    return sha(b"\n".join(enc))


def execute(db, sql, bounded):
    start = time.monotonic()
    ticks = 0

    def progress():
        nonlocal ticks
        ticks += 1000
        return (bounded and ticks >= 20_000_000) or time.monotonic() - start > 10

    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.set_progress_handler(progress, 1000)
        try:
            cur = conn.execute(sql)
            rows = cur.fetchmany(100001) if bounded else cur.fetchall()
            if bounded and len(rows) > 100000:
                return {"status":"cap"}
            width = len(cur.description or ())
        except (ValueError, sqlite3.Error) as error:
            return {"status":"limit" if "interrupt" in str(error) else "error"}
    enc = [packed(r) for r in rows]
    return dict(status="ok", width=width, rows=len(rows), native_rows=len(set(enc)),
                native=hash_rows(sorted(set(enc))), bag=hash_rows(sorted(enc)), seq=hash_rows(enc))


def reusable(draws, older, timed):
    """Only reuse complete, sub-cap records with provable width and set cardinality."""
    if not older:
        return {}
    counts = {r["bag"]:r["count"] for r in older if r["status"] == "ok"}
    rows = {}
    for s, prior in zip(draws, older, strict=True):
        if s in rows or prior["status"] != "ok":
            continue
        timing = timed[sha(s.encode())]
        if (timing["error"] is not None or timing["seconds"] >= 10 or prior["vm_floor"] >= 20_000_000
                or timing["rows"] != prior["count"] or prior["count"] > 100000
                or spider.CLOCK.search(s) or spider.risky_limit(s)):
            continue
        width = spider.static(s)[0]
        n = counts.get(prior["set"])
        if not width or n is None:
            continue
        rows[s] = dict(status="ok", width=width, rows=prior["count"], native_rows=n,
                       native=prior["set"], bag=prior["bag"], seq=prior["ordered"])
    return rows


def capture(job):
    q, family, draws, old, timings = job
    dest = Path("observations", str(q)+".json")
    if dest.exists():
        return
    texts = list(dict.fromkeys(draws))
    slots = [texts.index(s) for s in draws]
    db = Path("db", family+".sqlite")
    known = reusable(draws, old, timings)
    saved = len(known)
    capped = {}
    physical = Counter()
    def get(sql):
        if sql not in known:
            known[sql] = execute(db, sql, True)
            physical["bounded"] += 1
        return known[sql]
    def uncapped(sql, result):
        if result["status"] not in ("cap", "limit"):
            return result
        if sql not in capped:
            capped[sql] = execute(db, sql, False)
            physical["native_rechecks"] += 1
        return capped[sql]

    forms = [spider.fmt(s) for s in texts]
    ordered = any(spider.ORDER.search(s) for s in texts)
    clock = any(spider.CLOCK.search(s) for s in texts)
    risk = any(spider.risky_limit(s) for s in texts)
    groups = {}
    def label(kind, value):
        table = groups.setdefault(kind, {})
        return table.setdefault(value, len(table))
    def outcome(c, f):
        success = c["status"] == "ok"
        ret_ok = f["status"] == "ok"
        return dict(native=label("set", c["native"]) if success else -1,
                    full=label("full", (f["width"], f["seq" if ordered else "bag"])) if ret_ok else -1,
                    seq=label("seq",(f["width"],f["seq"])) if ret_ok else -1,
                    status=c["status"], fstatus=f["status"], width=c.get("width",0),
                    rows=c.get("rows",0), native_rows=c.get("native_rows",0))
    items = []
    revised = []
    for i, (s, f) in enumerate(zip(texts, forms, strict=True)):
        raw = get(s)
        form = get(f)
        native = uncapped(s, raw)
        tok = spider.lex(s)
        space = spider.spaced(s)
        safe = s == f or (tok is not None and tok == spider.lex(f)) or (space is not None and space == spider.spaced(f))
        if safe and raw["status"]=="ok" and form["status"]=="ok" and not clock:
            assert raw == form, (q, i, "raw/form")
        shape = list(spider.static(s))
        for v in (raw, native):
            if v["status"] != "ok":
                continue
            if shape[0] and shape[0] != v["width"]:
                revised.append([i,"width"]); shape[0]=0
            if shape[1] and v["rows"] > 1:
                revised.append([i,"at_most_one"]);shape[1]=False
            if shape[2] and v["rows"] != v["native_rows"]:
                revised.append([i,"distinct"]);shape[2]=False
        share = not clock and not risk and tok is not None
        primary = outcome(raw,form)
        primary.update(form=label("form",f), lexical=label("lex",("lex",tok) if share and safe else ("raw",s)),safe=safe)
        source = outcome(native,native)
        source.update(form=i, lexical=label("nativelex",("lex",tok) if share else ("raw",s)),safe=True)
        items.append(dict(spider=primary, bird=source, shape=shape))
    rec = dict(id=q, db=family, slots=slots, ordered=bool(ordered), clock=bool(clock), unordered_limit=risk,
               u=items, cached=saved, physical=dict(physical), shape_revisions=revised,
               raw_hashes=[sha(s.encode()) for s in texts], form_hashes=[sha(f.encode()) for f in forms])
    temp = dest.with_suffix(".tmp")
    temp.write_text(json.dumps(rec,separators=(",",":")))
    temp.replace(dest)


def jsonl(path):
    return [json.loads(l) for l in Path(path).read_bytes().splitlines()]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    lock = json.loads(Path("sources.json").read_bytes())
    for db, pins in lock["images"].items():
        with Path("db", db+".sqlite").open("rb") as f:
            assert hashlib.file_digest(f,"sha256").hexdigest() == pins["sha256"]
    def read(path, expected):
        data = Path(path).read_bytes()
        assert sha(data) == expected
        return data
    source = json.loads(read("preds.json", lock["files"]["preds.json"]))
    roster = [json.loads(l) for l in read("roster.jsonl", "02b42c925f8e907e136e5bb3e116b893e5a817e7ed2d2f4f70c39f954bfbdf98").splitlines()]
    grade = json.loads(gzip.decompress(Path("capture.json.gz").read_bytes()))
    assert sha(gzip.decompress(Path("capture.json.gz").read_bytes())) == "3fc6235ea6d6a4f76ada1efc67b47b0d7c3a18e341a8b0644b2acbd114ccb9f2"
    old = {r["id"]:r for r in jsonl("cache.jsonl")}
    old_roster = {r["id"]:r for r in jsonl("arrivals.jsonl")}
    assert len(old) == len(old_roster) == 600
    jobs = []
    for q,(s,r,g) in enumerate(zip(source, roster, grade, strict=True)):
        draws = s["pred_sqls"]
        hashes = [sha(x.encode()) for x in draws]
        assert len(hashes)==8 and hashes==r["slots_sha256"] and r["q"]==q==g["q"]
        assert r["family"]==g["family"]
        if q in old:
            assert old[q]["db"]==r["family"] and old_roster[q]["slots"]==hashes
        timings = {v["sql_hash"]:v for v in g["executions"]}
        jobs.append((q,r["family"],draws,old[q]["slots"] if q in old else [],timings))
    assert len(jobs)==1534
    Path("observations").mkdir(exist_ok=True)
    with ProcessPoolExecutor(a.workers) as pool:
        for i,_ in enumerate(pool.map(capture,jobs,chunksize=1),1):
            if i%50==0:
                print(i,flush=True)
    # Join the separate author comparator only after all candidate-only measurements finish.
    author = json.loads(read("publisher.json","289cf9c9abba5cd68f4515813eef6c392013d53c136aab2d134ecb2a163155ae"))
    assert len(author)==len(jobs)
    with Path("tape.jsonl.gz").open("wb") as raw,gzip.GzipFile(fileobj=raw,filename="",mode="wb",mtime=0) as out:
        for q,pub in enumerate(author):
            rec = json.loads(Path("observations",str(q)+".json").read_bytes())
            rec["publisher_raw"]=sha(pub.encode())
            rec["publisher_form"]=sha(spider.fmt(pub).encode())
            out.write((json.dumps(rec,separators=(",",":"),sort_keys=True)+"\n").encode())
    print("DONE", sqlite3.sqlite_version, flush=True)

if __name__=="__main__":
    main()
