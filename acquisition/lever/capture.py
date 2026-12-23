"""Reacquire the complete LEVER output cache from original licensed inputs."""

import argparse
import gzip
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile

from execute import collect, packed, unordered_limit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yale", type=Path)
    parser.add_argument("lever", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scores", type=Path, help="Optional new score.py JSONL records")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    os.umask(0o077)
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "source-manifest.json").read_text())
    clocks = re.compile(
        r"""\b(?:current_(?:date|time|timestamp)|random(?:blob)?)\b|['"]now['"]""", re.I
    )
    for path, wanted in [
        (args.yale, "00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b"),
        (args.lever, manifest["files"]["lever.zip"]),
    ]:
        with path.open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == wanted
    with ExitStack() as ctx:
        cn = {}
        yale = ctx.enter_context(ZipFile(args.yale))
        archive = ctx.enter_context(ZipFile(args.lever))
        member = archive.read("spider/spider_codex_verification_dev.jsonl")
        assert hashlib.sha256(member).hexdigest() == manifest["member"]
        private = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        dev = json.loads(yale.read("spider_data/dev.json"))

        def name(r):
            return r["db_id"], r["question"], r["query"]

        lookup = {name(r): j for j, r in enumerate(dev)}
        assert len(lookup) == len(dev) == 1034
        frozen = ctx.enter_context(
            gzip.open(root.parents[1] / "data/selection/lever.jsonl.gz", "rt")
        )
        scores = (
            None
            if args.scores is None
            else iter(map(json.loads, ctx.enter_context(args.scores.open())))
        )
        seen = set()
        slots = 0
        write = ctx.enter_context(gzip.open(args.output, "xt"))
        cache = {}
        for i, (src, fixed) in enumerate(zip(member.splitlines(), frozen, strict=True)):
            q = json.loads(src)
            tape = json.loads(fixed)
            db = q["metadata"]["db_id"]
            assert (
                lookup[name(q["metadata"])] == tape["qid"]
                and db == tape["db"]
                and tape["qid"] not in seen
            )
            seen.add(tape["qid"])
            if db not in cn:
                data = yale.read(f"spider_data/database/{db}/{db}.sqlite")
                assert hashlib.sha256(data).hexdigest() == manifest["db_images"][db]
                path = private / (db + ".sqlite")
                path.write_bytes(data)
                con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
                ctx.callback(con.close)
                con.execute("PRAGMA query_only=ON")
                con.execute("PRAGMA trusted_schema=OFF")
                con.text_factory = lambda b: b.decode("utf-8", "replace")
                allowed = {
                    sqlite3.SQLITE_SELECT,
                    sqlite3.SQLITE_READ,
                    sqlite3.SQLITE_FUNCTION,
                    sqlite3.SQLITE_RECURSIVE,
                }
                con.set_authorizer(
                    lambda action, a, b, d, t: (
                        sqlite3.SQLITE_OK
                        if action in allowed
                        and not (
                            action == sqlite3.SQLITE_FUNCTION
                            and str(b).lower() in {"load_extension", "readfile", "writefile"}
                        )
                        else sqlite3.SQLITE_DENY
                    )
                )
                cn[db] = con
            ss = []
            scores_row = next(scores) if scores is not None else None
            if scores_row is not None:
                assert scores_row["id"] == i and scores_row["db"] == db
                assert len(scores_row["logs"]) == len(scores_row["tokens"]) == len(tape["slots"])
            sql_ids = {}
            orders = {}
            for j, (p, s) in enumerate(zip(q["generated_programs"], tape["slots"], strict=True)):
                sql = p["code"]
                key = (db, sql)
                if key not in cache:
                    cache[key] = collect(sql, cn[db])
                assert (
                    p["gen_prob"] == s["prior"]
                    and sql_ids.setdefault(sql, len(sql_ids)) == s["sha"]
                )
                obs = cache[key]
                ordkey = obs.get("ord")
                ss.append(
                    dict(
                        sha=s["sha"],
                        prior=p["gen_prob"],
                        logyes=s["logyes"] if scores_row is None else scores_row["logs"][j],
                        status=obs["status"],
                        volatile=bool(clocks.search(sql)),
                        unordered_limit=unordered_limit(sql),
                        ord=orders.setdefault(ordkey, len(orders)),
                    )
                )
            slots += len(ss)
            print(
                packed(
                    dict(
                        qid=tape["qid"],
                        db=db,
                        slots=ss,
                        tokens=tape["tokens"] if scores_row is None else scores_row["tokens"],
                    )
                ),
                file=write,
            )
        assert len(seen) == 1032 and slots == 19358
        if scores is not None:
            assert next(scores, None) is None
        print("Executed", len(cache), "database/text pairs across", len(cn), "databases.")


if __name__ == "__main__":
    main()
