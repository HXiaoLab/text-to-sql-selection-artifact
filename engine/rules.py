"""Selection rule controls. Inputs are shared judgments, not other systems' models."""

from collections import Counter, defaultdict
from itertools import combinations, product
from math import prod

import pandas as pd
from files import wins, writecsv
from orders import JUDGES, matrix
from replay import _winner


def decide(ids, groups, votes, k, *, frequency=None, split=False):
    """Cross-group games in source order, with fixed group representatives if supplied.

    All unread games join *different* groups. Thus the best outsider can
    still beat every member of the leader's group exactly when its ceiling
    beats their largest current score. All pending cross-group games can
    be awarded away from this group at once. Ties include the rule's
    secondary priorities. Scores are never rounded.
    """
    ids = sorted(ids)
    mult = {i: frequency[groups[i]] if frequency is not None else 1 for i in ids}
    ordered = sorted(ids, key=lambda i: (-mult[i], i))
    # Scaling by the number of candidates encodes the tie priority exactly.
    step = {i: mult[i] * len(ids) for i in ids}
    low = {i: -rank for rank, i in enumerate(ordered)}
    games = []
    for u, v in combinations(ids, 2):
        if groups[u] != groups[v]:
            games.append((u, v))
        elif split:
            assert k == 2
            low[u] += step[u]
            low[v] += step[v]
    high = low.copy()
    for u, v in games:
        high[u] += k * step[u]
        high[v] += k * step[v]
    g = r = None
    for pos in range(len(games) + 1):
        top = max(low, key=low.get)
        if g is None and all(groups[i] == groups[top] or low[top] > high[i] for i in ids):
            g = pos * k
            group = groups[top]
        if all(i == top or low[top] > high[i] for i in ids):
            r = pos * k
            break
        u, v = games[pos]
        for winner in votes[u, v][:k]:
            loser = u + v - winner
            low[winner] += step[winner]
            high[loser] -= step[loser]
    # Exhaustive answer computed independently after fixing both prefixes.
    points = Counter(w for e in games for w in votes[e][:k])
    if split:
        for u, v in combinations(ids, 2):
            if groups[u] == groups[v]:
                points.update((u, v))
    full = max(ids, key=lambda i: (mult[i] * points[i], mult[i], -i))
    cost = len(games) * k
    assert top == full and groups[full] == group and 0 <= g <= r <= cost
    if len(set(groups[i] for i in ids)) == len(ids):
        assert g == r
    return full, cost, r, g


def controls(q):
    first_ok = next((i for i, valid in enumerate(q.success) if valid), 0)

    def vote(ok):
        freq = Counter(q.labels[i] for i in q.draws if not ok or q.success[i])
        return max(freq, key=lambda g: (freq[g], -g), default=0)

    return {"first": 0, "first_valid": first_ok, "vote": vote(False), "valid_vote": vote(True)}


def assignments(q):
    # Draws are equiprobable within their group. Compress identical SQL
    # multiplicities and enumerate the exact product, without simulation.
    choices = defaultdict(Counter)
    for i in q.draws:
        choices[q.labels[i]][i] += 1
    freq = {g: sum(v.values()) for g, v in choices.items()}
    den = prod(freq.values())
    cases = [
        (tuple(i for i, count in case), prod(count for i, count in case))
        for case in product(*(v.items() for v in choices.values()))
    ]
    assert sum(n for _, n in cases) == den and den <= 18
    return freq, cases


def evaluations(q, model, k, z, raw, ctrl, freq, cases):
    labels = q.labels
    ids = range(len(labels))
    ref = _winner(len(labels), [pair[:k] for pair in raw.values()])
    assert ref == z.winner
    costs = (z.Full, z.source_R, z.source_G)
    choices = {name: [((pick, 0, 0, 0), 1)] for name, pick in ctrl.items()}
    choices["full"] = [((ref, *costs), 1)]
    choices["across"] = [(decide(ids, labels, raw, k), 1)]
    if k == 2:
        answer = decide(ids, labels, raw, k, split=True)
        assert answer == (z.direct_winner, z.direct_Full, z.direct_R, z.direct_G)
        choices["split"] = [(answer, 1)]
    choices["first_proxy"] = [(decide(list(freq), labels, raw, k), 1)]
    choices["random_proxy"] = [(decide(reps, labels, raw, k), count) for reps, count in cases]
    if k == 2:
        choices["weighted"] = [
            (decide(reps, labels, raw, k, frequency=freq), count) for reps, count in cases
        ]
    # Join EX only here, after scoring and stopping. Reference 701 is absent.
    valid = q.ex[ref] is not None
    for name, method in choices.items():
        denom = sum(count for _, count in method)
        row = dict(
            panel=q.panel,
            db=q.db,
            qid=q.qid,
            model=model,
            k=k,
            rule=name,
            all_success=int(all(q.success)),
            mixed=int(z.stratum == "mixed"),
            scored=int(valid),
            assignments=denom,
        )
        totals = Counter()
        for (pick, cost, r, g), count in method:
            assert 0 <= g <= r <= cost <= z.Full
            totals["paid"] += count * cost
            totals["R"] += count * r
            totals["G"] += count * g
            totals["sql_change"] += count * (pick != ref)
            totals["group_change"] += count * (labels[pick] != labels[ref])
            totals["failed"] += count * (not q.success[pick])
            totals["correct"] += count * (q.ex[pick] or 0)
            for title, other in (("full", ref), ("first", 0), ("valid_vote", ctrl["valid_vote"])):
                totals[title + "_fix"] += count * (valid and q.ex[pick] > q.ex[other])
                totals[title + "_harm"] += count * (valid and q.ex[pick] < q.ex[other])
        row.update({key: val / denom for key, val in totals.items()})
        row["variable_group"] = int(len({labels[answer[0]] for answer, _ in method}) > 1)
        yield row


