"""Replay the BIRD position controls. Requires Python 3.10+ and enabled assertions."""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
ARTIFACT = HERE.parent / "bird-purchase-order"
if not ARTIFACT.is_dir():
    ARTIFACT = HERE.parents[1] / "reports/sql-answer-identity/pvldb-artifact/new/bird-purchase-order"
sys.path.insert(0, str(ARTIFACT))
import analyze
import judge

ENDPOINTS = ("materialized", "guarded")
CONTROLS = ("source", "last", "uniform_nonfirst", "uniform_all")
DRAWS = 10_000
SEED = 20261202


def json_number(value):
    if isinstance(value, Fraction):
        if value.denominator == 1:
            return value.numerator
        return str(value)
    raise TypeError(value)


def input_bytes(name):
    blob = (ARTIFACT / name).read_bytes()
    signatures = dict(line.split("  ")[::-1] for line in (ARTIFACT / "SHA256SUMS").read_text().splitlines())
    assert hashlib.sha256(blob).hexdigest() == signatures[name], name
    return blob


def reconstruct():
    for name in ("evidence/capture-stage.json", "evidence/capture.json.gz", "evidence/scores.json",
                 "judge.py", "analyze.py", "roster.jsonl", "evidence/fidelity.json"):
        input_bytes(name)
    frozen = json.loads(gzip.decompress(input_bytes("evidence/paired.json.gz")))
    catalog = json.loads(gzip.decompress(input_bytes("evidence/catalog.json.gz")))
    raw = judge.load_ledger(ARTIFACT / "evidence")
    analyze.external_frame(raw)
    native = json.loads(input_bytes("evidence/fidelity.json"))["decisions"]
    native = {x["q"]: x["original_winner"] for x in native}
    ledger = []
    for row, pair, seal in zip(raw, frozen, catalog, strict=True):
        assert row["q"] == pair["q"] == seal["q"]
        tier, first = analyze.representatives(row)
        keys = list(first)
        assert keys == pair["source_order"] == seal["source"]
        scores = {v["key"]: v["score"] for v in row["verifications"]}
        assert set(scores) == (set(keys) if pair["union_trigger"] else set())
        winner = max(keys, key=lambda k: (scores[k], -first[k])) if scores else None
        if scores:
            assert first[winner] == pair["reference_slot"] == native[row["q"]]
        for endpoint in ENDPOINTS:
            orig = pair["endpoints"][endpoint]
            labels = analyze.output_labels(row, first, endpoint)
            outsider, promoted = analyze.purchase_order(labels)
            assert (outsider, promoted) == (seal["endpoints"][endpoint]["singleton"], orig["new_order"])
            assert promoted == seal["endpoints"][endpoint]["order"]
            triggered = outsider is not None
            assert triggered == orig["trigger"]
            out = dict(q=row["q"], db=row["family"], endpoint=endpoint, trigger=triggered,
                       status=orig["cost_status"], m=len(keys))
            if not triggered:
                assert keys == promoted and orig["delta"] == 0
                if scores:
                    calls, slot = analyze.serve(row, first, tier, labels, keys, scores, winner)
                    assert calls == orig["source_calls"] == orig["new_calls"]
                    assert labels[row["slots"][slot]["key"]] == labels[winner]
                else:
                    assert not orig["exact_delivery_checked"]
                    if len(set(labels.values())) <= 1:
                        assert orig["source_calls"] == orig["new_calls"] == 0
                    else:
                        assert orig["source_calls"] is orig["new_calls"] is None
                out["common_calls"] = orig["source_calls"]
                ledger.append(out)
                continue
            costs = []
            for key in keys:
                order = [key] + [k for k in keys if k != key]
                count, singleton_wins = judge.certified_cost(order, outsider, scores, first)
                checked, slot = analyze.serve(row, first, tier, labels, order, scores, winner)
                assert (count, singleton_wins) == (checked, winner == outsider)
                assert labels[row["slots"][slot]["key"]] == labels[winner]
                costs.append(count)
            index = keys.index(outsider)
            assert (costs[0], costs[index]) == (orig["source_calls"], orig["new_calls"])
            assert costs[0] - costs[index] == orig["delta"]
            assert index > 0 and index + 1 <= len(keys) <= 8
            out.update(j=index + 1, all_zero=all(v == 0 for v in scores.values()),
                       singleton_score=scores[outsider], singleton_wins=winner == outsider,
                       promotion_costs=costs, bills=dict(source=costs[0], last=costs[-1],
                       singleton=costs[index], uniform_nonfirst=Fraction(sum(costs[1:]), len(costs)-1),
                       uniform_all=Fraction(sum(costs), len(costs))))
            if out["all_zero"]:
                assert costs[0] == index+1 and costs[index] == 1
            ledger.append(out)
    assert len(ledger) == 3068 and len(native) == 180
    return ledger


