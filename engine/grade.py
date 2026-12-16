"""Verify recorded GradeSQL prefixes and scores without loading a model."""

import math
import random
import statistics

from files import check, stream, writecsv

ARMS = ("Full", "R", "Entry", "G")


def schedule(smoke):
    order = list(ARMS)
    rng = random.Random(20261212)
    rng.shuffle(order)
    # Williams design, balanced positions and immediate predecessors.
    for r in range(1 if smoke else 4):
        for pos, i in enumerate((0, 1, 3, 2)):
            yield (r + 1, pos + 1, order[(i + r) % 4])


def shuffled(qs, r):
    result = qs.copy()
    random.Random(20261212 + r).shuffle(result)
    return result


def validate(q, arm, pick, scores):
    assert q.draws == [k for k, t, g in q.grade]
    tier = max(t for k, t, g in q.grade)
    labels = {k: g if tier else k for k, t, g in q.grade if t == tier}
    keys = list(labels)
    assert [k for k, v, dur in scores] == keys[: len(scores)]
    assert all(math.isfinite(v) and 0 <= v <= 1 for k, v, dur in scores)

    # For each potential winner give it the most favorable unseen values.
    # Source order resolves ties, including scores of exactly 0 or 1.
    known = {}
    for n in range(len(scores) + 1):
        opts = [k for k in keys if max(keys, key=lambda j: known.get(j, float(j == k))) == k]
        use_groups = arm == "G" or (arm == "Entry" and n == 0)
        stop = (
            n == len(keys)
            if arm == "Full"
            else len({labels[k] for k in opts}) == 1
            if use_groups
            else len(opts) == 1
        )
        check(stop == (n == len(scores)), "unsafe or late verifier stop")
        if stop:
            assert opts[0] == pick
            return labels[pick]
        k, v, dur = scores[n]
        known[k] = v


def audit(panel, out):
    out.mkdir()
    qs = sorted(panel)
    rows, by, observed = [], {}, {}
    for (r, pos, arm), block in zip(schedule(False), stream("grade"), strict=True):
        assert (r, pos, arm) == (block["round"], block["position"], block["arm"])
        for key, (qid, ns, pick, scores) in zip(shuffled(qs, r), block["rows"], strict=True):
            q = panel[qid]
            assert key == qid and ns > 0
            for k, v, dur in scores:
                assert 0 <= dur <= ns and observed.setdefault((qid, k), v) == v
            g = validate(q, arm, pick, scores)
            row = dict(
                round=r,
                position=pos,
                arm=arm,
                q=qid,
                db=q.db,
                elapsed_ms=ns / 1e6,
                scores=len(scores),
                winner=pick,
                group=g,
            )
            rows.append(row)
            by[r, arm, qid] = row
    assert len(observed) == 7895
    for z in rows:
        ref = by[z["round"], "Full", z["q"]]
        z.update(
            sql_changed=int(z["winner"] != ref["winner"]), group_changed=int(z["group"] != ref["group"])
        )
        assert not z["group_changed"] and (z["arm"] != "R" or not z["sql_changed"])
    paired = []
    for r in range(1, 5):
        for a, b in [("Full", "R"), ("R", "Entry"), ("Entry", "G"), ("R", "G")]:
            v = [(panel[q].db, by[r, a, q]["elapsed_ms"] - by[r, b, q]["elapsed_ms"]) for q in qs]
            omitted = [statistics.fmean(d for c, d in v if c != skip) for skip in set(c for c, d in v)]
            paired.append(
                dict(
                    round=r,
                    A=a,
                    B=b,
                    A_minus_B_ms=statistics.fmean(d for _, d in v),
                    omitted_min=min(omitted),
                    omitted_max=max(omitted),
                )
            )
    writecsv(out / "questions.csv", rows)
    writecsv(out / "paired.csv", paired)