def directions(q, model, raw, data):
    for ((i, j), (a, b)), mapping in zip(raw.items(), q.pairs, strict=True):
        ex = q.ex
        subset = (
            "missing"
            if ex[i] is None
            else "one_correct"
            if ex[i] != ex[j]
            else "both_correct"
            if ex[i]
            else "both_wrong"
        )
        for tag in ["all", subset]:
            for match in ["all", "matching" if q.labels[i] == q.labels[j] else "across"]:
                x = data[q.panel, model, tag, match]
                x["pairs"] += 1
                x["flips"] += int(a != b)
                x["both_A"] += int(a == mapping["a"] and b == mapping["b"])
                x["both_B"] += int(a == mapping["b"] and b == mapping["a"])
                if tag == "one_correct":
                    x["correct_calls"] += ex[a] + ex[b]
                    x["stable_correct"] += int(a == b and ex[a])
                    x["correct_first"] += int(ex[i])
                    x["stable_first"] += int(a == b == i)


def build(root, panels):
    t = matrix(root)
    record = {(r.panel, r.qid, r.model, r.k): r for r in t[t.main].itertuples()}
    data = defaultdict(Counter)
    schedules = []
    for pool in panels.values():
        for q in pool.values():
            if q.old:
                continue
            freq, cases = assignments(q)
            ctrl = controls(q)
            for model in JUDGES:
                raw = dict(zip(combinations(range(len(q.labels)), 2), wins(q, model), strict=True))
                for k in [1, 2]:
                    z = record[q.panel, q.qid, model, k]
                    schedules.extend(evaluations(q, model, k, z, raw, ctrl, freq, cases))
                directions(q, model, raw, data)
    x = pd.DataFrame(schedules)
    assert len(x) == 1902 * 4 * (8 + 10)
    x.to_csv(root / "diagnostic-rows/rules.csv", index=False, float_format="%.10g")
    summary = []
    for key, y in x.groupby(["panel", "model", "k", "rule"]):
        for subset, v in [
            ("all", y),
            ("mixed", y[y.mixed == 1]),
            ("all_success", y[y.all_success == 1]),
        ]:
            row = dict(zip(["panel", "model", "k", "rule"], key))
            row.update(
                subset=subset,
                lists=len(v),
                scored=v.scored.sum(),
                max_assignments=v.assignments.max(),
            )
            for metric in (
                "paid",
                "R",
                "G",
                "correct",
                "failed",
                "sql_change",
                "group_change",
                "full_fix",
                "full_harm",
                "first_fix",
                "first_harm",
                "valid_vote_fix",
                "valid_vote_harm",
                "variable_group",
            ):
                row[metric] = v[metric].sum()
            row["ex_pct"] = 100 * row["correct"] / row["scored"]
            for base in ("full", "first", "valid_vote"):
                delta = v[base + "_fix"] - v[base + "_harm"]
                omit = (delta.sum() - delta.groupby(v.db).sum()) / (
                    v.scored.sum() - v.groupby("db").scored.sum()
                )
                row[base + "_omit_min_pp"] = 100 * omit.min()
                row[base + "_omit_max_pp"] = 100 * omit.max()
            summary.append(row)
    pd.DataFrame(summary).to_csv(root / "diagnostics/rules.csv", index=False, float_format="%.8f")
    directions_rows = []
    for key, val in sorted(data.items()):
        row = dict(zip(["panel", "model", "stratum", "groups"], key))
        assert val["flips"] == val["both_A"] + val["both_B"]
        row.update(val)
        row["flip_pct"] = round(100 * val["flips"] / val["pairs"], 8)
        if key[2] == "one_correct":
            row["call_ex_pct"] = round(50 * val["correct_calls"] / val["pairs"], 8)
        directions_rows.append(row)
    writecsv(root / "diagnostics/orientation.csv", directions_rows)
    print("  " + str(len(x)) + " list, rule and judge combinations checked", flush=True)
