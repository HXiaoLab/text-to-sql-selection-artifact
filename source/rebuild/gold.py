"""Check the 1,032 archived Spider execution-accuracy vectors against the LEVER release."""
import argparse
import gzip
import json
from pathlib import Path
from zipfile import ZipFile

from build import ART, PINS, check, packed, sha


def lines(path):
    with gzip.open(ART / path, "rt") as f:
        yield from map(json.loads, f)


def lever(src):
    check(src / "lever.zip", PINS["lever"]["sha256"])
    with ZipFile(src / "lever.zip") as z:
        raw = z.read("spider/spider_codex_verification_dev.jsonl")
    refs = lines("schedules/spider-gold.jsonl.gz")
    for i, (q, ref) in enumerate(zip(map(json.loads, raw.splitlines()), refs, strict=True), 1):
        sqls = q["generated_programs"]
        assert ref["question"] == i and ref["db"] == q["metadata"]["db_id"]
        digests = [sha(s["code"].encode()) for s in sqls]
        assert sha("\n".join(digests).encode()) == ref["literal_sha256"]
        values = [int(s["exec_match"]) for s in sqls]
        yield dict(q=i, gold_status="archived", values=values, agrees=values == ref["ex"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    cli = parser.parse_args()
    work = cli.work.resolve()
    if not __debug__ or work.is_relative_to(ART):
        parser.error("Use a private workspace with assertions enabled.")
    rows = list(lever(work / "source"))
    assert len(rows) == 1032 and sum(len(r["values"]) for r in rows) == 19358
    with (work / "lever-spider-gold.jsonl").open("xb") as out:
        out.writelines(packed(row) + b"\n" for row in rows)
    mismatches = sum(not r["agrees"] for r in rows)
    print("Checked 1,032 Spider questions and 19,358 positions. Differences:", mismatches)
    if mismatches:
        raise SystemExit("Inspect changed labels in lever-spider-gold.jsonl.")
