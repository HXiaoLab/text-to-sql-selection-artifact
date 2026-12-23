"""Construct a label-free, privately staged pipeline input from public snapshots."""

import argparse
import json
import re
import shutil
from collections import defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from snapshot20 import ident, read, sha, write

ARCHIVE = "00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b"


def hashval(key):
    return sha256(key.encode()).hexdigest()


def schema(db):
    lines = []
    for (name,) in db.execute("select name from sqlite_schema where type='table' order by name"):
        if name.startswith("sqlite_"):
            continue
        tab = ident(name)
        cols = []
        for _, col, typ, _, _, pk in db.execute("PRAGMA table_info(" + tab + ")"):
            cols.append(ident(col) + " " + str(typ) + (" PK" if pk else ""))
        lines.append(tab + " (" + ", ".join(cols) + ")")
        for _, _, parent, a, b, *_ in db.execute("PRAGMA foreign_key_list(" + tab + ")"):
            lines.append(f"  {ident(a)} -> {ident(parent)}." + (ident(b) if b else "PK"))
    assert lines
    return "\n".join(lines)


def inputs(source, spider, template, private):
    root = Path(__file__).resolve().parent
    from prepare_picker import get_template

    assert sha(spider) == ARCHIVE
    pins = json.loads((root / "pins.json").read_text())
    sm = json.loads((root / "lever/source-manifest.json").read_text())
    assert sha(source / "dev.json") == pins["full_dev"]["annotation_sha256"]
    table = defaultdict(list)
    files = {}
    schemata = {}
    private.mkdir(parents=True, exist_ok=True)
    with ZipFile(spider) as z:
        for bench, records in (
            ("spider", json.loads(z.read("spider_data/dev.json"))),
            ("bird", json.loads((source / "dev.json").read_bytes())),
        ):
            assert len(records) == (1034 if bench == "spider" else 1534)
            for q, t in enumerate(records):
                assert t.get("question_id", q) == q
                db = t["db_id"]
                assert re.fullmatch(r"[\w]+", db)
                path = private / bench / (db + ".sqlite")
                if not path.exists():
                    path.parent.mkdir(exist_ok=True)
                    dest = path.with_suffix(".part")
                    if bench == "spider":
                        dest.write_bytes(z.read(f"spider_data/database/{db}/{db}.sqlite"))
                    else:
                        shutil.copyfile(source / "db" / path.name, dest)
                    dest.replace(path)
                name = f"{bench}/{path.name}"
                if name not in files:
                    files[name] = sha(path)
                    assert files[name] == (
                        sm["db_images"][db] if bench == "spider" else pins["images"][db]["sha256"]
                    )
                    with closing(read(path)) as cx:
                        schemata[name] = schema(cx)
                table[bench, db].append(
                    dict(
                        corpus=bench,
                        qid=q,
                        db=db,
                        question=t["question"],
                        hint=t.get("evidence") or "",
                    )
                )
    assert len(files) == 31
    items = []
    for (bench, db), queries in sorted(table.items()):
        for rank, item in enumerate(
            sorted(queries, key=lambda t: hashval(f"rg20-order|{bench}|{t['qid']}"))
        ):
            key = f"{bench}|{item['qid']}"
            u = int(hashval(f"rg20-temp|{key}")[:12], 16) % 2
            v = int(hashval(f"rg20-branch|{key}")[:12], 16) % 2
            items.append(
                dict(
                    **item,
                    rank=rank,
                    extra=int(bench == "bird" and rank >= 30),
                    scale=int(rank < 10),
                    temp_first=(3, 9)[u],
                    cross_first=v,
                )
            )
    items.sort(
        key=lambda x: (
            x["extra"],
            hashval("rg20-block|" + x["corpus"] + "|" + str(x["qid"])),
        )
    )
    assert len(items) == 2568 and sum(x["extra"] for x in items) == 1204
    task = dict(schemas=schemata, images=files, template=get_template(template), items=items)
    write(private / "input.json", task)
    from pipeline20 import INPUT

    assert sha(private / "input.json") == INPUT
    print("inputs", sha(private / "input.json"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for x in ("source", "spider", "template", "private"):
        ap.add_argument(x, type=Path)
    inputs(**vars(ap.parse_args()))