def gain(row, control):
    return row["bills"][control] - row["bills"]["singleton"] if row["trigger"] else 0


def metrics(rows, control):
    values = [gain(r, control) for r in rows]
    triggered = [r for r in rows if r["trigger"]]
    n, t, net = len(rows), len(triggered), sum(values)
    return dict(arrivals=n, triggers=t, net=net, per_trigger=Fraction(net, t) if t else None,
                per_100=Fraction(100*net, n) if n else None,
                gain=sum(max(v,0) for v in values), loss=sum(max(-v,0) for v in values),
                better=sum(v>0 for v in values), worse=sum(v<0 for v in values),
                tied=sum(v==0 for v in values), singleton_on_triggers=sum(r["bills"]["singleton"] for r in triggered),
                control_on_triggers=sum(r["bills"][control] for r in triggered))


def rates(net, n, t):
    return dict(net=net, arrivals=n, triggers=t, per_100=Fraction(net*100, n),
                per_trigger=Fraction(net, t) if t else None)


def cluster(groups):
    # 840 is divisible by every allowed draw denominator, 1..8.
    blocks = [(m["arrivals"], m["triggers"], int(m["net"]*840)) for m in groups.values()]
    assert all(block[2] == m["net"]*840 for block,m in zip(blocks, groups.values()))
    rng = random.Random(SEED)
    cond, full = [], []
    for _ in range(DRAWS):
        n, t, scaled = map(sum, zip(*rng.choices(blocks, k=len(blocks))))
        full.append(Fraction(100*scaled, 840*n))
        if t:
            cond.append(Fraction(scaled, 840*t))
    def interval(values):
        values.sort()
        return [values[math.ceil(len(values)*p/40)-1] for p in (1,39)] if values else None
    return dict(per_100=interval(full), per_trigger=interval(cond), undefined=DRAWS-len(cond))


def random_draw_effects(rows, control):
    counts = Counter()
    for row in rows:
        draws = row["promotion_costs"][(1 if control=="uniform_nonfirst" else 0):]
        for bill in draws:
            counts[bill-row["bills"]["singleton"]] += Fraction(1,len(draws))
    assert sum(counts.values()) == len(rows)
    return dict(by_signed_delta=dict(sorted(counts.items())),
                better=sum(v for k,v in counts.items() if k>0), tied=counts[0],
                worse=sum(v for k,v in counts.items() if k<0),
                gross_saved=sum(k*v for k,v in counts.items() if k>0),
                gross_added=sum(-k*v for k,v in counts.items() if k<0))


def describe(rows, control):
    triggers = [r for r in rows if r["trigger"]]
    total = metrics(rows, control)
    groups = {db:metrics([r for r in rows if r["db"]==db], control)
              for db in sorted({r["db"] for r in rows})}
    leave = {db:rates(total["net"]-g["net"], total["arrivals"]-g["arrivals"],
                      total["triggers"]-g["triggers"]) for db,g in groups.items()}
    position = lambda r: "last" if r["j"]==r["m"] else "interior"
    score = lambda r: "all_zero" if r["all_zero"] else "nonzero"
    strata = {s:metrics([r for r in triggers if s in (
                position(r), score(r), position(r)+"_"+score(r),
                "equal_bills" if gain(r,control)==0 else "unequal_bills")], control)
              for s in ["last","interior","all_zero","nonzero","last_all_zero","last_nonzero",
                        "interior_all_zero","interior_nonzero","equal_bills","unequal_bills"]}
    largest = max(gain(r,control) for r in triggers)
    smallest = min(gain(r,control) for r in triggers)
    out = dict(all=total, triggered=metrics(triggers, control), by_database=groups, by_trigger_stratum=strata,
               db_bootstrap=cluster(groups), leave_one_database_out=leave)
    for name,delta in (("largest",largest),("smallest",smallest)):
        out["delete_one_"+name]=dict(q=[r["q"] for r in triggers if gain(r,control)==delta], delta=delta,
                                     remaining=rates(total["net"]-delta,len(rows)-1,len(triggers)-1))
    if control.startswith("uniform"):
        out["expected_draw_effects_on_triggers"]=random_draw_effects(triggers,control)
    return out


