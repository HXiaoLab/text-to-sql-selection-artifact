"""Rebuild judge partitions and the Table 9 delivery-group vote from frozen observations."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ART = HERE.parents[1]


def sample():
    by_db = defaultdict(dict)
    with gzip.open(ART / "schedules/bird-transfer.jsonl.gz", "rt") as stream:
        for row in map(json.loads, stream):
            by_db[row["db"]][row["id"]] = row
    assert len(by_db) == 11 and sum(map(len, by_db.values())) == 500
    panel = {}
    for db, items in sorted(by_db.items()):
        def rank(qid):
            return hashlib.sha256(f"bird-native-v1|{db}|{qid}".encode()).digest()
        panel[db] = {qid: items[qid] for qid in sorted(items, key=rank)[:12]}
        assert len(panel[db]) == 12
    return panel


def partition(keys):
    """Zero-based index of the first distinct SQL with the same key."""
    return [keys.index(key) for key in keys]


def audit(panel, tape):
    with gzip.open(ART / "a100/judges/pools.json.gz") as stream:
        pools = json.load(stream)
    assert len(tape) == 132 and tape.keys() == pools.keys() == {str(i) for ids in panel.values() for i in ids}
    full_pins = json.loads((ART / "source/bird/inputs/sources.json").read_bytes())["images"]
    mini_pins = json.loads((ART / "source/rebuild/sources.json").read_bytes())["transfer"]["images"]
    lists, candidates = [], []
    for index, (db, ids) in enumerate(panel.items()):
        same = int(full_pins[db]["sha256"] == mini_pins[db + ".sqlite"])
        for qid, item in ids.items():
            pool = pools[str(qid)]
            records = tape[str(qid)]
            slots = item["slots"]
            assert len(slots) == 5 and index == pool["db"] and item["gold_status"] == "ok"
            keys = [s["sha"] for s in slots]
            distinct = list(dict.fromkeys(keys))
            assert records.keys() == set(keys)
            mini = [slots[keys.index(h)] for h in distinct]
            full = [records[h] for h in distinct]
            for h, s in zip(keys, slots, strict=True):
                first = slots[keys.index(h)]
                assert all(first[k] == s[k] for k in ("status", "ord", "ex"))
            freq = [keys.count(h) for h in distinct]
            success = [int(s["status"] == "ok") for s in mini]
            complete = [int(s["status"] == "ok") for s in full]
            ex = [s["ex"] for s in mini]
            labels = partition([(s["arity"], s["rows"], s["ordered"]) if ok else ("sql", h)
                                for h, s, ok in zip(distinct, full, complete, strict=True)])
            diagnostic = partition([s["ord"] if ok else ("sql", h)
                                    for h, s, ok in zip(distinct, mini, success, strict=True)])
            assert (labels, freq, success, ex) == tuple(pool[k] for k in ("labels", "freq", "success", "ex")), qid
            assert all(complete) == all(success), qid
            mass = Counter()
            for label, count in zip(labels, freq, strict=True):
                mass[label] += count
            # Includes all draws. Mini-Dev executability ranks ahead of group mass.
            winner = max(range(len(labels)), key=lambda i: (success[i], mass[labels[i]], -i))
            for i, label in enumerate(labels):
                assert ex[i] in (0, 1) and ex[i] <= success[i] and ex[i] == ex[label]
                candidates.append(dict(question=qid, db=db, index=i, frequency=freq[i],
                                       full_status=full[i]["status"], mini_status=mini[i]["status"],
                                       full_group=label, mini_group=diagnostic[i], mini_ex=ex[i],
                                       full_group_mass=mass[label], vote=int(i == winner)))
            lists.append(dict(question=qid, db=db, same_image=same, distinct=len(labels),
                              full_groups=len(set(labels)), mini_groups=len(set(diagnostic)),
                              changed_partition=int(labels != diagnostic), changed_success=int(success != complete),
                              full_all_ok=int(all(complete)), mini_all_ok=int(all(success)),
                              vote_index=winner, vote_ex=ex[winner]))
    assert len(candidates) == 605 and sum(c["frequency"] for c in candidates) == 660
    counts = Counter((c["full_status"], c["mini_status"]) for c in candidates)
    assert counts == {("ok", "ok"): 433, ("error", "error"): 161,
                      ("volatile", "error"): 10, ("volatile", "ok"): 1}
    assert {r["question"] for r in lists if r["changed_partition"]} == {37, 937}
    assert {r["question"] for r in lists if r["changed_success"]} == {1227}
    assert sum(r["full_all_ok"] for r in lists) == 60
    assert sum(r["vote_ex"] for r in lists) == 53
    return lists, candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--work", type=Path, help="Additionally check both snapshots against private upstream files")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions")
    if args.work and args.work.resolve().is_relative_to(ART):
        parser.error("Use an upstream workspace outside the artifact")
    panel = sample()
    raw = gzip.decompress((HERE / "full-dev.json.gz").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == "d2c2bdaee6d8da402bde48d392210edbdf6145bad9cbcf134a1420dffc2f83d1"
    tape = json.loads(raw)
    tables = dict(zip(("lists", "candidates"), audit(panel, tape), strict=True))
    if args.work:
        from rebuild import verify
        verify(args.work.resolve(), panel, tape)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in tables.items():
        with (args.output / f"snapshot-{name}.csv").open("x", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=list(data[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
    print("Verified 132 lists, 605 candidates, 60 all-success lists, 2 partition changes, Table 9 vote 53/132")


if __name__ == "__main__":
    main()
