"""Attribute output changes to changing one rule at a time, never to scheduling."""

from collections import Counter
from itertools import combinations

import pandas as pd
from files import wins
from orders import JUDGES, matrix
from rules import controls, decide


def majority_type(q):
    counts = Counter(q.labels[i] for i in q.draws if q.success[i])
    if not counts:
        return "no_success"
    if len(counts) == 1:
        return "unanimous_success"
    return "unique" if list(counts.values()).count(max(counts.values())) == 1 else "tied"


def build(root, panels):
    original = matrix(root)
    v = pd.read_csv(root / "ledgers/grade/questions.csv")
    v = v[v.arm == "Full"]
    assert (v.groupby("q").winner.nunique() == 1).all()
    verifier = dict(zip(v.q, v.winner))
    assert len(verifier) == 1534
    selected = {
        (r.panel, r.qid, r.model): r
        for r in original[original.main & (original.k == 2)].itertuples()
    }
    rows = []
    for pool in panels.values():
        for q in pool.values():
            if q.old:
                continue
            v = controls(q)["valid_vote"]
            cnt = Counter(q.labels)
            kind = majority_type(q)

            def exchange(model, rule, a, b, q=q, cnt=cnt, kind=kind):
                old, new = q.labels[a], q.labels[b]
                ca, cb = cnt[old], cnt[new]
                scored = q.ex[a] is not None
                rows.append(
                    dict(
                        panel=q.panel,
                        model=model,
                        rule=rule,
                        db=q.db,
                        qid=q.qid,
                        kind=kind,
                        all_success=int(all(q.success)),
                        scored=int(scored),
                        sql=int(a != b),
                        groups=int(old != new),
                        bigger=int(cb > ca),
                        same=int(old != new and ca == cb),
                        smaller=int(cb < ca),
                        fixed=int(scored and q.ex[b] > q.ex[a]),
                        harmed=int(scored and q.ex[b] < q.ex[a]),
                        a_correct=int(q.ex[a] or 0),
                        b_correct=int(q.ex[b] or 0),
                    )
                )

            if q.panel == "ops":
                exchange("grade", "valid_vote_to_grade", v, verifier[q.qid])
            for model in JUDGES:
                z = selected[q.panel, q.qid, model]
                raw = dict(zip(combinations(range(len(q.labels)), 2), wins(q, model), strict=True))
                w = decide(range(len(q.labels)), q.labels, raw, 2)[0]
                s = int(z.direct_winner)
                # Adding s_i-1 points to each member of group i can move the
                # winner only to a larger group, with the same tie priority.
                if w != s:
                    assert cnt[q.labels[s]] > cnt[q.labels[w]]
                exchange(model, "across_to_split", w, s)
                exchange(model, "split_to_full", s, z.winner)
                exchange(model, "valid_vote_to_full", v, z.winner)
    x = pd.DataFrame(rows)
    x.to_csv(root / "diagnostic-rows/exchanges.csv", index=False)
    cols = [
        "scored",
        "sql",
        "groups",
        "bigger",
        "same",
        "smaller",
        "fixed",
        "harmed",
        "a_correct",
        "b_correct",
    ]
    result = []
    for key, g in x.groupby(["panel", "model", "rule"]):
        for label, u in [
            ("all", g),
            ("all_success", g[g.all_success == 1]),
            *list(g.groupby("kind")),
        ]:
            row = dict(zip(["panel", "model", "rule"], key))
            row.update(subset=label, lists=len(u), **u[cols].sum().to_dict())
            assert row["a_correct"] + row["fixed"] == row["b_correct"] + row["harmed"]
            assert row["bigger"] + row["same"] + row["smaller"] == row["groups"]
            net = u.fixed - u.harmed
            omit = (net.sum() - net.groupby(u.db).sum()) / (
                u.scored.sum() - u.groupby("db").scored.sum()
            )
            row.update(net_omit_min_pp=100 * omit.min(), net_omit_max_pp=100 * omit.max())
            result.append(row)
    pd.DataFrame(result).to_csv(
        root / "diagnostics/exchanges.csv", index=False, float_format="%.7f"
    )