def weighted_bills(rows):
    # Descriptive sensitivity only. seconds are the fixed archived acquisition
    # charges of individual inputs, never a runtime observation of a new order.
    scores = json.loads(input_bytes("evidence/scores.json"))
    by_q = {x["q"]:{v["key"]:v for v in x["verifications"]} for x in scores}
    catalog = json.loads(gzip.decompress(input_bytes("evidence/catalog.json.gz")))
    out = {}
    for field in ("tokens", "seconds"):
        totals = Counter()
        equal_count = 0
        for r in rows:
            if not r["trigger"]:
                continue
            keys = catalog[r["q"]]["source"]
            weights = [Fraction(str(by_q[r["q"]][k][field])) for k in keys]
            equal_count += len(set(weights)) == 1
            weighted = []
            for i,n in enumerate(r["promotion_costs"]):
                order = [i] + [j for j in range(len(keys)) if i != j]
                weighted.append(sum(weights[j] for j in order[:n]))
            totals.update(source=weighted[0], last=weighted[-1], singleton=weighted[r["j"]-1],
                          uniform_nonfirst=sum(weighted[1:])/(len(weighted)-1),
                          uniform_all=sum(weighted)/len(weighted))
        out[field]=dict(bills=dict(totals), triggers_with_equal_key_prices=equal_count,
                        control_minus_singleton={c:totals[c]-totals["singleton"] for c in CONTROLS})
    return out


def run(dest):
    assert __debug__
    rows = reconstruct()
    summary = dict(method=dict(seed=SEED, draws=DRAWS, units="database", contrasts="control minus singleton"))
    for ep in ENDPOINTS:
        frame = [r for r in rows if r["endpoint"] == ep]
        stats = {c:describe(frame,c) for c in CONTROLS}
        stats["archived_key_price_sensitivity"] = weighted_bills(frame)
        stats["status_counts"] = dict(Counter(r["status"] for r in frame))
        stats["independently_checked_trigger_orders"] = sum(r["m"] for r in frame if r["trigger"])
        summary[ep] = stats
    assert [summary[ep]["source"]["all"]["net"] for ep in ENDPOINTS] == [107,57]
    assert [summary["guarded"]["source"]["by_trigger_stratum"][k]["net"] for k in ["all_zero","nonzero"]] == [44,13]
    # Compare the two endpoints' source bills only where both trigger.
    shared = [[r for r in rows if r["endpoint"]==ep] for ep in ENDPOINTS]
    pairs = [(a,b) for a,b in zip(*shared, strict=True) if a["trigger"] and b["trigger"]]
    assert len(pairs)==61
    summary["shared_trigger_source_bill_strata"] = {}
    for same in (False,True):
        subset = [(a,b) for a,b in pairs if (a["bills"]["source"]==b["bills"]["source"])==same]
        summary["shared_trigger_source_bill_strata"]["equal" if same else "unequal"] = {
            ep:{c:metrics([pair[i] for pair in subset],c) for c in CONTROLS} for i,ep in enumerate(ENDPOINTS)}
    dest.mkdir(parents=True, exist_ok=True)
    (dest/"arrivals.jsonl").write_text("".join(json.dumps(r,sort_keys=True,default=json_number,separators=(",",":"))+"\n" for r in rows))
    (dest/"summary.json").write_text(json.dumps(summary,sort_keys=True,indent=2,default=json_number)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    run(parser.parse_args().output)
