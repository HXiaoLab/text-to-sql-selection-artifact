"""Post-hoc subgroup diagnostic on the frozen GradeSQL-Spider panel."""
from collections import Counter, defaultdict
from pathlib import Path
import json

EVIDENCE = Path(__file__).resolve().parents[2] / "pvldb-artifact/new/gradesql-7b/evidence"


def stop_cost(order, labels, scores):
    """Read in the proposed order. Ties always follow the original slot order."""
    known = {}
    for cost in range(len(order) + 1):
        lower = [known.get(i, 0) for i in range(len(order))]
        possible_outputs = set()
        for i in range(len(order)):
            favorable = lower.copy()
            if i not in known:
                favorable[i] = 1
            winner = max(range(len(order)), key=favorable.__getitem__)
            possible_outputs.add(labels[winner])
        if len(possible_outputs) == 1:
            return cost
        next_key = order[cost]
        known[next_key] = scores[next_key]
    raise AssertionError("Exhaustive execution must give a single result.")


def review():
    ledger = json.loads((EVIDENCE / "ledger.json").read_bytes())
    paired = {r["q"]: r for r in json.loads((EVIDENCE / "paired.json").read_bytes())}
    totals = defaultdict(Counter)
    for q in ledger:
        scores = {v["key"]: v["score"] for v in q["verifications"]}
        tier = max(slot["tier"] for slot in q["slots"])
        reps = {}
        for s in q["slots"]:
            if s["tier"] == tier:
                reps.setdefault(s["key"], s)
        leading = list(reps.values())
        values = [scores[s["key"]] for s in leading]
        source_order = list(range(len(leading)))
        for guard in (False, True):
            labels = [
                ("text", s["text"]) if guard and not q["executions"][s["text"]]["conservative"]
                else ("result", s["result"]) for s in leading
            ]
            outsiders = [i for i, y in enumerate(labels) if y != labels[0]]
            gated = len(leading) >= 3 and len(outsiders) == 1
            if gated:
                first, = outsiders
                order = [first] + [i for i in source_order if i != first]
            else:
                order = source_order
            row = paired[q["q"]]
            paid = row["strict_result_paid" if guard else "result_paid"]
            optimum = row["strict_result_minimum" if guard else "result_minimum"]
            assert stop_cost(source_order, labels, values) == paid
            actual = stop_cost(order, labels, values)
            assert optimum <= actual
            c = totals[(q["role"], guard)]
            c.update(n=1, gated=gated, gated_oracle=(paid-optimum)*gated,
                     better=actual<paid, worse=actual>paid,
                     saved=max(0, paid-actual), extra=max(0, actual-paid),
                     source=paid, rule=actual, oracle=optimum)
    return totals


if __name__ == "__main__":
    for (panel, guard), data in review().items():
        print(panel, "guarded" if guard else "materialized", dict(data))
