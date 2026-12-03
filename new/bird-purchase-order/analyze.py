"""Replay the frozen singleton-first rule from the full ordered numeric ledger.

Usage: python analyze.py ledger.json output_directory
Inputs contain all slots/executions, and all leading scores on union triggers only.
Outputs are paired.json (one record per arrival) and summary.json.
"""
import argparse
import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path

ENDPOINTS = ("materialized", "guarded")
DRAWS = 20_000
SEED = 61201


def representatives(row):
    slots = row["slots"]
    tier = max((s["tier"] for s in slots), default=None)
    first = {}
    for i, slot in enumerate(slots):
        if slot["tier"] == tier:
            first.setdefault(slot["key"], i)
    return tier, first


def output_labels(row, first, endpoint):
    labels = {}
    for key, i in first.items():
        slot = row["slots"][i]
        opaque = slot["tier"] == 0 or (
            endpoint == "guarded" and not row["executions"][slot["text"]]["conservative"]
        )
        labels[key] = ("text", slot["text"]) if opaque else ("result", slot["result"])
    return labels


def purchase_order(labels):
    keys = list(labels)
    if len(keys) >= 3:
        others = [k for k in keys if labels[k] != labels[keys[0]]]
        if len(others) == 1:
            singleton = others[0]
            return singleton, [singleton] + [k for k in keys if k != singleton]
    return None, keys


def feasible_winners(keys, paid):
    # A key has its most favorable chance when its own unknown score is one
    # and every other unknown is zero. max() preserves the native tie order.
    lower = {k: paid.get(k, 0) for k in keys}
    winners = set()
    for candidate in keys:
        vals = lower.copy()
        vals[candidate] = paid.get(candidate, 1)
        winners.add(max(keys, key=vals.__getitem__))
    return winners


def slot_vertex_winners(slots, tier, paid, keys):
    # Independent enumeration on all native slot positions, including duplicates.
    # Box vertices suffice: any winning unknown can move up to one and all its
    # unpaid competitors down to zero, preserving the same winner.
    unpaid = [k for k in keys if k not in paid]
    eligible = [(i, s["key"]) for i, s in enumerate(slots) if s["tier"] == tier]
    winners = set()
    for vertex in product((0, 1), repeat=len(unpaid)):
        completion = dict(paid)
        completion.update(zip(unpaid, vertex))
        _, winning_key = max(eligible, key=lambda pair: (completion[pair[1]], -pair[0]))
        winners.add(winning_key)
    return winners


def serve(row, first, tier, labels, order, scores, reference):
    paid = {}
    for n in range(len(order) + 1):
        possible = feasible_winners(first, paid)
        assert possible == slot_vertex_winners(row["slots"], tier, paid, first)
        assert reference in possible
        if len({labels[k] for k in possible}) == 1:
            chosen = min(possible, key=first.__getitem__)
            assert labels[chosen] == labels[reference]
            return n, first[chosen]
        k = order[n]
        paid[k] = scores[k]
    raise AssertionError("No certificate after complete acquisition")


def replay(row):
    tier, first = representatives(row)
    sources = list(first)
    slots = row["slots"]
    labels = {ep: output_labels(row, first, ep) for ep in ENDPOINTS}
    orders = {ep: purchase_order(labels[ep]) for ep in ENDPOINTS}
    union = any(singleton is not None for singleton, _ in orders.values())
    observed = {v["key"]: v["score"] for v in row["verifications"]}
    assert len(observed) == len(row["verifications"])
    assert set(observed) == (set(first) if union else set()), row["q"]
    assert all(math.isfinite(v) and 0 <= v <= 1 for v in observed.values())

    reference_slot = None
    if union:
        reference_slot = max(
            (i for i, s in enumerate(slots) if s["tier"] == tier),
            key=lambda i: (observed[slots[i]["key"]], -i),
        )
        reference = slots[reference_slot]["key"]
        assert first[reference] == reference_slot
    out = dict(q=row["q"], family=row["family"], panel=row.get("role", "external"),
               leading_tier=tier, union_trigger=union, original_slots=len(slots),
               source_order=sources, representative_slots=list(first.values()),
               scores_in_source_order=[observed.get(k) for k in sources],
               reference_slot=reference_slot, endpoints={})
    for ep in ENDPOINTS:
        singleton, order = orders[ep]
        triggered = singleton is not None
        status = "union_measured" if union else "structural_identical_order"
        delta = 0
        old_n = new_n = old_slot = new_slot = exact = None
        if union:
            old_n, old_slot = serve(row, first, tier, labels[ep], sources, observed, reference)
            new_n, new_slot = serve(row, first, tier, labels[ep], order, observed, reference)
            delta = old_n - new_n
            exact = True
        elif not sources or len(set(labels[ep].values())) == 1:
            # Zero calls follows from the input labels alone. No score or native
            # winning slot was observed even in this case.
            status = "structural_zero_calls"
            old_n = new_n = 0

        all_zero = all(s == 0 for s in observed.values()) if triggered else None
        singleton_score = observed[singleton] if triggered else None
        if triggered:
            assert delta >= -1
            if all_zero:
                assert delta == sources.index(singleton)
        else:
            assert delta == 0
        out["endpoints"][ep] = dict(
            labels_in_source_order=[labels[ep][k] for k in sources], trigger=triggered,
            singleton_key=singleton, singleton_score=singleton_score, all_zero=all_zero,
            new_order=order, cost_status=status, source_calls=old_n, new_calls=new_n,
            source_slot=old_slot, new_slot=new_slot, exact_delivery_checked=exact,
            delta=delta,
        )
    return out


