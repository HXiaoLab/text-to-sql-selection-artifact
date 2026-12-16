"""Derive manuscript evidence from the validated per-question ledgers."""

import math
from itertools import combinations

import pandas as pd


def export(table, name):
    assert not any(k in table for k in ["sql_sha256", "session", "launch", "qid", "db"])
    table.to_csv(out / (name + ".csv"), index=False, float_format="%.7f", lineterminator="\n")


def many(pattern):
    return pd.concat([pd.read_csv(p) for p in sorted(v.glob(pattern))], ignore_index=True)


def matrices():
    t = many("matrix-*/*-summary.csv")
    q = many("matrix-*/*-questions.csv")
    assert len(q) == 28544
    assert (
        (
            q[[k for k in q if k.endswith("_R_winner") and k != "direct_R_winner"]].eq(
                q.winner, axis="index"
            )
        )
        .all()
        .all()
    )
    t["swap_pct"] = 100 * t.flips / t.pairs.where(t.pairs.ne(0))
    export(t, "matrix")
    export(pd.read_csv(v / "execution-accuracy.csv"), "accuracy")
    main = q.query('(panel == "dpc" and old == 0) or (panel == "ops" and draws == 8)')
    cols = ["panel", "model", "prompts"]
    groups = [
        ("all", main),
        ("mixed", main[main.stratum == "mixed"]),
        ("all_success", main[main.all_success == 1]),
        ("exact8", main[main.n == 8]),
        ("under8", main[(main.panel == "ops") & (main.n < 8)]),
    ]
    diagnostics = []
    for subset, sample in groups:
        for key, z in sample.groupby(cols):
            row = dict(
                zip(cols, key),
                subset=subset,
                lists=len(z),
                mixed=sum(z.stratum == "mixed"),
                loss_G_sql_changes=sum(z.loss_G_winner != z.winner),
                cross_loss_G_sql_changes=sum(z.cross_loss_G_winner != z.winner),
            )
            gap = z.loss_R - z.loss_G
            row.update(loss_R_minus_G=gap.sum(), from_unanimous=gap[z.stratum == "unanimous"].sum())
            for k in [
                "fixed_R",
                "fixed_G",
                "adaptive_R",
                "adaptive_G",
                "loss_vs_source_R",
                "loss_vs_cross_G",
                "cross_loss_vs_cross_G",
            ]:
                delta = z[k + "_delta"]
                omitted = delta.sum() - delta.groupby(z.db).sum()
                row.update(
                    {
                        k: delta.sum(),
                        k + "_omit_min": omitted.min(),
                        k + "_omit_max": omitted.max(),
                        k + "_decrease": (delta < 0).sum(),
                        k + "_increase": (delta > 0).sum(),
                    }
                )
            diagnostics.append(row)
    export(pd.DataFrame(diagnostics), "matrix-diagnostics")


def live(retries):
    keys = ["model", "mode", "load"]
    q = many("live-*/questions.csv")
    assert len(q) == 85536 and q.calls.sum() == 839094
    p = many("live-*/pooled.csv")
    drift = (
        q.groupby(keys + ["arm"])
        .agg(
            sql_matches=("same_sql_as_live_full", "sum"), group_matches=("same_rows_as_live_full", "sum")
        )
        .reset_index()
    )
    export(p.merge(drift, on=keys + ["arm"], validate="1:1"), "live")
    s = many("live-*/paired.csv")
    rounds = many("live-*/rounds.csv")
    rounds["clean"] = [
        all((x.model, x.mode, x.load, x.round, arm) not in retries for arm in [x.A, x.B])
        for x in rounds.itertuples()
    ]
    rounds["B_first"] = rounds.position_B < rounds.position_A
    sensitivity = []
    for key, g in rounds.groupby(keys + ["A", "B"]):
        row = dict(zip(keys + ["A", "B"], key))
        for label, h in [
            ("same", g[g.same_process]),
            ("split", g[~g.same_process]),
            ("first_try", g[g.clean]),
            ("same_first_try", g[g.clean & g.same_process]),
            ("B_first", g[g.B_first]),
            ("A_first", g[~g.B_first]),
        ]:
            row[label + "_pairs"] = len(h)
            row[label + "_faster"] = (h.mean_diff_ms > 0).sum()
            row[label + "_ms"] = h.mean_diff_ms.mean()
        for col in ["p95_diff_ms", "p99_diff_ms"]:
            row[col + "_positive"] = (g[col] > 0).sum()
            row[col + "_mean"] = g[col].mean()
        sensitivity.append(row)
    export(s.merge(pd.DataFrame(sensitivity), on=keys + ["A", "B"], validate="1:1"), "live-contrasts")


