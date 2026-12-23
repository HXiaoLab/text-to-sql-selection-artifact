"""Execute the Section 6 Spider substitutions and check the reference cutoff."""

import argparse
import gzip
import json
import os
import re
import time
from collections import defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import ZipFile

from bird_reuse import ROOT, published, write_rows
from pipeline20 import stamp
from prepare20 import ARCHIVE
from snapshot20 import observe, permit, read, sha

HERE = Path(__file__).resolve().parent
TESTS = json.loads((HERE / "test_images.json").read_text())
PINS = json.loads((HERE / "lever/source-manifest.json").read_text())
URL = "https://drive.usercontent.google.com/download?id={}&export=download&confirm=t"


def fetch(url):
    for wait in (2, 5, 10):
        try:
            with urlopen(url, timeout=90) as src:
                result = src.read()
        except HTTPError as e:
            if e.code < 500:
                raise
        except (TimeoutError, ConnectionError):
            pass
        else:
            if b"quota exceeded" in result[:4096].lower():
                raise RuntimeError("Source quota exhausted")
            return result
        time.sleep(wait)
    raise RuntimeError("Download unavailable")


def task(params):
    q, theta, commands, images = params
    labels = []
    reference = None
    for key, p in images:
        with closing(read(p)) as db:
            y, m = observe(db, q, commands)
        if key == "original":
            reference = y
        for j, (limited, state, typ, bag, ex) in m.items():
            labels.append(
                dict(
                    qid=q,
                    theta=theta,
                    image=key,
                    id=j,
                    limited=limited,
                    state=state,
                    typed=typ,
                    bag=bag,
                    ex=ex,
                    ref_change=int(reference != y) if j == "-1" and reference and y else "",
                )
            )
    return labels


def tie_at_limit(sql, path):
    """Return "" without a final LIMIT, else whether the next row has the same sort key."""
    text = sql.strip().rstrip(";").strip()
    cut = re.search(r"\blimit\s+(\d+)$", text, re.I)
    if not cut:
        return ""
    k, body = int(cut[1]), text[: cut.start()].strip()
    order = re.split(r"\border\s+by\b", body, flags=re.I)
    assert len(order) == 2, sql
    keys = [
        re.sub(r"\b(asc|desc)\b", "", x, flags=re.I).strip()
        for x in re.split(r",(?![^()]*\))", order[1])
    ]
    query = re.sub(
        r"^select\s+(distinct\s+)?",
        lambda m: "select " + (m[1] or "") + "".join(f"({x})," for x in keys),
        body,
        count=1,
        flags=re.I,
    )
    with closing(read(path)) as db:
        db.set_authorizer(permit)
        rows = db.execute(query).fetchall()
    n = len(keys)
    return int(len(rows) > k and rows[k - 1][:n] == rows[k][:n])


def stage(cache, selected, download):
    cache.mkdir(parents=True, exist_ok=True)
    for name in sorted(selected):
        assert re.fullmatch(r"[\w]+-\d+_\d+_ts.sqlite", name)
        pin = TESTS[name]
        path = cache / name
        if download and not path.exists():
            raw = fetch(URL.format(pin["file"]))
            assert sha256(raw).hexdigest() == pin["sha256"]
            path.write_bytes(raw)
        if not path.exists() or sha(path) != pin["sha256"]:
            raise ValueError(f"Supply verified Spider test image {name} in {cache}")
    print("Verified", len(selected), "test images", flush=True)


def lever_lookup(archive, dev):
    def key(q):
        return q["db_id"], q["question"], q["query"]

    ids = {key(x): j for j, x in enumerate(dev)}
    assert len(ids) == 1034 and sha(archive) == PINS["files"]["lever.zip"]
    with ZipFile(archive) as z:
        raw = z.read("spider/spider_codex_verification_dev.jsonl")
    assert sha256(raw).hexdigest() == PINS["member"]
    lookup = {}
    for q in map(json.loads, raw.splitlines()):
        j = ids[key(q["metadata"])]
        assert j not in lookup
        lookup[j] = [p["code"] for p in q["generated_programs"]]
    assert len(lookup) == 1032
    return lookup


