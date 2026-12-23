"""Check the database inventories and export the lists without SQL or result values."""

import argparse
import csv
import gzip
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

from list_copies import IMAGES, inventory

from replay.common import read, records

FIELDS = ("qid", "family", "copy", "id", "state", "typed", "bag", "set_group", "match")


def changes():
    counts = defaultdict(dict)
    for row in read("reuse/copies.csv"):
        key = row["db"], row["family"], int(row["copy"])
        counts[key][row["table"]] = int(row["changed"])
    for row in read("reuse/deletions.csv"):
        if int(row["copy"]) >= 0:
            key = row["db"], "deletion", int(row["copy"])
            counts[key] = {k: int(row[k]) for k in ("leaf_count", "leaf_rows", "removed")}
            if row["fk_ok"] == "1":
                counts[key].update(fk_ok=1, existing_fk=int(row["existing_fk"]))
            else:
                # The older deletion log predates the table-wise check of this schema.
                # Use the before-count from the corrected insert audit of the same image.
                assert row["db"] == "european_football_2" and not row["existing_fk"]
                before = {int(r["before"]) for r in read("reuse/repair.csv")}
                assert len(before) == 1
                counts[key].update(fk_ok=1, existing_fk=before.pop())
    assert len(counts) == 330
    return counts


def partition(labels):
    """Partition identifiers themselves are local to an execution."""
    first = {}
    return [first.setdefault(x, len(first)) for x in labels]


def consistent(key, before, after):
    keep = sorted(i for i, r in before.items() if r[1] == "ok" and after[i][1] == "ok")
    for k in (2, 3, 4):
        a = partition(before[i][k] for i in keep)
        b = partition(after[i][k] for i in keep)
        if a != b:
            raise ValueError(f"Changed partition {k} on {key} for {keep}")
    return len(keep)


def block(work, spec, expected, counts):
    name = ".".join(map(str, spec))
    raw = json.loads((work / (name + ".json")).read_bytes())
    assert tuple(raw["spec"]) == spec and raw["sqlite"] == "3.46.0"
    info = raw["info"].copy()
    if spec[1] == "deletion":
        info["removed"] = sum(info["removed"])
    assert info == counts.get(spec, {}), spec
    assert set(map(int, raw["observations"])) == set(expected)
    for key, (_, rows) in raw["observations"].items():
        q = int(key)
        ids = [i for i, x in enumerate(expected[q]["groups"]) if x is not None]
        assert set(map(int, rows)) == {-1, *ids}, (name, q)
        replacement = work / "retry" / f"{name}.{q}.json"
        if replacement.exists():
            retry = json.loads(replacement.read_bytes())
            assert tuple(retry["spec"]) == spec and retry["qid"] == q
            assert retry["info"] == raw["info"] and retry["sqlite"] == raw["sqlite"]
            new = retry["observation"][1]
            assert new.keys() == rows.keys()
            assert all(new[i][1] == "ok" for i in rows if rows[i][1] == "ok")
            consistent((name, q), rows, new)
            rows = new
        if spec[1] == "original":
            assert all(rows[str(i)][1] == "ok" for i in ids)
            assert partition(expected[q]["groups"][i] for i in ids) == partition(
                rows[str(i)][2] for i in ids
            ), q
            for i in ids:
                label = expected[q]["ex"][i]
                if label is not None:
                    assert rows["-1"][1] == "ok"
                    assert (rows["-1"][4] == rows[str(i)][4]) == label, (q, i)
        yield q, rows


def overlap(data):
    """Compare only statements run in both studies, including the reference if available."""
    for sample in ("deletion", "changes"):
        previous = defaultdict(dict)
        for row in read(f"reuse/bird_{sample}.csv.gz"):
            k = int(row["copy"])
            family = row.get("family", "deletion")
            image = ("original", 0) if k == -1 else (family, k)
            key = int(row["qid"]), image
            previous[key][row["id"]] = [row[t] for t in ("limited", "state", "typed", "bag", "ex")]
        compared = 0
        for key, old in previous.items():
            compared += consistent(key, old, data[key])
        print(sample, "successful observations checked against Section 6:", compared)


def export(data, target):
    counts = Counter()
    target.parent.mkdir(exist_ok=True, parents=True)
    tmp = target.with_suffix(".pending")
    with (
        tmp.open("wb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz,
        io.TextIOWrapper(gz, encoding="utf-8", newline="") as f,
    ):
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for q in sorted({q for q, _ in data}):
            for image in IMAGES:
                rows = data[q, image]
                gold = rows["-1"]
                for i in sorted(map(int, rows)):
                    _, state, typed, bag, ex = rows[str(i)]
                    assert (state == "ok") == all(v != "" for v in (typed, bag, ex))
                    label = ""
                    if i >= 0 and gold[1] == state == "ok":
                        label = int(ex == gold[4])
                    writer.writerow((q, *image, i, state, typed, bag, ex, label))
                    counts["reference" if i == -1 else "candidate", state] += 1
    assert sum(counts.values()) == (8154 + 1528) * 31
    tmp.replace(target)
    print(dict(counts))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if not __debug__:
        p.error("Run with assertions enabled")
    expected = defaultdict(dict)
    for r in records("selection/bird.jsonl.gz"):
        if r["panel"] == "OmniSQL" and any(g is not None for g in r["groups"]):
            expected[r["db"]][r["qid"]] = r
    counts = changes()
    data = {}
    for spec in inventory(expected).values():
        for q, rows in block(args.work, spec, expected[spec[0]], counts):
            data[q, spec[1:]] = rows
    assert len(data) == 1528 * 31
    overlap(data)
    export(data, args.out)


if __name__ == "__main__":
    main()