def repeat():
    # The supplied same_literal flag refers to the archived matrix. Re-pair with the current Full.
    q = pd.read_csv(v / "repeat/questions.csv")
    m = pd.read_csv(v / "repeat/paired.csv")
    export(m, "repeat-contrasts")
    data = []
    for i, b in [("one", q[q.session == 1]), ("two", q[q.session == 2]), ("both", q)]:
        for (mode, arm), g in b.groupby(["mode", "arm"]):
            data.append(
                dict(
                    scope=i,
                    mode=mode,
                    arm=arm,
                    n=len(g),
                    mean_ms=g.latency_ms.mean(),
                    median_ms=g.latency_ms.median(),
                    p95=g.latency_ms.quantile(0.95),
                    p99=g.latency_ms.quantile(0.99),
                    wait=g.admission_wait_ms.mean(),
                    calls=g.submitted.sum(),
                    tails=g.outstanding.sum(),
                )
            )
    export(pd.DataFrame(data), "repeat")
    data = []
    for (idx, mode), block in q.groupby(["session", "mode"]):
        row = dict(run=idx, mode=mode)
        full = block[block.arm == "full"]
        for label, column, suffix in [("sql", "selected", "R"), ("rows", "group", "G")]:
            pairs = block[block.arm.str.endswith(suffix)].merge(
                full, on=["question", "round"], validate="m:1"
            )
            row[label + "_pairs"] = len(pairs)
            row[label + "_mismatch"] = (pairs[column + "_x"] != pairs[column + "_y"]).sum()
            diffs = [a != b for _, z in full.groupby("question") for a, b in combinations(z[column], 2)]
            row["Full_" + label + "_pairs"] = len(diffs)
            row["Full_" + label + "_mismatch"] = sum(diffs)
        z = block.pivot_table(index="round", columns="arm", values="latency_ms")
        d = z["source-R"] - z["source-G"]
        row.update(
            R_minus_G_ms=d.mean(),
            largest_two_share=d.nlargest(2).sum() / d.sum(),
            round8_R_ms=z.loc[8, "source-R"],
            max_R_ms=z["source-R"].max(),
        )
        data.append(row)
    export(pd.DataFrame(data), "repeat-drift")


def grade():
    q = pd.read_csv(v / "grade/questions.csv")
    assert len(q) == 24544 and q.scores.sum() == 63864

    def stats(z):
        s = z.elapsed_ms.sort_values().to_numpy()
        return dict(
            n=len(s),
            scores=z.scores.sum(),
            zero=(z.scores == 0).sum(),
            mean_ms=s.mean(),
            p50_ms=z.elapsed_ms.median(),
            p95_ms=s[math.ceil(0.95 * len(s)) - 1],
            p99_ms=s[math.ceil(0.99 * len(s)) - 1],
            changed_sql=z.sql_changed.sum(),
            changed_group=z.group_changed.sum(),
        )

    data = [
        dict(run=i, arm=arm, **stats(z))
        for i, b in [("pooled", q), *q.groupby("round")]
        for arm, z in b.groupby("arm")
    ]
    export(pd.DataFrame(data), "grade")
    export(pd.read_csv(v / "grade/paired.csv"), "grade-contrasts")
    data = []
    for kind, parts in [
        ("round", q.groupby("round")),
        ("omit_db", [(k + 1, q[q.db != d]) for k, d in enumerate(sorted(q.db.unique()))]),
        ("pooled", [(0, q)]),
    ]:
        for k, z in parts:
            m = z.groupby("arm").elapsed_ms.mean()
            x = z.pivot(index=["round", "q"], columns="arm", values="scores")
            t = z.pivot(index=["round", "q"], columns="arm", values="elapsed_ms")
            saved = x.Entry > x.G
            data.append(
                dict(
                    by=kind,
                    index=k,
                    R_Entry=m.R - m.Entry,
                    Entry_G=m.Entry - m.G,
                    entry_share=(m.R - m.Entry) / (m.R - m.G),
                    benefit_entry=(x.R > x.Entry).sum(),
                    benefit_later=saved.sum(),
                    later_conditional_ms=(t.Entry - t.G)[saved].mean(),
                )
            )
    export(pd.DataFrame(data), "grade-sensitivity")


def summarize(ledgers, destination, retries):
    global v, out
    v, out = ledgers, destination
    out.mkdir()
    matrices()
    live(retries)
    repeat()
    grade()
