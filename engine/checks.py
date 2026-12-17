"""Quantities used in the text. Read the same derived tables that reviewers see."""

import json

import pandas as pd
from files import ROOT, outfile


def span(x, precision=1):
    return [round(float(z), precision) for z in [x.min(), x.max()]]


def facts(root):
    table = root / "tables"

    def load(name):
        return pd.read_csv(table / (name + ".csv"))

    out = {}
    matrix = load("matrix")
    all_rows = matrix.query('stratum=="all"')
    assert all_rows.reversal.eq(1).all()
    focus = matrix.query('(panel=="ops" and draws==8) or (panel=="dpc" and cohort=="new")')
    m = focus.query('stratum=="all"')
    mixed = focus.query('stratum=="mixed"')
    assert len(m) == 16 and (m.databases == 11).all()
    assert (m.fixed_R_omit_min > 0).all() and (m.fixed_G_omit_max < 0).all()
    assert (m.loss_R < m[["cross_loss_R", "source_R", "cross_R"]].min(axis=1)).all()
    assert (m.loss_G < m.cross_G).all() and (m.cross_loss_G < m.cross_G).all()
    diagnostics = load("matrix-diagnostics")
    success = diagnostics.query('subset=="all_success"')
    assert len(success) == 16 and (success.fixed_R > 0).all() and (success.fixed_G < 0).all()
    accuracy = load("accuracy")
    for name in ["dpc", "ops"]:
        scope = m[m.panel == name]
        z = diagnostics.query('panel==@name and subset=="all"')
        ex = accuracy.query("panel==@name")
        ex = ex[ex.cohort == "new"] if name == "dpc" else ex[ex.draws == 8]
        alt = ex[ex.rule.str.match(r"^(source|cross|loss|cross_loss)_[RG]$")]
        assert (
            len(alt) == 64 and (alt.rescues_vs_Full == 0).all() and (alt.harms_vs_Full == 0).all()
        )
        first = ex.query('rule=="first" and model=="q14" and prompts=="dual"').iloc[0]
        gap = ex[ex.rule == "Full"].EX_pct - first.EX_pct
        assert (gap > 0).all() if name == "dpc" else (gap < 0).all()
        out[name] = dict(
            lists=int(scope.questions.iloc[0]),
            mixed=int(z.mixed.iloc[0]),
            all_success=int(success.loc[success.panel == name, "lists"].iloc[0]),
            order_changes=int(scope.order_changes.iloc[0]),
            lists_with_both_signs=span(mixed.loc[mixed.panel == name, "opposite"], 0),
            prompt_swap_pct=span(scope.swap_pct),
            same_group_credit_changed_group=span(scope.direct_group_change.dropna(), 0),
            G_cross_loss_changed_SQL=span(z.cross_loss_G_sql_changes, 0),
            full_q14_dual_fixed_first_errors=int(first.harms_vs_Full),
            full_q14_dual_introduced_errors=int(first.rescues_vs_Full),
            unanimous_share_pct=span(100 * z.from_unanimous / z.loss_R_minus_G),
        )
    out["directed_judgments"] = int(
        all_rows.query(
            'cohort=="all" and prompts=="dual" and (panel=="dpc" or draws==8)'
        ).Full.sum()
    )
    assert (m.query('panel=="dpc" or prompts=="dual"').adaptive_G_delta < 0).all()
    assert (m.query('panel=="ops" and prompts=="single"').adaptive_G_delta > 0).all()
    assert (all_rows.query('panel=="ops" and draws==5').adaptive_G_delta < 0).all()
    d = diagnostics.query('panel=="ops" and subset in ["exact8","under8"]')
    assert (d[d.subset == "exact8"].adaptive_G_omit_min > 0).all()
    assert (d[d.subset == "under8"].adaptive_G_omit_max < 0).all()
    out["q14_dual_G_cross_priority_call_delta"] = {
        row.subset: int(row.adaptive_G)
        for row in diagnostics.query(
            'panel=="ops" and model=="q14" and prompts=="dual"'
        ).itertuples()
    }
    fig = pd.read_csv(root / "paper/mixed.csv")
    out["mixed_calls_pct"] = {
        "order": span(-fig.order_pct),
        "contract": span(-fig.contract_pct),
        "contract_after_reorder": span(-fig.after_reorder_pct),
    }
    live = load("live")
    assert live.calls.sum() == 839094 and live.outstanding.sum() == 18341
    adaptive = live[live.arm == "loss-R"]
    assert len(adaptive) == 8 and (adaptive.questions == 1188).all()
    differences = adaptive.questions - adaptive.sql_matches
    out["live_loss_R_vs_independent_Full"] = dict(
        paired_per_setting=1188,
        different_sql_min=int(differences.min()),
        different_sql_max=int(differences.max()),
    )
    pivot = {
        k: live.pivot(index=["model", "mode", "load"], columns="arm", values=k)
        for k in ("mean_ms", "p95_ms", "p99_ms")
    }
    avg = pivot["mean_ms"]
    assert (avg["cross-R"] > avg["source-R"]).all() and (avg["cross-G"] < avg["source-G"]).all()
    assert (avg["loss-R"] < avg[["source-R", "cross-R", "cross_loss-R"]].min(axis=1)).all()
    contrasts = load("live-contrasts")
    for a, b in [("source-R", "loss-R"), ("cross-G", "cross_loss-G")]:
        z = contrasts.query("A==@a and B==@b")
        assert len(z) == 8 and z.B_faster_rounds.eq(9).all()
        assert z[["round_ci_low", "db_ci_low", "omit_round_min_ms"]].gt(0).all().all()
        assert z.same_first_try_pairs.eq(z.same_first_try_faster).all()
        assert z.same_pairs.eq(z.same_faster).all()
        assert all((x[b] < x[a]).all() for x in pivot.values())
        out[b] = dict(
            mean_drop_pct=span(z.pooled_saving_pct),
            same_process=int(z.same_pairs.sum()),
            same_process_first_try=int(z.same_first_try_pairs.sum()),
            max_abs_wait_delta_ms=round(float(z.mean_wait_diff_ms.abs().max()), 3),
        )
    z = contrasts.query('A=="loss-G" and B=="cross_loss-G"')
    sub = z[z.model == 14]
    assert len(sub) == 6 and (sub.db_ci_low < 0).all() and (sub.db_ci_high > 0).all()
    tail = pd.read_csv(root / "paper/tail.csv")
    assert (tail.mean_pct < 0).all() and (tail.p99_pct > 0).all()
    out["G_cross_priority"] = dict(
        mean_change_pct=span(tail.mean_pct),
        p99_change_pct=span(tail.p99_pct),
        rounds_lower_mean=int(z.B_faster_rounds.sum()),
        rounds_lower_p99=int(z.p99_diff_ms_positive.sum()),
    )
    repeat = load("repeat-drift").query('mode=="dual"')
    out["dual_drift"] = {
        k: int(repeat[k].sum())
        for k in ("sql_pairs", "sql_mismatch", "Full_sql_pairs", "Full_sql_mismatch")
    }
    historical = pd.read_csv(root / "ledgers/repeat/historical.csv")
    wide = historical.pivot(index=["mode", "round"], columns="arm", values="mean_ms")
    old = wide.loc["dual", "source-R"] - wide.loc["dual", "source-G"]
    out["historical_only"] = dict(
        last_single_source_R_ms=round(float(wide.loc[("single", 8), "source-R"]), 1),
        top_two_dual_gap_pct=round(float(100 * old.nlargest(2).sum() / old.sum()), 1),
    )
    grade = load("grade")
    z = grade[grade.run == "pooled"].set_index("arm")
    single = grade[grade.run != "pooled"].pivot(index="run", columns="arm", values="p99_ms")
    assert (single.Entry > single.G).all()
    fractions = {}
    for metric in ["scores", "mean_ms", "p99_ms"]:
        t = z[metric]
        fractions[metric] = round(float(100 * (t.R - t.Entry) / (t.R - t.G)), 2)
    sensitivity = load("grade-sensitivity")
    overall = sensitivity.query('by=="pooled"').iloc[0]
    out["verifier"] = dict(
        entry_share_pct=fractions,
        additional_lists_per_pass=int(overall.benefit_later / 4),
        additional_scores_per_pass=int((z.scores.Entry - z.scores.G) / 4),
        additional_mean_ms_on_affected=round(float(overall.later_conditional_ms), 1),
        additional_p99_ms=round(float(z.p99_ms.Entry - z.p99_ms.G), 1),
        omitted_db_mean_entry_pct=span(100 * sensitivity.query('by=="omit_db"').entry_share, 2),
    )

    # All rule-specific checks share the two primary panels and the original labels.
    def diagnostic(name):
        return pd.read_csv(root / "diagnostics" / (name + ".csv"))

    orders = diagnostic("orders")
    assert len(orders) == 16 and (orders.databases == 11).all()
    saving = {}
    for col in ["beretta", "beretta_R", "swap_R", "random_R", "beretta_G"]:
        base = "loss_G" if col.endswith("_G") else "loss_R"
        assert orders[f"{base}_vs_{col}_omit_max"].lt(0).all()
        saving[col] = span(100 * (1 - orders[base] / orders[col]))
    phases = diagnostic("phases").groupby(["panel", "model", "k"]).sum(numeric_only=True)
    assert (phases.elimination + phases.verification == phases.beretta).all()
    phase = phases.loc[("ops", "q14", 2)]
    assert phase.beretta == 38192 and phase.beretta_R == 31178 and phase.loss_R == 26666
    out["losses_saving_pct"] = saving
    sw = diagnostic("switch").query('subset=="all"')
    assert len(sw) == 32 and sw.loss_omit_max.lt(0).all()
    main = sw[sw.suite == "OmniSQL-8"]
    assert main.priority_omit_max.lt(0).all()
    out["switch"] = {
        "better_than_both": (sw.switch < sw[["loss", "priority"]].min(axis=1))
        .groupby(sw.suite)
        .sum()
        .to_dict(),
        "OmniSQL_8_saving_pct": {
            a: span(100 * (1 - main.switch / main[a])) for a in ("loss", "priority")
        },
    }
    controls = diagnostic("rules").query('subset=="all"')
    assert len(controls) == 144
    assert (controls.G <= controls.R).all() and (controls.R <= controls.paid).all()
    reps = controls[controls.rule.isin(["first_proxy", "random_proxy", "weighted"])]
    assert (reps.G == reps.R).all()
    for panel in ("dpc", "ops"):
        c = controls[controls.panel == panel]
        out[panel]["EX_pct"] = {rule: span(part.ex_pct, 2) for rule, part in c.groupby("rule")}
        by_rule = c[c.k == 2].pivot(index="model", columns="rule", values="paid")
        assert (by_rule.split == by_rule.across).all()
    exchanges = diagnostic("exchanges")
    z = exchanges.query('rule=="across_to_split" and subset=="all"')
    assert len(z) == 8 and (z.groups == z.bigger).all()
    z = exchanges.query('rule=="valid_vote_to_grade"').set_index("subset")
    assert z.loc["all", ["fixed", "harmed", "groups"]].tolist() == [53, 52, 231]
    assert (z.fixed - z.harmed).to_dict() == {
        "all": 1,
        "all_success": -4,
        "unique": -7,
        "tied": 8,
        "no_success": 0,
        "unanimous_success": 0,
    }
    # The two steps use the identical list of cross-group calls. Match their
    # answer changes to the independently evaluated tournament rules.
    score = diagnostic("scores")
    primary = score.query('subset == "all"')
    assert len(primary) == 8 and len(score) == 16
    assert primary.difference_omit_min.gt(0).all() and (score.step1 > score.step2).all()
    credit = diagnostic("split-credit")
    for a in score.itertuples():
        sub = exchanges[
            (exchanges.panel == a.panel)
            & (exchanges.model == a.model)
            & (exchanges.subset == a.subset)
        ].set_index("rule")
        for name, i, j, f, h in (
            ("across_to_split", a.omit_correct, a.split_correct, a.first_fixes, a.first_harms),
            ("split_to_full", a.split_correct, a.full_correct, a.second_fixes, a.second_harms),
        ):
            assert sub.loc[name, ["a_correct", "b_correct", "fixed", "harmed"]].tolist() == [
                i,
                j,
                f,
                h,
            ]
        assert sub.loc["split_to_full", "groups"] == a.changed
        if a.subset == "all":
            check = credit[(credit.lists == a.lists) & (credit.model == a.model)]
            if a.panel == "ops":
                check = check[check.draws == 8]
            assert check[["need", "changed"]].values.tolist() == [[a.need, a.changed]]
            panel = controls[
                (controls.panel == a.panel) & (controls.model == a.model) & (controls.k == 2)
            ].set_index("rule")
            assert panel.loc[["across", "split", "full"], "correct"].tolist() == [
                a.omit_correct,
                a.split_correct,
                a.full_correct,
            ]
    row = primary.query('model == "q14" and panel == "ops"').iloc[0]
    assert (row.mixed, row.need, row.changed, row.unchanged_needed) == (751, 216, 62, 154)
    assert (row.within_same, row.within_changed) == (910, 498)
    assert (row.new_group_max_rose, row.old_group_max_fell) == (62, 0)
    assert (row.step1, row.step2) == (41, 18)
    assert (row.variable_lists, row.variable_split_correct, row.variable_full_correct) == (
        37,
        9,
        21,
    )
    assert round(row.variable_relabeled_correct) == 18
    assert round(row.relabeled_gain_over_split) == 15
    out["OmniSQL_14B_two_prompts"] = {
        name: int(row[name])
        for name in (
            "mixed",
            "need",
            "changed",
            "unchanged_needed",
            "variable_lists",
            "variable_split_correct",
            "variable_full_correct",
            "within_same",
            "within_changed",
            "new_group_max_rose",
            "old_group_max_fell",
            "first_fixes",
            "first_harms",
            "second_fixes",
            "second_harms",
            "step1",
            "step2",
        )
    }
    out["OmniSQL_14B_two_prompts"]["variable_relabeled_correct"] = round(
        float(row.variable_relabeled_correct), 6
    )
    votes = diagnostic("ballots")
    dpc = votes.query('model == "q14" and panel == "dpc"').set_index("subset")
    assert dpc.loc["all", ["full_fixes", "full_harms"]].tolist() == [24, 18]
    assert dpc.loc["none", ["lists", "gap", "full_fixes_on_screened_sql"]].tolist() == [31, 4, 4]
    added = diagnostic("added-draws").query('subset == "all"')
    assert len(added) == 9 and added.new_opportunity.eq(27).all()
    assert added.behind.eq(26).all() and added.tied.eq(1).all()
    assert added.loc[added.k == 0, ["converted", "fix", "harm"]].values.tolist() == [[0, 22, 15]]
    tournaments = added[added.k > 0]
    assert tournaments.net_omit_max.lt(0).all() and tournaments.net_new_group.lt(0).all()
    assert (tournaments.fixed_new_group >= tournaments.converted).all()
    x = tournaments.query('model == "q14" and k == 2').iloc[0]
    assert (x.fixed_new_group, x.harmed_new_group) == (2, 22)
    assert (x.fixed_old_group, x.harmed_old_group) == (14, 14)
    length = diagnostic("vote-length").query('subset == "all" and kind == "all"')
    for a in tournaments.itertuples():
        counts = length[(length.model == a.model) & (length.k == a.k)].set_index("suite")
        assert counts.loc[["OmniSQL-5", "OmniSQL-8"], "full"].tolist() == [a.correct5, a.correct8]
        assert counts.loc[["OmniSQL-5", "OmniSQL-8"], "valid_vote"].tolist() == [1007, 1014]
    p99 = diagnostic("p99-paired")
    assert len(p99) == 8 and p99.difference_ms.gt(0).all()
    assert (p99.question_low.lt(0) & p99.question_high.gt(0)).all()
    assert (p99.round_low.lt(0) & p99.round_high.gt(0)).sum() == 7
    out["G_cross_priority"]["pooled_p99_ms"] = span(p99.difference_ms)
    processes = diagnostic("processes")
    out["sql_drift_pct"] = {
        mode: group.set_index("pairing").sql_rate_pct.round(3).to_dict()
        for mode, group in processes.groupby("mode")
    }
    outfile(root / "paper/claims.json", out)


def compare_to_reference(root):
    """Exact for printed numbers and categorical data. Allow only subprinting float drift."""
    expected = ROOT / "expected"
    refs = sorted(p for p in expected.rglob("*") if p.is_file())
    assert len(refs) == 58, "Incomplete expected output inventory."
    for f in refs:
        actual = root / f.relative_to(expected)
        if f.suffix == ".csv":
            pd.testing.assert_frame_equal(
                pd.read_csv(f), pd.read_csv(actual), rtol=0, atol=1.1e-7, check_dtype=False
            )
        elif f.suffix == ".json":
            assert json.loads(f.read_bytes()) == json.loads(actual.read_bytes()), f
        else:
            assert f.read_text(encoding="utf8") == actual.read_text(encoding="utf8"), f
    print(
        "Verified measurements, mechanism diagnostics, eight manuscript tables and five figure inputs."
    )