def spider_lists(directory, dev):
    # Match only the two statements selected in the new run. Their indices can
    # differ from the original run even at the same temperature and seed.
    from replay.selection import copeland, points

    paths = list(directory.glob("spider-*-08.json"))
    assert len(paths) == 2068
    fit = None
    for path in sorted(paths):
        raw = json.loads(path.read_bytes())
        if fit is None:
            fit = raw["identity"]
        r = raw["data"]
        assert raw["sha"] == stamp(r) and raw["identity"] == fit
        q, t = r["qid"], r["theta"]
        assert t in (3, 9) and r["db"] == dev[q]["db_id"] and r["corpus"] == "spider"
        assert path.name == f"spider-{q:04}-{t}-08.json" and len(r["raw"]) == 8
        if not r["g"]:
            continue
        a, b, _, _ = copeland(r["g"], points(len(r["g"]), r["points"]))
        if a != b:
            i, j = r["ids"][a], r["ids"][b]
            yield q, t, {k: r["choices"][k]["sql"] for k in (i, j)}


def main(opt):
    assert sha(opt.spider) == ARCHIVE
    with ZipFile(opt.spider) as z:
        dev = json.loads(z.read("spider_data/dev.json"))
    for name, sig in PINS["db_images"].items():
        assert sha(opt.images / "spider" / (name + ".sqlite")) == sig
    opt.out.mkdir(parents=True, exist_ok=True)
    if opt.lever:
        lookup = lever_lookup(opt.lever, dev)
        slots = defaultdict(set)
        names = defaultdict(set)
        for r in published("reuse/lever_tests.csv.gz"):
            q = int(r["qid"])
            if int(r["id"]) >= 0:
                slots[q].add(int(r["id"]))
            if r["image"] != "original":
                names[q].add(r["image"])
        rows = [(q, 0, {j: lookup[q][j] for j in indices}) for q, indices in sorted(slots.items())]
        prefix = "lever"
    else:
        # Shared images are schema-specific, including for a newly changed qid.
        shared = {
            r["db"]: r["shared"]
            for r in map(json.loads, gzip.open(ROOT / "data/reuse/images.jsonl.gz", "rt"))
        }
        names = {q: shared.get(item["db_id"], []) for q, item in enumerate(dev)}
        rows = list(spider_lists(opt.draws, dev))
        prefix = "spider"
    stage(opt.cache, {n for q, _, _ in rows for n in names[q]}, opt.fetch)
    # The paper reports the cutoff test on shared images. Its roster was
    # fixed across both temperatures. Read only the keys, never the tie labels.
    cutoff_roster = {(int(r["question"]), r["image"]) for r in published("reuse/cutoff.csv")}
    outputs, counts, ties = [], [], {}
    for q, theta, chosen in rows:
        db = dev[q]["db_id"]
        ref = dev[q]["query"]
        sql = {-1: ref, **chosen}
        paths = [("original", opt.images / "spider" / (db + ".sqlite"))]
        paths.extend((name, opt.cache / name) for name in sorted(names[q]))
        result = task((q, theta, sql, paths))
        outputs.extend(result)
        for name, path in paths:
            if opt.lever and q == 990:
                with closing(read(path)) as cx:
                    cx.set_authorizer(permit)
                    n = [len(cx.execute(sql[j]).fetchall()) for j in (-1, 0, 1)]
                label = name if name == "original" else name.split("-")[1].split("_ts.")[0]
                counts.append(
                    dict(image=label, reference_rows=n[0], preview_rows=n[1], final_rows=n[2])
                )
            if (
                opt.lever
                or name == "original"
                or not re.search(r"\blimit\s+\d+\s*;?\s*$", ref, re.I)
                or "order" not in ref.lower()
            ):
                continue
            cell = [v for v in result if v["image"] == name]
            changed = len({v["ex"] for v in cell}) > 1
            if ((q, name) in cutoff_roster or changed) and cell[0]["state"] == "ok":
                ties[q, name] = tie_at_limit(ref, path)
    if outputs:
        write_rows(opt.out / (prefix + "_tests.csv.gz"), outputs)
    if counts:
        write_rows(opt.out / "kennel.csv.gz", counts)
    if ties:
        write_rows(
            opt.out / (prefix + "_cutoff.csv.gz"),
            [dict(question=q, image=k, tie_at_limit=t) for (q, k), t in sorted(ties.items())],
        )
    print(prefix, len(rows), "lists", len(outputs), "executions", len(ties), "cutoffs")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("spider", "images", "cache", "out"):
        p.add_argument(name, type=Path)
    how = p.add_mutually_exclusive_group(required=True)
    how.add_argument("--lever", type=Path)
    how.add_argument("--draws", type=Path)
    p.add_argument(
        "--fetch",
        action="store_true",
        help="Request missing test images from the authors' public folder",
    )
    main(p.parse_args())
