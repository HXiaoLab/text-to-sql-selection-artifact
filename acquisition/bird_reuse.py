"""Read-only BIRD execution on the original images and the paper's 30 copies per database."""

import argparse
import csv
import gzip
import json
import os
import sqlite3
import string
import sys
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare import PINS, check, stage_bird
from snapshot20 import fixed, observe, permit, read, write

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from replay.common import read as published
from replay.copies import FAMILIES, make_copy

ABC = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def schema(db):
    return {
        t[0].translate(ABC)
        for t in db.execute("SELECT name FROM main.sqlite_schema WHERE type='table'")
    }


def dependencies(db, tables, sql):
    """Prepare only, retaining tables also in the zero-column count(*) case."""
    used = set()
    cols = set()

    def record(event, a, b, dbname, source):
        if event == sqlite3.SQLITE_READ and a:
            t = a.translate(ABC)
            if t in tables and dbname in (None, "main"):
                used.add(t)
                if b:
                    cols.add((t, b.translate(ABC)))
        return permit(event, a, b, dbname, source)

    db.set_authorizer(record)
    try:
        with closing(db.execute("EXPLAIN " + fixed(sql))):
            pass
        return frozenset(used), frozenset(cols)
    except (sqlite3.Error, ValueError, OverflowError):
        return None, None
    finally:
        db.set_authorizer(None)


def sources(source):
    stage_bird(source)
    check(source / "preds.json", PINS["preds"])
    dev = json.loads((source / "dev.json").read_bytes())
    draws = json.loads((source / "preds.json").read_bytes())
    assert len(draws) == len(dev) == 1534
    return dev, [list(dict.fromkeys(t["pred_sqls"])) for t in draws]


