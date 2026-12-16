"""Optional independent joins to the four pinned observation files in the prior release."""

import argparse
import gzip
import json
from hashlib import sha256
from pathlib import Path

SOURCES = {
    "schedules/bird-transfer.jsonl.gz": "7148597ff243df819a5894bbe0fc237f24596f5f7d78078aea9eaf105be11018",
    "a100/quality/data/slot-ex.jsonl.gz": "360462eca269fe739d0e94f484b63e15c891b2ff86f3fed68d0342a768e45a28",
    "source/snapshots/full-dev.json.gz": "21e5665a17003aa7c7326d8030531ad6d4e27beb9dea6422f39270e6aa6902ca",
    "source/bird/inputs/evidence/capture.json.gz": "2a78317c93482945fffedaffe9f130358bb7bc19f10780d7b8397478623afc0e",
}


def read(previous):
    for name, digest in SOURCES.items():
        file = previous / name
        if sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Expected pinned revision of {name}")
        with gzip.open(file, "rt", encoding="utf-8") as f:
            yield list(map(json.loads, f)) if name.endswith(".jsonl.gz") else json.load(f)


def groups(keys):
    return [keys.index(k) for k in keys]


def audit(previous):
    if not __debug__:
        raise RuntimeError("Run without -O")
    mini, scores, dpc, omni = read(previous)
    transfer = {x["id"]: x for x in mini}
    by_qid = {x["q"]: x for x in scores if x["panel"] == "grade_bird"}
    unscored = set()
    count = matched = 0
    path = Path(__file__).resolve().parents[1] / "data/lists.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for z in map(json.loads, f):
            i = z["qid"]
            digests = z["hashes"]
            if z["panel"] == "dpc":
                row = transfer.pop(i)
                assert row["db"] == z["db"]
                hashes = [x["sha"] for x in row["slots"]]
                accuracy = [x["ex"] for x in row["slots"]]
                records = [row["slots"][hashes.index(h)] for h in digests]
                assert [x["status"] for x in records] == z["mini_status"]
                assert (
                    groups(
                        [
                            x["ord"] if x["status"] == "ok" else ("fail", j)
                            for j, x in enumerate(records)
                        ]
                    )
                    == z["mini_groups"]
                )
                if z["old"]:
                    obs = dpc.pop(str(i))
                    xs = [obs[h] for h in digests]
                    assert [x["status"] for x in xs] == z["status"]
                    keys = [
                        (x["arity"], x["rows"], x["ordered"])
                        if x["status"] == "ok"
                        else ("fail", j)
                        for j, x in enumerate(xs)
                    ]
                    assert groups(keys) == z["groups"]
                    matched += 1
            else:
                assert z["panel"] == "ops"
                ex = by_qid.pop(i)
                hashes, accuracy = ex["hashes"], ex["ex"]
                raw = omni[i]
                assert (raw["q"], raw["family"]) == (i, z["db"])
                xs = raw["executions"]
                assert [x["sql_hash"] for x in xs] == digests
                assert [x["error"] is None for x in xs] == z["success"]
                keys = [
                    x["result_hash"] if x["error"] is None else ("fail", j)
                    for j, x in enumerate(xs)
                ]
                assert groups(keys) == z["groups"]
                assert [[x["text"], x["tier"], x["result"]] for x in raw["slots"]] == z["grade"]
                matched += 1
            assert [digests[j] for j in z["draws"]] == hashes
            assert [z["ex"][j] for j in z["draws"]] == accuracy
            if None in accuracy:
                assert all(x is None for x in accuracy)
                unscored.add((z["panel"], i))
            count += len(digests)
    assert not (by_qid or transfer or dpc)
    assert unscored == {("dpc", 701), ("ops", 701)}
    assert (count, matched) == (10709, 1666)
    print(f"Verified {count:,} candidate label positions, including both unscorable lists.")
    print(
        f"Verified {matched:,} previously archived Dev groupings and all Mini-Dev auxiliary groups."
    )
    print("The 368 new DPC Dev groupings were acquired separately.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--previous", type=Path, required=True)
    audit(p.parse_args().previous)
