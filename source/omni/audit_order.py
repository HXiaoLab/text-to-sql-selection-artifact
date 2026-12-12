"""Recompute the Table 4 ordering flags from the five pinned input files without executing any SQL."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sys

import observe

HERE = Path(__file__).resolve().parent
TAPES = HERE.parents[1] / "tapes"


def pinned(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Input digest mismatch for {path.name}")
    return data


def audit(omni, dpc, bird, observed):
    pins = json.loads((HERE / "inputs.json").read_bytes())["projections"]
    spider = json.loads((HERE.parent / "spider-five/sources.json").read_bytes())
    bird_pin = json.loads((HERE.parent / "bird/inputs/sources.json").read_bytes())["files"]["preds.json"]
    draws = json.loads(pinned(dpc, spider["dpc_sha256"]))
    preds = json.loads(pinned(bird, bird_pin))
    assert len(preds) == 1534 and len(draws) == 2147
    totals = {}

    def check(panel, record, samples, hashes=None):
        texts = list(dict.fromkeys(samples))
        assert len(texts) == len(record["u"])
        assert [texts.index(sql) for sql in samples] == record["slots"]
        if hashes is not None:
            assert [observe.sh(sql) for sql in texts] == hashes
        ordered = observe.requires_order(texts)
        total = totals.setdefault(panel, Counter())
        total.update(lists=1, slots=len(samples), distinct_texts=len(texts), ordered=int(ordered),
                     differences=int(ordered != record["ordered"]))

    tape = observe.readgz(TAPES / "vote.jsonl.gz")
    for size in (7, 14, 32):
        data = pinned(omni / f"omni{size}.jsonl", pins[str(size)])
        rows = [json.loads(line) for line in data.splitlines()]
        assert len(rows) == 2147
        if size == 7:
            first = rows
        clusters = {db: i for i, db in enumerate(sorted({r["db"] for r in rows}), 1)}
        # Public eight-draw Spider records replace digests with local integers.
        # Optional pre-projection captures restore the per-text digest check.
        original = observe.readgz(observed / f"observed{size}.jsonl.gz") if observed else None
        for i, row in enumerate(rows):
            rec = next(tape)
            assert row["id"] == i and rec["question"] == i + 1 and rec["size"] == size
            assert rec["cluster"] == clusters[row["db"]] and len(row["samples"]) == 8
            assert [u["rawhash"] for u in rec["u"]] == list(range(len(rec["u"])))
            hashes = None
            if original is not None:
                raw = next(original)
                assert raw["id"] == i and raw["db"] == row["db"] and raw["size"] == size
                assert raw["slots"] == rec["slots"] and raw["ordered"] == rec["ordered"]
                hashes = [u["rawhash"] for u in raw["u"]]
            check(f"Spider/OmniSQL-{size}B/8", rec, row["samples"], hashes)
        assert original is None or next(original, None) is None
    assert next(tape, None) is None

    tape = observe.readgz(TAPES / "spider-five.jsonl.gz")
    for i, row in enumerate(first):
        for name, label, samples in (("dpc", "DPC-Qwen7B", draws[str(i)]),
                                     ("omni", "OmniSQL-7B", row["samples"][:5])):
            rec = next(tape)
            assert rec["id"] == i and rec["db"] == row["db"] and rec["generator"] == name
            assert len(samples) == 5
            check(f"Spider/{label}/5", rec, samples, [u["rawhash"] for u in rec["u"]])
    assert next(tape, None) is None

    tape = observe.readgz(TAPES / "bird-vote.jsonl.gz")
    for i, (rec, row) in enumerate(zip(tape, preds, strict=True)):
        assert rec["id"] == i and len(row["pred_sqls"]) == 8
        check("BIRD/OmniSQL-7B/8/spider", rec, row["pred_sqls"], rec["raw_hashes"])
    report = [dict(panel=panel, **counts) for panel, counts in totals.items()]
    writer = csv.DictWriter(sys.stdout, fieldnames=list(report[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(report)
    if any(row["differences"] for row in report):
        raise SystemExit("Different ordering flags require review before replay.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("omni", type=Path, help="directory containing omni{7,14,32}.jsonl")
    parser.add_argument("dpc", type=Path, help="DPC Spider five-draw JSON")
    parser.add_argument("bird", type=Path, help="OmniSQL BIRD preds.json")
    parser.add_argument("--observed", type=Path, help="optional directory of Spider eight-draw captures")
    if not __debug__:
        parser.error("Enable assertions.")
    args = parser.parse_args()
    audit(args.omni, args.dpc, args.bird, args.observed)
