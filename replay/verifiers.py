"""Single-statement verifiers in Table 1 and the reuse panels of Section 6."""

import math
import struct
from collections import defaultdict
from statistics import fmean

from .common import records, write


def gradesql(questions, out):
    """Replay each timed prefix, respecting the tier and source-order tie break."""
    scores = {}
    timings = defaultdict(list)
    chosen = {}
    calls = defaultdict(int)
    for q, r, arm, ns, pick, trace in records("selection/grade.jsonl.gz"):
        record = questions[q]
        tier = max(t for _, t, _ in record["grade"])
        rows = {i: g if tier else i for i, t, g in record["grade"] if t == tier}
        order = list(rows)
        assert [i for i, v in trace] == order[: len(trace)] and ns > 0
        observed = {}
        for n in range(len(trace) + 1):
            # For each unknown candidate, consider the completion that helps it most.
            viable = [
                i for i in order if max(order, key=lambda j: observed.get(j, float(i == j))) == i
            ]
            if arm == "Full":
                stop = n == len(order)
            elif arm == "G" or arm == "Entry" and n == 0:
                stop = len({rows[i] for i in viable}) == 1
            else:
                stop = len(viable) == 1
            assert stop == (n == len(trace))
            if stop:
                assert viable[0] == pick
                break
            i, v = trace[n]
            assert 0 <= v <= 1 and scores.setdefault((q, i), v) == v
            observed[i] = v
        timings[arm].append(ns / 1e6)
        assert chosen.setdefault((q, arm), (pick, len(trace))) == (pick, len(trace))
        if r == 1:
            calls[arm] += len(trace)
    assert set(timings) == {"Full", "R", "Entry", "G"}
    assert all(len(t) == 4 * len(questions) for t in timings.values())
    assert len(chosen) == 4 * len(questions) and len(scores) == calls["Full"]
    pairs = {}
    correct = []
    for q, row in questions.items():
        final = chosen[q, "Full"][0]
        assert chosen[q, "R"][0] == final
        preview = chosen[q, "G"][0]
        if preview != final:
            assert row["groups"][preview] == row["groups"][final] is not None
            pairs[q] = (preview, final)
        if row["groups"][final] is not None and row["ex"][final] is not None:
            correct.append(row["ex"][final])
    assert len(correct) == 1527
    means = {k: fmean(t) for k, t in timings.items()}
    share = (means["R"] - means["Entry"]) / (means["R"] - means["G"])
    assert (round(means["R"]), round(means["G"]), round(100 * share)) == (456, 241, 92)
    write(
        out / "grade.csv",
        [
            dict(stop=k, lists=len(questions), calls=calls[k], ms=means[k])
            for k in ("Full", "R", "Entry", "G")
        ],
    )
    return [
        100 * fmean(correct),
        calls["Full"],
        calls["R"],
        calls["G"],
        calls["R"] - calls["Entry"],
        0,
        calls["Entry"] - calls["G"],
    ], pairs


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def twice_ulp(x):
    bits = struct.unpack("<I", struct.pack("<f", x))[0]
    return 2 * (struct.unpack("<f", struct.pack("<I", bits + 1))[0] - x)


def lever_path(record, by_result):
    """Duplicate verifier inputs share one score. Preserve binary32 ties."""
    slots = record["slots"]
    ids = range(len(slots))
    keys = record["tokens"]
    priors = [f32(s["prior"]) for s in slots]
    sql = [s["sha"] for s in slots]
    groups = [
        ("rows", s["ord"])
        if s["status"] == "ok" and not s["volatile"] and not s["unordered_limit"]
        else ("sql", s["sha"])
        for s in slots
    ]
    members = defaultdict(list)
    for i, k in enumerate(keys):
        members[k].append(i)
    observed = {}
    row_stop = None
    bound_order = sorted(ids, key=lambda i: -priors[i])
    for cost in range(len(members) + 1):
        leader = max(observed, key=lambda i: (observed[i], -i), default=None)
        floor = (-math.inf, -len(slots)) if leader is None else (observed[leader], -leader)
        viable = [] if leader is None else [leader]
        for group in members.values():
            if group[0] in observed:
                continue
            top = max(priors[j] for j in group)
            eps = math.inf if leader is None else twice_ulp(max(abs(floor[0]), abs(top)))
            previous = -math.inf
            for j in group:
                p = priors[j]
                if p > previous and top - p <= eps and (p, -j) > floor:
                    viable.append(j)
                previous = max(previous, p)
        first = min(viable)
        if row_stop is None and all(groups[j] == groups[first] for j in viable):
            row_stop = cost
            preview = first
        if all(sql[j] == sql[first] for j in viable):
            final = max(ids, key=lambda j: f32(priors[j] + slots[members[keys[j]][0]]["logyes"]))
            assert (
                row_stop is not None
                and groups[preview] == groups[final]
                and sql[first] == sql[final]
            )
            return len(members), cost, row_stop, preview, final, sql[preview] != sql[final]
        if by_result:
            unknown = [i for i in viable if i != leader]
            outside = [i for i in unknown if leader is None or groups[i] != groups[leader]]
            nxt = max(outside or unknown, key=lambda i: (priors[i], -i))
        else:
            nxt = next(i for i in bound_order if i not in observed)
        block = members[keys[nxt]]
        logp = slots[block[0]]["logyes"]
        assert math.isfinite(logp) and logp <= 0
        for j in block:
            observed[j] = f32(priors[j] + logp)
    raise AssertionError("LEVER did not terminate")


def lever(out):
    rows = []
    pairs = {}
    db = {}
    for record in records("selection/lever.jsonl.gz"):
        q = record["qid"]
        db[q] = record["db"]
        for order in ("generator", "different_result"):
            full, sql, g, a, b, changed = lever_path(record, order == "different_result")
            if q == 990 and order == "generator":
                assert (len(record["slots"]), g, sql, a, b) == (7, 0, 2, 0, 1)
            if changed and order == "different_result":
                pairs[q] = (a, b)
            rows.append(
                dict(
                    qid=q,
                    order=order,
                    full=full,
                    sql=sql,
                    rows=g,
                    preview_id=a,
                    final_id=b,
                    replaced=int(changed),
                )
            )
    write(out / "lever.csv", rows)
    main = rows[::2]
    assert len(main) == 1032 and len(pairs) == 149 and sum(r["replaced"] for r in main) == 105
    full, sql, g = (sum(r[k] for r in main) for k in ("full", "sql", "rows"))
    unanimous = sum(r["sql"] for r in main if not r["rows"])
    assert (full, sql, g, unanimous) == (14213, 2786, 2176, 396)
    return [None, full, sql, g, unanimous, 0, sql - g - unanimous], pairs, db
