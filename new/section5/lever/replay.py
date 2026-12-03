"""Offline replay of the frozen six-rule LEVER menu. Python 3.10+, standard library."""
import csv
import gzip
import hashlib
import importlib.util
import json
import math
import struct
import sys
from collections import defaultdict
import os
from pathlib import Path

HERE = Path(os.environ["SQL_IDENTITY_OUTPUT"])
ARTIFACT = Path(os.environ["SQL_IDENTITY_ARTIFACT"])
TAPE = ARTIFACT / "tapes" / "lever.jsonl.gz"
TAPE_SHA = "4ccae1bfb7c9932879fd903fc2e8ea045a1cb685ed1577941ff36e2887e00dac"
RULES = ("prior", "source", "G-challenger", "R-challenger", "G-minority", "R-minority")
CONTRACTS = ("G", "R")


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def twice_ulp(x):
    bits = struct.unpack("<I", struct.pack("<f", x))[0]
    return 2 * (struct.unpack("<f", struct.pack("<I", bits + 1))[0] - x)


class Visible:
    """Static inputs available to all ordering rules before any score purchases."""
    def __init__(self, question):
        slots = question["slots"]
        self.keys = question["tokens"]
        self.prior = [f32(s["prior"]) for s in slots]
        self.members = defaultdict(list)
        for j, key in enumerate(self.keys):
            self.members[key].append(j)
        text = [s["sha"] for s in slots]
        result = [("answer", s["ord"])
                  if s["status"] == "ok" and not s["volatile"] and not s["unordered_limit"]
                  else ("text", s["sha"]) for s in slots]
        self.labels = {"G": result, "R": text}
        self.source = list(range(len(slots)))
        self.high_first = sorted(self.source, key=lambda i: (-self.prior[i], i))

    def viable(self, observed):
        incumbent = max(observed, key=lambda j: (observed[j], -j), default=None)
        floor = (-math.inf, -len(self.keys)) if incumbent is None else (observed[incumbent], -incumbent)
        viable = [] if incumbent is None else [incumbent]
        for members in self.members.values():
            if members[0] in observed:
                continue
            top = max(self.prior[j] for j in members)
            eps = math.inf if incumbent is None else twice_ulp(max(abs(floor[0]), abs(top)))
            earliest_bound = -math.inf
            for j in members:
                bound = self.prior[j]
                if bound > earliest_bound and top - bound <= eps and (bound, -j) > floor:
                    viable.append(j)
                earliest_bound = max(earliest_bound, bound)
        return incumbent, viable

    def next_slot(self, rule, viable, incumbent, observed):
        if rule == "prior" or rule == "source":
            order = self.high_first if rule == "prior" else self.source
            return next(i for i in order if i not in observed)
        klass, strategy = rule.split("-")
        labels = self.labels[klass]
        unseen = [j for j in viable if j != incumbent]
        reference = None
        if strategy == "minority":
            groups = defaultdict(list)
            for j in viable:
                groups[labels[j]].append(j)

            def group_rank(group):
                unique_keys = len({self.keys[j] for j in group})
                top = max((observed.get(j, self.prior[j]), -j) for j in group)
                return unique_keys, top

            leading_group = max(groups.values(), key=group_rank)
            reference = labels[leading_group[0]]
        elif incumbent is not None:
            reference = labels[incumbent]
        contenders = [j for j in unseen if labels[j] != reference]
        return max(contenders or unseen, key=lambda j: (self.prior[j], -j))


def serve(view, rule, purchase):
    """One purchase path, with the earliest stopping prefix recorded for each contract."""
    observed = {}
    decisions = {}
    trace = []
    while len(decisions) != len(CONTRACTS):
        incumbent, viable = view.viable(observed)
        output = min(viable)
        for contract, labels in view.labels.items():
            if contract not in decisions and all(labels[j] == labels[output] for j in viable):
                decisions[contract] = (len(trace), output)
        if len(decisions) == len(CONTRACTS):
            break
        chosen = view.next_slot(rule, viable, incumbent, observed)
        key = view.keys[chosen]
        assert chosen not in observed
        logp = purchase(key)
        trace.append(chosen)
        for j in view.members[key]:
            observed[j] = f32(view.prior[j] + logp)
    assert decisions["G"][0] <= decisions["R"][0]
    return decisions, trace


def published_code():
    sys.dont_write_bytecode = True
    path = ARTIFACT / "policies" / "individual.py"
    spec = importlib.util.spec_from_file_location("published_lever", path)
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    return native


