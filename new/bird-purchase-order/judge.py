"""Judge the fixed singleton-first policy from the numeric external ledger.

Run: python3 judge.py PATH/TO/evidence [--paired PATH/TO/paired.json]
Alternatively pass a reconstructed ledger.json as the first argument.
Independent of the owner's schedule enumeration. For a trigger there are precisely
two groups. Compare the outsider's score interval to the majority's maximum
interval, breaking ties by original source slot.
"""
import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from random import Random


def load_ledger(path):
    if path.is_file():
        return json.loads(path.read_bytes())
    seal = json.loads((path / "capture-stage.json").read_bytes())
    capture = gzip.decompress((path / "capture.json.gz").read_bytes())
    assert hashlib.sha256(capture).hexdigest() == seal["capture_sha256"]
    rows = json.loads(capture)
    scores = json.loads((path / "scores.json").read_bytes())
    by_question = {s["q"]: s["verifications"] for s in scores}
    assert len(by_question) == len(scores) == seal["union_arrivals"]
    assert sum(map(len, by_question.values())) == seal["eligible_purchases"]
    for row in rows:
        row["verifications"] = by_question.pop(row["q"], [])
    assert not by_question
    return rows


def certified_cost(order, outsider, values, original_slots):
    purchased = set()
    insiders = [key for key in order if key != outsider]
    for count in range(len(order) + 1):
        def rank(key, upper):
            score = values[key] if key in purchased else float(upper)
            return score, -original_slots[key]
        weakest_majority = max(rank(key, False) for key in insiders)
        strongest_majority = max(rank(key, True) for key in insiders)
        if weakest_majority > rank(outsider, True):
            return count, False
        if strongest_majority < rank(outsider, False):
            return count, True
        if count < len(order):
            purchased.add(order[count])
    raise ValueError("Full reference failed to decide between the groups")


def cluster_intervals(by_db):
    blocks = [(row["arrivals"], row.get("triggers", 0),
               row.get("saved", 0) - row.get("extra", 0)) for _, row in sorted(by_db.items())]
    rng = Random(61201)
    per_trigger = []
    per_100 = []
    for _ in range(20000):
        sample = rng.choices(blocks, k=len(blocks))
        n, triggers, delta = map(sum, zip(*sample))
        if triggers:
            per_trigger.append(delta / triggers)
        per_100.append(100 * delta / n)
    def interval(data):
        if not data:
            return None
        data.sort()
        out = []
        for probability in (0.025, 0.975):
            x = (len(data) - 1) * probability
            i = int(x)
            out.append(data[i] + (x - i) * (data[min(i + 1, len(data) - 1)] - data[i]))
        return out
    return dict(per_trigger=interval(per_trigger), per_100=interval(per_100),
                undefined_conditional=20000-len(per_trigger))


def review(ledger, pairs):
    question_ids = {q["q"] for q in ledger}
    assert len(question_ids) == len(ledger)
    if pairs:
        assert set(pairs) == question_ids
    stats = defaultdict(Counter)
    effects = defaultdict(dict)
    for row in ledger:
        q, db = row["q"], row["family"]
        slots = row["slots"]
        tier = max((s["tier"] for s in slots), default=None)
        first = {}
        for i,s in enumerate(slots):
            if s["tier"] == tier:
                first.setdefault(s["key"], i)
        keys = list(first)
        values = {v["key"]:v["score"] for v in row["verifications"]}
        union = False
        for ep in ("materialized", "guarded"):
            labels = {}
            for key, i in first.items():
                s = slots[i]
                text = s["text"]
                guarded = ep == "guarded" and not row["executions"][text]["conservative"]
                labels[key] = ("text", text) if tier == 0 or guarded else ("result", s["result"])
            outsiders = [k for k in keys if labels[k] != labels[keys[0]]]
            triggered = len(keys) >= 3 and len(outsiders) == 1
            gain = 0
            tally = stats[ep,db]
            tally["arrivals"] += 1
            if triggered:
                union = True
                outsider, = outsiders
                changed = [outsider] + [k for k in keys if k != outsider]
                reference = max(keys, key=lambda k:(values[k], -first[k]))
                old, old_is_outsider = certified_cost(keys, outsider, values, first)
                new, new_is_outsider = certified_cost(changed, outsider, values, first)
                assert new_is_outsider == old_is_outsider == (reference == outsider)
                gain = old - new
                assert gain >= -1
                if all(v == 0 for v in values.values()):
                    assert gain == keys.index(outsider)
                if values[outsider] == 0:
                    assert new == 1
                tally.update(triggers=1, saved=max(0,gain), extra=max(0,-gain),
                             source=old, policy=new, better=gain>0, tied=gain==0,
                             worse=gain<0, all_zero=all(v==0 for v in values.values()),
                             outsider_zero=values[outsider]==0)
                tally[f"trigger_delta_{gain}"] += 1
                pattern = ("all_zero" if all(v == 0 for v in values.values()) else
                           "outsider_zero_some_other_positive" if values[outsider] == 0 else
                           "outsider_positive")
                tally[f"net_in_{pattern}"] += gain
                tally[f"wins_in_{pattern}"] += int(gain > 0)
            if pairs:
                published=pairs[q]["endpoints"][ep]
                assert (triggered, gain) == (published["trigger"],published["delta"])
                if triggered:
                    assert (old,new) == (published["source_calls"],published["new_calls"])
            effects[ep][q] = gain
        assert set(values) == (set(keys) if union else set())
    for ep in ("materialized","guarded"):
        by_db={db:dict(t) for (name,db),t in stats.items() if name==ep}
        total=Counter()
        for t in by_db.values():
            total.update(t)
        total["net"]=total["saved"]-total["extra"]
        total["net_without_largest_win"]=total["net"]-max(effects[ep].values(),default=0)
        print(json.dumps({"endpoint":ep,"totals":total,"databases":by_db,
                          "cluster_ci":cluster_intervals(by_db)},sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger",type=Path)
    parser.add_argument("--paired",type=Path)
    args=parser.parse_args()
    rows=load_ledger(args.ledger)
    pairs={r["q"]:r for r in json.loads(args.paired.read_bytes())} if args.paired else {}
    review(rows,pairs)
