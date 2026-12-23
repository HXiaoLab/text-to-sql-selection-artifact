"""Run each eligible OmniSQL list and the reference on one original and 30 copies."""

import argparse
import json
import shutil
import sqlite3
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from bird_reuse import sources
from snapshot20 import LIMITED, answer, read, write

from replay.common import records
from replay.copies import FAMILIES, make_copy

FAMILY = ("deletion", *FAMILIES)
IMAGES = [("original", 0)] + [(family, k) for family in FAMILY for k in range(5)]
SETTINGS = {"seconds": 90, "row_cap": 650000}
RETRY = {"seconds": 420, "row_cap": 1500000}


def roster(source):
    dev, statements = sources(source)
    tasks = defaultdict(dict)
    for row in records("selection/bird.jsonl.gz"):
        if row["panel"] != "OmniSQL":
            continue
        q = row["qid"]
        assert dev[q]["question_id"] == q and dev[q]["db_id"] == row["db"]
        assert len(statements[q]) == len(row["groups"])
        ids = [i for i, group in enumerate(row["groups"]) if group is not None]
        if ids:
            tasks[row["db"]][q] = {-1: dev[q]["SQL"], **{i: statements[q][i] for i in ids}}
    assert len(tasks) == 11 and sum(map(len, tasks.values())) == 1528
    assert sum(len(v) - 1 for db in tasks.values() for v in db.values()) == 8154
    return tasks


def inventory(databases):
    return {
        f"{db}.{family}.{n}": (db, family, n) for family, n in IMAGES for db in sorted(databases)
    }


def batch(conn, commands, limits, reference=None):
    """Assign three independent partitions within one question on one image."""
    clusters = [{}, {}, {}]
    rows = {}
    elapsed = {}
    gold = ""
    for k, sql in sorted(commands.items()):
        started = time.monotonic()
        if k == -1 and reference is not None:
            state, result = reference
        else:
            state, result = answer(conn, sql, **limits)
        elapsed[str(k)] = round(time.monotonic() - started, 4)
        ids = [""] * 3
        if result is not None:
            ids = [c.setdefault(r, len(c)) for c, r in zip(clusters, result, strict=True)]
            if k == -1:
                gold = result[0]
        rows[str(k)] = [int(bool(LIMITED.search(sql))), state, *ids]
    return [gold, rows], elapsed


def execute(source, work, spec, commands):
    db, family, n = spec
    if sqlite3.sqlite_version != "3.46.0":
        raise RuntimeError("Use SQLite 3.46.0 for the database execution step")
    start = time.monotonic()
    original = source / "db" / (db + ".sqlite")
    name = f"{db}.{family}.{n}"
    dest = work / (name + ".json")
    stamp = sha256(json.dumps([spec, commands, SETTINGS], sort_keys=True).encode()).hexdigest()
    if dest.exists():
        if json.loads(dest.read_bytes())["stamp"] != stamp:
            raise ValueError(f"Different input or settings for {name}. Use a new work directory.")
        return f"{name} already saved"
    observations, times, states = {}, {}, Counter()
    print("start", name, flush=True)
    with TemporaryDirectory(dir=work) as temp:
        path = original if family == "original" else Path(temp) / original.name
        info = {} if family == "original" else make_copy(original, path, family, n)
        with closing(read(path)) as conn:
            for q, commands_q in sorted(commands.items()):
                data, durations = batch(conn, commands_q, SETTINGS)
                observations[str(q)] = data
                times[str(q)] = durations
                states.update(t[1] for t in data[1].values())
    duration = round(time.monotonic() - start, 2)
    write(
        dest,
        {
            "info": info,
            "spec": spec,
            "stamp": stamp,
            "observations": observations,
            "elapsed": duration,
            "times": times,
            "sqlite": sqlite3.sqlite_version,
        },
    )
    return f"{name} {duration}s {dict(states)}"


def indexed_reference(image, private, q, sql):
    """Accelerate two slow references without changing any input to the candidates."""
    indexes = {
        701: "CREATE INDEX q701_u ON users(Reputation)",
        518: "CREATE INDEX q518_s ON legalities(status)",
    }
    shutil.copyfile(image, private)
    with closing(sqlite3.connect(private)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute(indexes[q])
    with closing(read(private)) as db:
        result = answer(db, sql, **RETRY)
    if q == 518:
        # The top format is chosen with LIMIT. Check the entire ordered result
        # against the unchanged tables with the uncorrelated CTE evaluated once.
        check = sql.replace("MaxBanned AS (", "MaxBanned AS MATERIALIZED (", 1)
        assert check != sql
        with closing(read(image)) as db:
            if result != answer(db, check, **RETRY):
                return answer(db, sql, **RETRY)
    return result


def retry(source, work, spec, questions):
    """Save complete replacement questions separately from the first pass."""
    db, family, n = spec
    name = f"{db}.{family}.{n}"
    out = work / "retry"
    out.mkdir(parents=True, exist_ok=True)
    todo = {q: cmd for q, cmd in questions.items() if not (out / f"{name}.{q}.json").exists()}
    if not todo:
        return f"{name} no outstanding retries"
    original = source / "db" / (db + ".sqlite")
    with TemporaryDirectory(dir=out) as temp:
        path = original if family == "original" else Path(temp) / original.name
        info = {} if family == "original" else make_copy(original, path, family, n)
        with closing(read(path)) as conn:
            for q, commands in sorted(todo.items()):
                ref = None
                if q in (518, 701):
                    assert db == {701: "codebase_community", 518: "card_games"}[q]
                    ref = indexed_reference(path, Path(temp) / "indexed.sqlite", q, commands[-1])
                data, times = batch(conn, commands, RETRY, ref)
                write(
                    out / f"{name}.{q}.json",
                    {
                        "spec": spec,
                        "qid": q,
                        "info": info,
                        "observation": data,
                        "times": times,
                        "sqlite": sqlite3.sqlite_version,
                    },
                )
    return f"{name} retried {sorted(todo)}"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--jobs", type=Path, help="Optional file of db.family.index keys, one per line")
    p.add_argument(
        "--retry", action="store_true", help="Retry incomplete questions in saved blocks"
    )
    args = p.parse_args()
    if not __debug__ or sqlite3.sqlite_version != "3.46.0":
        p.error("Run with assertions enabled and SQLite 3.46.0")
    tasks = roster(args.source)
    blocks = inventory(tasks)
    keys = args.jobs.read_text().splitlines() if args.jobs else list(blocks)
    if len(keys) != len(set(keys)) or set(keys) - blocks.keys():
        p.error("Unknown or repeated job key")
    args.work.mkdir(parents=True, exist_ok=True)
    print(len(keys), "images, SQLite", sqlite3.sqlite_version, flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        runs = []
        for key in keys:
            spec = blocks[key]
            commands = tasks[spec[0]]
            if args.retry:
                saved = json.loads((args.work / f"{key}.json").read_bytes())
                commands = {
                    int(q): commands[int(q)]
                    for q, (_, rows) in saved["observations"].items()
                    if any(r[1] != "ok" for r in rows.values())
                }
                if not commands:
                    continue
            runs.append(
                pool.submit(
                    retry if args.retry else execute, args.source, args.work, spec, commands
                )
            )
        for i, run in enumerate(as_completed(runs), 1):
            print(f"done {i}/{len(runs)}", run.result(), flush=True)


if __name__ == "__main__":
    main()