def ratio(num, denom):
    return num / denom if denom else None


def effects(endpoints):
    deltas = [e["delta"] for e in endpoints]
    n = len(endpoints)
    triggered = [e for e in endpoints if e["trigger"]]
    nt = len(triggered)
    total = sum(deltas)
    return dict(
        arrivals=n, triggers=nt, trigger_fraction=ratio(nt, n),
        net_calls=total, net_per_trigger=ratio(total, nt), net_per_100=ratio(100 * total, n),
        gross_saved=sum(max(0, d) for d in deltas), gross_added=sum(max(0, -d) for d in deltas),
        better=sum(d > 0 for d in deltas), equal=sum(d == 0 for d in deltas),
        worse=sum(d < 0 for d in deltas), triggered_equal=sum(e["delta"] == 0 for e in triggered),
        signed_histogram=dict(sorted(Counter(deltas).items())),
        trigger_signed_histogram=dict(sorted(Counter(e["delta"] for e in triggered).items())),
        worst_loss=max((max(0, -d) for d in deltas), default=0),
        largest_win=max((max(0, d) for d in deltas), default=0),
        all_zero_triggers=sum(e["all_zero"] for e in triggered),
        all_zero_fraction_of_triggers=ratio(sum(e["all_zero"] for e in triggered), nt),
        singleton_zero_triggers=sum(e["singleton_score"] == 0 for e in triggered),
        source_calls_on_triggers=sum(e["source_calls"] for e in triggered),
        new_calls_on_triggers=sum(e["new_calls"] for e in triggered),
        cost_status_counts=dict(sorted(Counter(e["cost_status"] for e in endpoints).items())),
    )


def effect_rates(n, t, d):
    return dict(arrivals=n, triggers=t, net_calls=d, trigger_fraction=ratio(t, n),
                net_per_trigger=ratio(d, t), net_per_100=ratio(100*d, n))


def interval(values):
    if not values:
        return None
    values.sort()

    def quantile(p):
        x = p * (len(values) - 1)
        j = math.floor(x)
        return values[j] + (x - j) * (values[math.ceil(x)] - values[j])

    return [quantile(.025), quantile(.975)]


def bootstrap(by_db):
    groups = [(s["arrivals"], s["triggers"], s["net_calls"]) for _, s in sorted(by_db.items())]
    rng = random.Random(SEED)
    incidence, conditional, unconditional = [], [], []
    for _ in range(DRAWS):
        sample = rng.choices(groups, k=len(groups))
        n, t, d = map(sum, zip(*sample))
        incidence.append(t / n)
        unconditional.append(100 * d / n)
        if t:
            conditional.append(d / t)
    return dict(unit="database", weighting="ratio of pooled counts from whole sampled databases",
                draws=DRAWS, seed=SEED, interval="percentile 95%, linear interpolation",
                undefined_conditional=DRAWS-len(conditional), trigger_fraction=interval(incidence),
                net_per_trigger=interval(conditional), net_per_100=interval(unconditional))


