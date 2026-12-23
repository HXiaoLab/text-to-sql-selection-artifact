"""Private source-image checks, after selection. Compare row sets, preserving column positions."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from pipeline20 import INPUT, stamp
from prepare20 import ARCHIVE
from snapshot20 import answer, read, sha, write


def sealed(path):
    d = json.loads(path.read_bytes())
    assert d["signature"] == stamp(d["data"]) and d["data"]["protocol"] == "front21-v1"
    return d["data"]


def generation(path, d):
    v = sealed(path)
    assert stamp(v) == d["generation"]
    for k in ("key", "qid", "theta", "corpus", "db", "gen_ns", "exec_ns", "g"):
        assert v[k] == d[k]
    assert len(v["raw"]) == len(v["lengths"]) == len(v["capped"]) == 8
    assert v["gen_ns"] > 0 and v["exec_ns"] > 0 and v["theta"] in (3, 9)
    assert all(1 <= a <= 192 for a in v["lengths"])
    val = f"rg20-gen|{v['corpus']}|{v['qid']}|{v['theta']}|0"
    assert v["seed"] == int(sha256(val.encode()).hexdigest()[:8], 16)
    assert list(dict.fromkeys(v["raw"])) == list(range(len(v["choices"])))
    assert len({c["sql"] for c in v["choices"]}) == len(v["choices"])
    assert [i for i, x in enumerate(v["choices"]) if x["status"] == "ok"] == v["ids"]
    assert [v["ids"].index(i) for i in v["raw"] if i in v["ids"]] == d["draw"]
    labels = {}
    assert [labels.setdefault(v["choices"][i]["stamp"], j) for j, i in enumerate(v["ids"])] == v[
        "g"
    ]
    return v


def labels(root, bird, spider):
    assert sha(spider) == ARCHIVE
    with ZipFile(spider) as z:
        a = json.loads(z.read("spider_data/dev.json"))
    pins = json.loads((root / "acquisition/pins.json").read_text())
    assert sha(bird / "dev.json") == pins["full_dev"]["annotation_sha256"]
    b = json.loads((bird / "dev.json").read_bytes())
    return {
        (c, i): (t["db_id"], t[k])
        for c, qs, k in (("spider", a, "query"), ("bird", b, "SQL"))
        for i, t in enumerate(qs)
    }


def pair_labels(task):
    image, cache, q, db, ref, rows = task
    c, qid = q
    key = stamp(
        [
            c,
            qid,
            db,
            ref,
            [stamp(r) for r in rows],
            sha(Path(__file__)),
            sqlite3.sqlite_version,
        ]
    )
    f = cache / (c + "-" + str(qid) + "-" + key + ".json")
    if not f.exists():
        checked = {}
        with closing(read(image)) as conn:
            conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 8_000_000)
            conn.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 150)
            conn.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 20)
            conn.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 65536)
            ref_status, gold = answer(conn, ref, seconds=5)
            codes = []
            for r in rows:
                assert r["db"] == db and r["qid"] == qid and r["corpus"] == c
                per = []
                for i in r["ids"]:
                    pick = r["choices"][i]
                    k = pick["sql"]
                    if k not in checked:
                        state, tmp = answer(conn, k, seconds=5)
                        sig = tmp[0] if state == "ok" else None
                        ex = int(tmp[2] == gold[2]) if state == "ok" and gold is not None else None
                        checked[k] = (state, sig, ex)
                    state, sig, ex = checked[k]
                    if sig != pick["stamp"] and state == "ok":
                        state = "did_not_repeat"
                    if c == "bird" and qid == 701:
                        ex = None
                    per.append([state, ex if state == "ok" else None])
                codes.append(dict(reference=ref_status, ex=per))
        write(f, dict(key=key, codes=codes))
    d = json.loads(f.read_bytes())
    assert d["key"] == key and len(d["codes"]) == len(rows)
    return d["codes"]


def main(original, spider, images, records, work, partial):
    root = Path(__file__).resolve().parents[1]
    cache = work / "reference"
    cache.mkdir(exist_ok=True, parents=True)
    assert sha(images / "input.json") == INPUT
    spec = json.loads((images / "input.json").read_bytes())
    assert all(sha(images / name) == sig for name, sig in spec["images"].items())
    refs = labels(root, original, spider)
    tasks = defaultdict(dict)
    for f in sorted((records / "fresh").glob("*.json")):
        selected = sealed(f)
        fresh = generation(records / "gen" / f.name, selected)
        tag = (fresh["corpus"], fresh["qid"])
        assert fresh["db"] == refs[tag][0]
        tasks[tag][fresh["theta"]] = fresh
    todo = []
    for tag, pair in tasks.items():
        if len(pair) != 2:
            continue
        db, sql = refs[tag]
        image = images / tag[0] / (db + ".sqlite")
        todo.append((image, cache, tag, db, sql, [pair[3], pair[9]]))
    if not partial:
        assert len(todo) == len(refs) == 2568
    stats = Counter()
    ready = {}
    with ProcessPoolExecutor(max_workers=3) as pool:
        for task, result in zip(todo, pool.map(pair_labels, todo, chunksize=2), strict=True):
            for r, m in zip(task[-1], result, strict=True):
                assert len(r["ids"]) == len(m["ex"])
                assert r["key"] not in ready
                a = [v for status, v in m["ex"]]
                if all(v is not None for v in a):
                    assert len(set(zip(r["g"], a))) == len(set(r["g"]))
                stats[
                    (
                        r["corpus"],
                        r["theta"],
                        m["reference"],
                        bool(r["g"]),
                        all(v is not None for v in a),
                    )
                ] += 1
                ready[r["key"]] = dict(
                    generation=stamp(r),
                    reference=m["reference"],
                    labels=a,
                    states=[s for s, v in m["ex"]],
                )
            if len(ready) % 500 == 0:
                print("labeled", len(ready), flush=True)
    write(work / "labels.json", ready)
    print("checked", len(ready), stats)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for f in ("original", "spider", "images", "records", "work"):
        ap.add_argument(f, type=Path)
    ap.add_argument("--partial", action="store_true")
    main(**vars(ap.parse_args()))
