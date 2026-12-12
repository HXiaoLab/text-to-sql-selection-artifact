"""Apply the public same-judgment checker to a fresh service run."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
from verify import ROOT, B, digest


def read(path):
    return json.loads(path.read_bytes())


def full_rows(folder, mode, roster):
    receipt = read(folder/"complete.json")
    attempt = folder/receipt["attempt"]
    for name, pin in receipt["sha256"].items():
        assert digest(attempt/name) == pin
    rows = {}
    got = {}
    with (attempt/"events.jsonl").open() as f:
        for event in map(json.loads,f):
            if event["event"] == "received":
                key, = event["pair_ids"]
                assert key not in got
                got[key], = event["winners"]
            if event["event"] != "delivered":
                continue
            q = str(event["question"])
            assert q not in rows and event["outstanding"] == 0
            keys = [p[4]+suffix for p in roster[q]["pairs"]
                    for suffix in (["","~R"] if mode=="dual" else [""])]
            seen = []
            for v in event["observed_before_delivery"]:
                assert got[v["pair"]] == v["winner"] and v["received_ns"] <= event["delivery_ns"]
                seen.append([keys.index(v["pair"]),v["winner"]])
            assert len(keys) == event["submitted"] == len(seen)
            selected = event["selected"]
            sql = roster[q]["texts"][selected]
            assert sha256(sql.encode()).hexdigest() == event["sql_sha256"]
            # Only fields 4..7 are used by the public paired checker.
            rows[q] = [None]*4 + [len(keys),selected,event["matrix_champion"],seen]
    assert set(rows) == set(roster) and len(got) == sum(r[4] for r in rows.values())
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--artifact", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()
    if not __debug__:
        ap.error("Enable assertions")
    returned = ROOT/"capture/judges"
    audit = read(returned/"audit.json")
    assert audit["manifest"] == digest(B/"SHA256SUMS.json")
    assert audit["complete"] and audit["checked"] == 240
    plan = read(returned/"plan.json")
    assert not plan["small"] and plan["reps"] == 8
    roster = {str(q["id"]):q for q in json.load(gzip.open(B/"panel.json.gz"))["questions"]}
    public = args.artifact.resolve()/"a100/judges"
    sys.path.insert(0,str(public))
    from paired_replay import rows, write
    pools = json.load(gzip.open(public/"pools.json.gz"))
    assert all(v["labels"] == pools[q]["labels"] for q,v in roster.items())
    blocks = []
    for t in plan["appointments"]:
        if t["arm"] == "full":
            path = returned/t["model"]/"cells"/t["name"]
            blocks.append(dict(model=t["model"],mode=t["mode"],arm="full",rep=t["round"],
                               rows=full_rows(path,t["mode"],roster)))
    detail = list(rows(pools,blocks))
    args.output.mkdir(parents=True,exist_ok=False)
    write(args.output/"paired-checks.csv",detail)
    counts = {key:sum(r[key] for r in detail) for key in ("R_SQL_mismatch","G_rows_mismatch")}
    report = dict(source="fresh",full_observations=len(detail)//2,checks_per_contract=len(detail),**counts)
    (args.output/"paired.json").write_text(json.dumps(report,indent=2)+"\n")
    print(report)
    assert len(detail) == 12672 and not any(counts.values())


if __name__ == "__main__":
    main()