def write_rows(path, rows):
    tmp = path.with_suffix(".part")
    with gzip.open(tmp, "wt", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def references(source, dev, sql, out):
    # Only the qid and candidate id are inputs. Reassign equality classes within each question.
    bydb = defaultdict(lambda: defaultdict(set))
    for r in published("reuse/reference_ids.csv.gz"):
        q = int(r["qid"])
        bydb[dev[q]["db_id"]][q].add(int(r["id"]))
    rows = []
    for db in sorted(bydb):
        with closing(read(source / "db" / (db + ".sqlite"))) as handle:
            tables = schema(handle)
            for q, keys in sorted(bydb[db].items()):
                classes = [{}, {}]

                def encode(d, refs):
                    if refs is None:
                        return ""
                    return json.dumps(
                        sorted(d.setdefault(v, len(d)) for v in sorted(refs)), separators=(",", ":")
                    )

                for k in sorted(keys):
                    used, cols = dependencies(handle, tables, sql[q][k])
                    rows.append(
                        dict(
                            qid=q,
                            id=k,
                            tables=encode(classes[0], used),
                            columns=encode(classes[1], cols),
                        )
                    )
    write_rows(out / "reference_ids.csv.gz", rows)


def jobs(dev, sql, changed):
    # The recorded roster, without outcomes. The withheld-row run also needs the
    # separate 55 weighted Split pairs, which share a copy with the other statements.
    tasks = defaultdict(dict)
    name = "bird_changes" if changed else "bird_deletion"

    def use(q, j):
        assert dev[q]["question_id"] == q
        task = tasks[dev[q]["db_id"]].setdefault(q, {-1: dev[q]["SQL"]})
        if j >= 0:
            task[j] = sql[q][j]

    for r in published("reuse/" + name + ".csv.gz"):
        is_original = r["family"] == "original" if changed else r["copy"] == "-1"
        if is_original:
            use(int(r["qid"]), int(r["id"]))
    if not changed:
        for r in published("reuse/initial_split.csv"):
            for k in ("preview", "final"):
                use(int(r["question"]), int(r[k]))
    assert len(tasks) == 11
    return tasks


def execute(source, db, commands, changed, out):
    original = source / "db" / (db + ".sqlite")
    work = out / ("changes" if changed else "deletion") / db
    work.mkdir(parents=True, exist_ok=True)
    configs = [("original", 0 if changed else -1)]
    configs.extend(
        (family, b) for family in (FAMILIES if changed else ("deletion",)) for b in range(5)
    )
    rows = []
    baseline = {}
    school = []
    for family, b in configs:
        record = work / f"{family}-{b}.json"
        if not record.exists():
            with TemporaryDirectory(dir=work) as d:
                path = original if family == "original" else Path(d) / original.name
                info = {} if family == "original" else make_copy(original, path, family, b)
                with closing(read(path)) as conn:
                    observations = {
                        str(q): observe(conn, q, sql) for q, sql in sorted(commands.items())
                    }
                    example = None
                    if not changed and 9 in commands:
                        example = [
                            conn.execute(fixed(commands[9][j])).fetchone()[0] for j in (-1, 0, 1)
                        ]
                write(
                    record,
                    dict(
                        db=db,
                        family=family,
                        copy=b,
                        results=observations,
                        school=example,
                        removed=sum(info.get("removed", [])) if not changed else None,
                    ),
                )
        box = json.loads(record.read_bytes())
        assert (box["db"], box["family"], box["copy"]) == (db, family, b)
        assert set(box["results"]) == set(map(str, commands))
        for q in sorted(commands):
            gold, results = box["results"][str(q)]
            if family == "original":
                baseline[q] = gold
            assert set(results) == set(map(str, commands[q]))
            for j in sorted(commands[q]):
                limited, state, typed, bag, ex = results[str(j)]
                moved = int(baseline[q] != gold) if j == -1 and baseline[q] and gold else ""
                row = {"qid": q}
                if changed:
                    row["family"] = family
                row.update(
                    copy=b,
                    id=j,
                    limited=limited,
                    state=state,
                    typed=typed,
                    bag=bag,
                    ex=ex,
                    ref_change=moved,
                )
                rows.append(row)
        if box["school"]:
            ref, a, c = box["school"]
            school.append(
                dict(
                    image="original" if b < 0 else b,
                    rows_removed=box["removed"],
                    reference=ref,
                    preview=a,
                    final=c,
                )
            )
        print(db, family, b, flush=True)
    # Weighted Split can add statements to a copy. Export those pairs
    # separately so the main file has exactly the paper's candidate roster.
    if changed:
        main_rows = rows
    else:
        roster = {
            (int(r["qid"]), int(r["id"]))
            for r in published("reuse/bird_deletion.csv.gz")
            if r["copy"] == "-1"
        }
        main_rows = [r for r in rows if (r["qid"], r["id"]) in roster]
    write_rows(work / "observations.csv.gz", main_rows)
    if school:
        write_rows(work / "school.csv.gz", school)
    if not changed:
        index = {(r["qid"], r["copy"], r["id"]): r for r in rows}
        pairs = []
        for r in published("reuse/initial_split.csv"):
            q = int(r["question"])
            if q not in commands:
                continue
            a, c = int(r["preview"]), int(r["final"])

            def flags(i, j, kind):
                bits = []
                for b in range(-1, 5):
                    x, y = index[q, b, i], index[q, b, j]
                    bits.append(str(int(x["state"] == y["state"] == "ok" and x[kind] == y[kind])))
                return "".join(bits)

            pairs.append(
                dict(
                    question=q,
                    preview=a,
                    final=c,
                    equal_rows=flags(a, c, "typed"),
                    preview_correct=flags(a, -1, "ex"),
                    final_correct=flags(c, -1, "ex"),
                )
            )
        if pairs:
            write_rows(work / "initial_split.csv.gz", pairs)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("study", choices=("references", "deletion", "changes"))
    p.add_argument("--database", choices=sorted(PINS["images"]))
    opt = p.parse_args()
    opt.out.mkdir(exist_ok=True, parents=True)
    dev, sql = sources(opt.source)
    if opt.study == "references":
        references(opt.source, dev, sql, opt.out)
    else:
        changed = opt.study == "changes"
        for name, cmds in sorted(jobs(dev, sql, changed).items()):
            if not opt.database or opt.database == name:
                execute(opt.source, name, cmds, changed, opt.out)
