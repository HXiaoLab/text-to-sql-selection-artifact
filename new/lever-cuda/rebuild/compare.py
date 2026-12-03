"""Remote numerical audit. Emit only aggregate counts, timings and content digests."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import struct
import sys
from statistics import mean

root = Path(__file__).resolve().parent
recorded_dir = root / "reviewer/new/lever-cuda/recorded"
fresh_dir = root / "fresh-20"


def read(path):
    return json.loads(path.read_bytes())


def ledger(path):
    records = defaultdict(list)
    for line in path.read_bytes().splitlines():
        r = json.loads(line)
        records[r["id"]].append(r)
    return records


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def events(rows):
    arms = defaultdict(list)
    for r in rows:
        arms[r["arm"]].append(r)
    assert set(arms) == {"G", "R"} and all(len(l) == 2 for l in arms.values())
    return arms


def check_reference_and_fidelity(ref, services):
    header, values = ref["header"], ref["logp"]
    scores = [f32(f32(s["prior"]) + val) for s, val in zip(header, values, strict=True)]
    target = max(range(len(scores)), key=scores.__getitem__)
    assert target == ref["target"] and ref["V"] == len({z["input"] for z in header})
    for r in services:
        trace = r["trace"]
        assert r["logp"] == [values[j] for j in trace] and r["V"] == len(set(header[j]["input"] for j in trace))
        d = header[r["selected"]]
        goal = header[target]
        assert d["sql"] == goal["sql"] or (r["arm"] == "G" and d["output"][0] == "ok" and d["output"] == goal["output"])


def main():
    old = ledger(recorded_dir/"services.jsonl")
    new = ledger(fresh_dir/"services.jsonl")
    sel = read(root/"subset.json")
    assert set(new) == {q["id"] for q in sel} and len(sel) == 20 and len(old) == 79
    counts = Counter()
    oldtimes, newtimes = defaultdict(list), defaultdict(list)
    max_slot_delta = 0.0
    max_paid_delta = 0.0
    exhaustive = {"recorded_ms":0, "fresh_ms":0}
    for i in new:
        prior,*old_services = old[i]
        fresh,*new_services = new[i]
        assert len(old_services) == len(new_services) == 4
        assert prior["db"] == fresh["db"] and prior["kind"] == fresh["kind"] == "exhaustive"
        check_reference_and_fidelity(fresh, new_services)
        counts["questions"] += 1
        counts["exhaustive_distinct_forwards"] += fresh["V"]
        counts["same_exhaustive_selected_slot"] += prior["target"] == fresh["target"]
        counts["same_fresh_and_historical_batch_winner"] += fresh["target"] == fresh["historical"]
        counts["same_within_question_service_order"] += [r["arm"] for r in old_services] == [r["arm"] for r in new_services]
        exhaustive["recorded_ms"] += prior["ms"]
        exhaustive["fresh_ms"] += fresh["ms"]
        seen = set()
        for a,b,op,np in zip(prior["header"], fresh["header"], prior["logp"], fresh["logp"], strict=True):
            counts["slots"] += 1
            counts["same_slot_sql_hash"] += a["sql"] == b["sql"]
            counts["same_slot_token_hash"] += a["input"] == b["input"]
            counts["same_slot_status_and_output"] += a["status"] == b["status"] and a["output"] == b["output"]
            counts["same_full_slot_header"] += a == b
            counts["same_exhaustive_score_by_slot"] += op == np
            if b["input"] not in seen:
                seen.add(b["input"])
                counts["same_exhaustive_score_by_distinct_input"] += op == np
            max_slot_delta = max(max_slot_delta, abs(op - np))
        old_arms, new_arms = events(old_services), events(new_services)
        for arm, ro in old_arms.items():
            for a,b in zip(ro,new_arms[arm],strict=True):
                counts["timed_services"] += 1
                counts["fresh_"+arm+"_forwards"] += b["V"]
                counts["recorded_"+arm+"_forwards"] += a["V"]
                counts["same_service_trace"] += a["trace"] == b["trace"]
                counts["same_delivery_slot"] += a["selected"] == b["selected"]
                counts["same_delivery_sql"] += prior["header"][a["selected"]]["sql"] == fresh["header"][b["selected"]]["sql"]
                counts["same_delivered_complete_or_opaque_key"] += prior["header"][a["selected"]]["output"] == fresh["header"][b["selected"]]["output"]
                for val,j in zip(b["logp"], b["trace"], strict=True):
                    counts["paid_matches_fresh_reference"] += val == fresh["logp"][j]
                    counts["paid_matches_recorded_reference_at_position"] += val == prior["logp"][j]
                    max_paid_delta = max(max_paid_delta, abs(val-prior["logp"][j]))
                oldtimes[arm].append(a["ms"])
                newtimes[arm].append(b["ms"])
    def latency(times):
        return {g:mean(times[g]) for g in ["G","R"]} | {"R_minus_G":mean(times["R"])-mean(times["G"])}
    env=read(fresh_dir/"environment.json")
    report={"counts":dict(counts),"max_abs_exhaustive_slot_delta":max_slot_delta,
            "max_abs_paid_vs_recorded_slot_delta":max_paid_delta,"exhaustive":exhaustive,
            "recorded_mean_ms_on_20":latency(oldtimes),"fresh_mean_ms_on_20":latency(newtimes),
            "fresh_environment":env,"offline_79":read(root/"numerical/lever-cuda/review.json"),
            "offline_historical":read(root/"numerical/replayed-bills.json"),
            "hashes":{name:digest(path) for name,path in {
                "subset":root/"subset.json", "reviewer_package":root/"reviewer-rebuild.zip",
                "fresh_20_ledger":fresh_dir/"services.jsonl",
                "historical_replayed_bills":root/"numerical/replayed-bills.json",
                "historical_reanalysis":root/"numerical/summary.json",
                "fresh_runner":root/"reviewer/new/lever-cuda/source/measure.py",
                "offline_79_receipt":root/"numerical/lever-cuda/review.json"}.items()}}
    (root/"remote-receipt.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