def replay(question, native):
    view = Visible(question)
    score_by_key = {key: question["slots"][members[0]]["logyes"]
                    for key, members in view.members.items()}
    assert all(math.isfinite(v) and v <= 0 for v in score_by_key.values())
    scores = [f32(view.prior[j] + score_by_key[key]) for j, key in enumerate(view.keys)]
    winner = max(view.source, key=lambda j: (scores[j], -j))
    row = dict(question=question["question"], database=question["cluster"],
               slots=len(view.keys), keys=len(view.members), exhaustive_slot=winner)
    for rule in RULES:
        decisions, trace = serve(view, rule, score_by_key.__getitem__)
        for contract, (bill, slot) in decisions.items():
            labels = view.labels[contract]
            assert labels[slot] == labels[winner]
            assert view.labels["G"][slot] == view.labels["G"][winner]
            row[f"{rule}/{contract}"] = bill
            row[f"{rule}/{contract}/slot"] = slot
            if rule in {"prior", "source"}:
                def archived(j):
                    return score_by_key[view.keys[j]]
                native_slot, native_trace = native.shared(view.labels["R"], view.labels["G"], view.prior,
                                                          view.keys, archived, contract, rule)
                assert (native_slot, native_trace) == (slot, trace[:bill])
    return row


def totals(rows):
    return {rule: {c: sum(q[f"{rule}/{c}"] for q in rows) for c in CONTRACTS}
            for rule in RULES}


def select(cost):
    def winners(key):
        best = min(key(cost[rule]) for rule in RULES)
        return [rule for rule in RULES if key(cost[rule]) == best]
    return {"G": winners(lambda x: x["G"]), "R": winners(lambda x: x["R"]),
            "common": winners(lambda x: x["G"] + x["R"])}


def compare(rows, training, counts):
    winners = select(training)
    left = {c: winners[c][0] for c in CONTRACTS}
    common = winners["common"][0]
    out = {"minimizers_on_training": winners, "questions": len(rows)}
    g, r = left["G"], left["R"]
    out["test_matrix"] = {c: {rule: counts[rule][c] for rule in dict.fromkeys([g, r, common, "prior"])}
                          for c in CONTRACTS}
    out["equal_mix_calls"] = {"specialists": counts[g]["G"] + counts[r]["R"],
                              "common": sum(counts[common].values()), "prior": sum(counts["prior"].values())}
    for contract, other in (("G", "R"), ("R", "G")):
        diff = [q[f"{left[other]}/{contract}"] - q[f"{left[contract]}/{contract}"] for q in rows]
        out[f"{contract}_transfer"] = {"excess_calls": sum(diff), "higher": sum(x > 0 for x in diff),
                                       "same": diff.count(0), "lower": sum(x < 0 for x in diff)}
    return out


def summarize(rows):
    all_costs = totals(rows)
    clustered = defaultdict(list)
    for q in rows:
        clustered[q["database"]].append(q)
    folds = {}
    for db, test in sorted(clustered.items()):
        counts = totals(test)
        train = {rule: {c: all_costs[rule][c] - counts[rule][c] for c in CONTRACTS} for rule in RULES}
        folds[db] = compare(test, train, counts)
    menu_oracle = {c: sum(min(q[f"{rule}/{c}"] for rule in RULES) for q in rows) for c in CONTRACTS}
    oracle_common = sum(min(sum(q[f"{rule}/{c}"] for c in CONTRACTS) for rule in RULES) for q in rows)
    fold_totals = {}
    for k in ("equal_mix_calls", "G_transfer", "R_transfer"):
        fold_totals[k] = {
            field: sum(f[k][field] for f in folds.values()) for field in next(iter(folds.values()))[k]}
    return dict(arrivals=len(rows), slots=sum(q["slots"] for q in rows), databases=len(clustered),
                rules=list(RULES), totals=all_costs, all_rows=compare(rows, all_costs, all_costs),
                row_menu_oracle=menu_oracle, row_common_menu_oracle=oracle_common,
                folds=folds, fold_totals=fold_totals)


def main():
    assert hashlib.sha256(TAPE.read_bytes()).hexdigest() == TAPE_SHA
    native = published_code()
    with gzip.open(TAPE, "rt") as f:
        rows = [replay(json.loads(line), native) for line in f]
    summary = summarize(rows)
    assert (summary["arrivals"], summary["slots"], summary["databases"]) == (1032, 19358, 20)
    assert summary["totals"]["prior"] == {"G": 2176, "R": 2786}
    with (HERE / "questions.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (HERE / "results.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
