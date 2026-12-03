"""Check delivered slots against the unprojected historical hashes and replay fold selection."""
import csv
import gzip
import hashlib
import json
import struct
from collections import Counter
import os
from pathlib import Path

HERE = Path(os.environ["SQL_IDENTITY_OUTPUT"])
RAW = Path(os.environ["SQL_IDENTITY_ARTIFACT"]) / "new" / "lever-5080" / "source" / "historical"
HASHES = {"lever-tape.jsonl.gz": "b3e5468f6c4e1d9add8443d21b40d78bd16677a26995a51cacdb65dba8962583",
          "lever-tokens.jsonl.gz": "48a98ff62ac199ff649622143ad819b3ff437abbc8646ae6dc5afcb7a84468d2"}


def raw(name):
    path = RAW / name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == HASHES[name]
    with gzip.open(path, "rt") as f:
        yield from map(json.loads, f)


def f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def identity(s):
    if s["status"] == "ok" and not (s["volatile"] or s["unordered_limit"]):
        return ("answer", s["ord"])
    return ("text", s["sha"])


def main():
    summary = json.loads((HERE / "results.json").read_text())
    with (HERE / "questions.csv").open() as f:
        bills = list(csv.DictReader(f))
    rules = summary["rules"]
    db_names = {}
    checked = Counter()
    for q, rawq, tokens in zip(bills, raw("lever-tape.jsonl.gz"), raw("lever-tokens.jsonl.gz"), strict=True):
        assert int(q["question"]) - 1 == rawq["id"] == tokens["id"]
        assert db_names.setdefault(q["database"], rawq["db"]) == tokens["db"] == rawq["db"]
        slots = rawq["slots"]
        first = {}
        scores = []
        for s, k in zip(slots, tokens["tokens"], strict=True):
            value = first.setdefault(k, s["logyes"])
            scores.append(f32(f32(s["prior"]) + value))
        assert len(slots) == int(q["slots"]) and len(first) == int(q["keys"])
        winner = max(range(len(scores)), key=scores.__getitem__)
        assert int(q["exhaustive_slot"]) == winner
        checked["within_question_keys"] += len(first)
        checked["same_original_slot"] += winner == rawq["old_single"]
        checked["eligible_result_winner"] += identity(slots[winner])[0] == "answer"
        for rule in rules:
            g = slots[int(q[f"{rule}/G/slot"])]
            r = slots[int(q[f"{rule}/R/slot"])]
            assert identity(g) == identity(r) == identity(slots[winner])
            assert r["sha"] == slots[winner]["sha"]
            checked["contract_deliveries"] += 2
    for fold_id, fold in summary["folds"].items():
        training = [q for q in bills if q["database"] != fold_id]
        test = [q for q in bills if q["database"] == fold_id]
        expected = {}
        for which, contracts in (("G", ["G"]), ("R", ["R"]), ("common", ["G", "R"])):
            training_calls = {k: sum(int(q[f"{k}/{c}"]) for q in training for c in contracts) for k in rules}
            expected[which] = [k for k in rules if training_calls[k] == min(training_calls.values())]
        assert expected == fold["minimizers_on_training"]
        for c in ("G", "R"):
            assert {k: sum(int(q[f"{k}/{c}"]) for q in test) for k in fold["test_matrix"][c]} == fold["test_matrix"][c]
    print(json.dumps({"checked": dict(checked), "folds": len(db_names)}, sort_keys=True))


if __name__ == "__main__":
    main()
