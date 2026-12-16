"""Fixed-order sessions. Session 0 is archival and is never pooled with either repeat."""

import math
import random
import statistics
from collections import defaultdict
from itertools import combinations

from files import stream, writecsv
from live import options, trace


def edges(n, width):
    return [e for e in combinations(range(n), 2) for _ in range(width)]


def schedule(labels, width, arm):
    pairs = edges(len(labels), width)
    seq = list(range(len(pairs)))
    if arm.startswith("cross"):
        seq.sort(key=lambda k: labels[pairs[k][0]] == labels[pairs[k][1]])
    return seq


def certified(arm, labels, possible, left):
    if arm == "full":
        return left == 0
    if arm.endswith("G"):
        return len({labels[i] for i in possible}) == 1
    return len(possible) == 1


def inspect(labels, width, arm, seen, paid):
    """Replay a prefix in observation order, preserving pending calls."""
    n = len(labels)
    order = schedule(labels, width, arm)
    state = [-1] * len(order)
    assert len(seen) <= paid <= len(order)
    if width == 2:
        assert paid == len(seen) and paid % 2 == 0
    else:
        assert 0 <= paid - len(seen) <= 1
    for start in range(0, len(seen) + 1, width):
        candidates = options(n, width, tuple(state))
        stop = certified(arm, labels, candidates, len(order) - start)
        assert stop == (start == len(seen))
        if stop:
            return candidates[0]
        group = seen[start : start + width]
        if width == 2:
            assert sorted(k for k, _ in group) == sorted(order[start : start + width])
        for k, winner in group:
            assert k in order[: min(paid, start + 2)] and state[k] == -1
            assert winner in edges(n, width)[k]
            state[k] = winner


CONTRASTS = [
    ("source-R", "source-G"),
    ("cross-R", "cross-G"),
    ("source-G", "cross-G"),
    ("source-R", "cross-R"),
    ("full", "source-R"),
    ("full", "cross-G"),
]


def bootstrap(data):
    # Conditional on the observed process sessions and their number of rounds.
    groups = defaultdict(list)
    for row in data:
        groups[row["session"]].append(row["A_minus_B_ms"])
    if any(len(values) < 2 for values in groups.values()):
        return "", ""
    rng = random.Random(20261211)
    draws = sorted(
        sum(sum(rng.choices(v, k=len(v))) for v in groups.values()) / len(data) for _ in range(10000)
    )

    def at(p):
        x = p * (len(draws) - 1)
        return draws[math.floor(x)] * (1 - x % 1) + draws[math.ceil(x)] * (x % 1)

    return at(0.025), at(0.975)


def contrasts(cells):
    index = {(z["session"], z["round"], z["mode"], z["arm"]): z for z in cells}
    rows = []
    for s, rnd, mode in sorted({k[:3] for k in index}):
        for a, b in CONTRASTS:
            x = index.get((s, rnd, mode, a))
            y = index.get((s, rnd, mode, b))
            if not x or not y:
                continue
            diff = x["mean_ms"] - y["mean_ms"]
            rows.append(
                dict(
                    session=s,
                    round=rnd,
                    mode=mode,
                    A=a,
                    B=b,
                    questions=x["questions"],
                    A_ms=x["mean_ms"],
                    B_ms=y["mean_ms"],
                    A_minus_B_ms=diff,
                    saving_pct_A=100 * diff / x["mean_ms"],
                    calls_A_minus_B=x["calls"] - y["calls"],
                    dispatch_diff_ms=x["dispatch_ms"] - y["dispatch_ms"],
                    admission_wait_diff_ms=x["admission_wait_ms"] - y["admission_wait_ms"],
                    after_admit_diff_ms=x["after_admit_ms"] - y["after_admit_ms"],
                )
            )
    groups = defaultdict(list)
    for z in rows:
        for scope in ("both", f"session-{z['session']}"):
            groups[scope, z["mode"], z["A"], z["B"]].append(z)
    summaries = []
    for (scope, mode, a, b), vals in groups.items():
        diffs = [r["A_minus_B_ms"] for r in vals]
        lo, hi = bootstrap(vals)
        item = dict(
            scope=scope,
            mode=mode,
            A=a,
            B=b,
            rounds=len(vals),
            B_faster_rounds=sum(v > 0 for v in diffs),
            mean_diff_ms=statistics.mean(diffs),
            median_diff_ms=statistics.median(diffs),
            round_sd_ms=statistics.stdev(diffs) if len(vals) > 1 else "",
            min_diff_ms=min(diffs),
            max_diff_ms=max(diffs),
            round_ci_low=lo,
            round_ci_high=hi,
            median_round_saving_pct_A=statistics.median(r["saving_pct_A"] for r in vals),
            pooled_saving_pct_A=100 * sum(diffs) / sum(r["A_ms"] for r in vals),
        )
        for key in [
            "calls_A_minus_B",
            "dispatch_diff_ms",
            "admission_wait_diff_ms",
            "after_admit_diff_ms",
        ]:
            item["mean_" + key] = statistics.mean(r[key] for r in vals)
        summaries.append(item)
    return rows, summaries


def audit(panel, out):
    out.mkdir()
    by_id = {q.qid: q for q in panel}
    archive, cells, rows = [], [], []
    seen = set()
    for z in stream("fixed14"):
        idx, mode, rep, arm = z["session"], z["mode"], z["round"], z["arm"]
        key = idx, mode, rep, arm
        assert key not in seen and 1 <= rep <= 8 and mode in ("single", "dual") and idx in (0, 1, 2)
        seen.add(key)
        assert arm in ("full", "source-R", "source-G", "cross-R", "cross-G")
        width = 2 if mode == "dual" else 1
        expected = dict(trace(panel, rep + 1, z["qps"]))
        sample = []
        for k, r in sorted(z["rows"].items(), key=lambda t: int(t[0])):
            qid = int(k)
            q = by_id[qid]
            offset, late, wait, busy, paid, pick, observed = r
            assert expected.pop(qid) == offset and min(wait, busy) >= 0 and late >= -1000000
            assert inspect(q.labels, width, arm, observed, paid) == pick
            sample.append(
                dict(
                    session=idx,
                    round=rep,
                    mode=mode,
                    arm=arm,
                    question=qid,
                    db=q.db,
                    latency_ms=(late + wait + busy) / 1e6,
                    dispatch_ms=late / 1e6,
                    admission_wait_ms=wait / 1e6,
                    after_admit_ms=busy / 1e6,
                    submitted=paid,
                    outstanding=paid - len(observed),
                    selected=pick,
                    group=q.labels[pick],
                )
            )
        assert not expected
        means = {
            k: statistics.fmean(r[k] for r in sample)
            for k in ["latency_ms", "dispatch_ms", "admission_wait_ms", "after_admit_ms"]
        }
        cell = dict(
            session=idx,
            round=rep,
            mode=mode,
            arm=arm,
            questions=len(sample),
            mean_ms=means.pop("latency_ms"),
            calls=sum(x["submitted"] for x in sample),
            **means,
        )
        if idx == 0:
            archive.append(cell)
        else:
            rows.extend(sample)
            cells.append(cell)
    assert len(seen) == 240 and len(rows) == 21120 and sum(x["submitted"] for x in rows) == 210184
    paired, summary = contrasts(cells)
    for name, data in [
        ("historical", archive),
        ("cells", cells),
        ("questions", rows),
        ("rounds", paired),
        ("paired", summary),
    ]:
        writecsv(out / (name + ".csv"), data)