def summarize(paired, ep):
    endpoints = [r["endpoints"][ep] for r in paired]
    by_db = defaultdict(list)
    for row, e in zip(paired, endpoints):
        by_db[row["family"]].append(e)
    groups = {db: effects(rows) for db, rows in sorted(by_db.items())}
    totals = effects(endpoints)
    n, t, d = totals["arrivals"], totals["triggers"], totals["net_calls"]
    omitted = {}
    for db, g in groups.items():
        omitted[db] = effect_rates(n-g["arrivals"], t-g["triggers"], d-g["net_calls"])
    # If there are ties, omission of any one tied positive gain gives the same rates.
    largest = totals["largest_win"]
    ids = [r["q"] for r, e in zip(paired, endpoints) if largest > 0 and e["delta"] == largest]
    diagnostic_groups = {
        "all_zero": [e for e in endpoints if e["trigger"] and e["all_zero"]],
        "singleton_zero_others_positive": [e for e in endpoints if e["trigger"]
                                          and e["singleton_score"] == 0 and not e["all_zero"]],
        "singleton_positive": [e for e in endpoints if e["trigger"] and e["singleton_score"] > 0],
    }
    diag = {name: effects(group) for name, group in diagnostic_groups.items()}
    assert sum(g["arrivals"] for g in diag.values()) == t
    assert sum(g["net_calls"] for g in diag.values()) == d
    return dict(**totals, databases=len(groups), databases_with_triggers=sum(g["triggers"] > 0
                for g in groups.values()), by_database=groups, cluster_bootstrap=bootstrap(groups),
                by_trigger_score_group=diag, leave_one_database_out=omitted,
                remove_one_largest_win=dict(tied_question_ids=ids,
                    remaining=effect_rates(n-1, t-1, d-largest) if ids else None))


def external_frame(ledger):
    path = Path(__file__).with_name("roster.jsonl")
    contents = path.read_bytes()
    assert hashlib.sha256(contents).hexdigest() == "02b42c925f8e907e136e5bb3e116b893e5a817e7ed2d2f4f70c39f954bfbdf98"
    roster = [json.loads(line) for line in contents.splitlines()]
    prior = set(json.loads(path.with_name("prior600.json").read_bytes()))
    assert len(roster) == len(ledger) == 1534 and len(prior) == 600
    for pos, (r, declared) in enumerate(zip(ledger, roster, strict=True)):
        assert r["q"] == declared["q"] == pos and r["family"] == declared["family"]
        assert r["prior600"] == declared["prior600"] == (pos in prior)
        assert [r["executions"][s["text"]]["sql_hash"] for s in r["slots"]] == declared["slots_sha256"]
        inputs = {i["key"]: i for i in r["inputs"]}
        for v in r["verifications"]:
            assert v["hash"] == inputs[v["key"]]["hash"]
            assert v["tokens"] == inputs[v["key"]]["tokens"]
    return prior


def analyze(ledger, output):
    assert ledger and len({r["q"] for r in ledger}) == len(ledger)
    paired = [replay(row) for row in ledger]
    panels = {r["panel"] for r in paired}
    assert len(panels) == 1, "Analyze each panel separately"
    summary = dict(panel=next(iter(panels)), arrivals=len(paired),
                   databases=len({r["family"] for r in paired}),
                   union_trigger_arrivals=sum(r["union_trigger"] for r in paired),
                   acquired_scores=sum(len(r["verifications"]) for r in ledger),
                   endpoints={ep: summarize(paired, ep) for ep in ENDPOINTS})
    if panels == {"external"}:
        prior = external_frame(ledger)
        subsets = {
            "previously_enrolled_600": [r for r in paired if r["q"] in prior],
            "remaining_934": [r for r in paired if r["q"] not in prior],
            "omit_formula_1_and_european_football_2": [
                r for r in paired if r["family"] not in {"formula_1", "european_football_2"}
            ],
        }
        summary["prespecified_sensitivities"] = {
            name: {ep: summarize(subset, ep) for ep in ENDPOINTS}
            for name, subset in subsets.items()
        }
    output.mkdir(parents=True, exist_ok=True)
    for name, value in [("paired", paired), ("summary", summary)]:
        (output / (name + ".json")).write_text(json.dumps(value, indent=2, sort_keys=True,
                                         allow_nan=False) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    result = analyze(json.loads(args.ledger.read_bytes()), args.output_directory)
    for endpoint, data in result["endpoints"].items():
        print(endpoint, {k: data[k] for k in ("arrivals", "triggers", "gross_saved",
                                              "gross_added", "net_per_trigger", "net_per_100")})
