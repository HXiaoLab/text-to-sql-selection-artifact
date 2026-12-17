"""Retrospective accounting on the two primary panels. See SCORING.md."""

from collections import Counter
from fractions import Fraction
from itertools import permutations, product
from math import prod

import pandas as pd
from files import wins, writecsv
from orders import JUDGES, matrix
from rules import controls


def leader(points, ids):
    return max(ids, key=lambda i: (points[i], -i))


def relabel(cross, internal, groups, ex, reference):
    """Integrate over within-group relabelings with the observed win totals.

    A relabeling moves the whole internal tournament, preserving its internal
    win vector up to permutation. Collapse assignments giving the same top
    score and tie priority before forming the product over groups.
    """
    if len(groups) == 1:
        return Fraction(ex[reference] or 0), Fraction(0)
    hist = []
    for ids in groups.values():
        totals = [internal[i] for i in ids]
        if len(set(totals)) == 1:
            hist.append({max((cross[i] + internal[i], -i) for i in ids): 1})
            continue
        outcomes = Counter()
        for trial in permutations(totals):
            outcomes[max((cross[i] + v, -i) for i, v in zip(ids, trial))] += 1
        hist.append(outcomes)
    total = correct = changed = 0
    for case in product(*(z.items() for z in hist)):
        winner = -max(item for item, count in case)[1]
        weight = prod(count for item, count in case)
        total += weight
        correct += weight * (ex[winner] or 0)
        changed += weight * (winner not in groups[reference])
    return Fraction(correct, total), Fraction(changed, total)


def decisions(q, model, ledger):
    ids = range(len(q.labels))
    groups = {g: [i for i in ids if q.labels[i] == g] for g in dict.fromkeys(q.labels)}
    assert all(len({q.ex[i] for i in members}) == 1 for members in groups.values())
    cross, internal = [0] * len(ids), [0] * len(ids)
    correct = Counter()
    for pair, outcomes in zip(q.pairs, wins(q, model), strict=True):
        i, j = pair["i"], pair["j"]
        scores = internal if q.labels[i] == q.labels[j] else cross
        for w in outcomes:
            scores[w] += 1
        if q.ex[i] != q.ex[j]:
            bucket = int(q.success[i]) + int(q.success[j])
            correct[bucket, "pairs"] += 1
            correct[bucket, "correct"] += sum(q.ex[w] for w in outcomes)
            correct[bucket, "flips"] += int(outcomes[0] != outcomes[1])
    equal = [cross[i] + len(groups[q.labels[i]]) - 1 for i in ids]
    full = [cross[i] + internal[i] for i in ids]
    assert all(sum(full[i] - equal[i] for i in members) == 0 for members in groups.values())
    a, b, c = (leader(points, ids) for points in (cross, equal, full))
    assert ledger.winner == c and ledger.cross_calls == sum(cross)
    ga, gb, gc = (q.labels[i] for i in (a, b, c))
    assert ga == gb or len(groups[ga]) < len(groups[gb])
    assert gb == gc or ledger.needs_within
    alt, shifts = relabel(cross, internal, groups, q.ex, gb)
    assert ledger.needs_within or shifts == 0
    within = ledger.cross_loss_G_within
    assert ledger.needs_within == (within > 0)

    # For a changed group, distinguish a higher group maximum from a
    # higher score for the particular SQL statement that eventually wins.
    def top(group, score):
        return max(score[i] for i in groups[group])

    valid = controls(q)["valid_vote"]
    freq = Counter(q.labels[i] for i in ids if q.success[i])
    distinct = max(freq, key=lambda g: (freq[g], -g), default=0)
    counts = Counter(q.labels[i] for i in q.draws if q.success[i])
    if len(counts) <= 1:
        kind = "one" if counts else "none"
    else:
        kind = "tie" if list(counts.values()).count(max(counts.values())) > 1 else "unique"

    def value(i):
        return q.ex[i] or 0

    row = {
        "panel": q.panel,
        "db": q.db,
        "qid": q.qid,
        "model": model,
        "scored": int(q.ex[0] is not None),
        "all_ok": all(q.success),
        "repeats": len(q.draws) > len(ids),
        "mixed": 1 < len(groups) < len(ids),
        "kind": kind,
        "omit": a,
        "split": b,
        "copeland": c,
        "vote": valid,
        "distinct": distinct,
        "omit_ex": value(a),
        "split_ex": value(b),
        "full_ex": value(c),
        "vote_ex": value(valid),
        "distinct_ex": value(distinct),
        "step1": value(b) - value(a),
        "step2": value(c) - value(b),
        "gap": value(c) - value(valid),
        "repeat_gain": value(valid) - value(distinct),
        "need": ledger.needs_within,
        "change1": ga != gb,
        "change2": gb != gc,
        "same_calls": within if gb == gc else 0,
        "different_calls": within if gb != gc else 0,
        "larger": gb != gc and len(groups[gc]) > len(groups[gb]),
        "promoted": gb != gc and full[c] > equal[c],
        "raised": gb != gc and top(gc, full) > top(gc, equal),
        "fell": gb != gc and top(gb, full) < top(gb, equal),
        "alt_ex": alt,
        "alt_changed": shifts,
        "skipped_winner": (not q.success[c] and q.panel == "dpc" and q.status[c] == "volatile"),
        "failed_winner": not q.success[c],
        "vote_change": q.labels[valid] != q.labels[distinct],
    }
    pair = {
        "panel": q.panel,
        "db": q.db,
        "qid": q.qid,
        "model": model,
        "matched_wording": not getattr(q, "changed_question", False),
    }
    for k in range(3):
        for name in ("pairs", "correct", "flips"):
            pair[name + str(k)] = correct[k, name]
    return row, pair


def span(x, label):
    """Paired total after omitting one database, in the original units."""
    assert len(x)
    values = x[label].sum() - x.groupby("db")[label].sum()
    return {label + "_omit_min": values.min(), label + "_omit_max": values.max()}


def components(x, subset):
    base = {
        "panel": x.panel.iloc[0],
        "model": x.model.iloc[0],
        "subset": subset,
        "lists": len(x),
        "scored": x.scored.sum(),
    }
    e = x[x.mixed]
    aligned = [Fraction(int(y.full_ex)) - y.alt_ex for y in x.itertuples()]
    omitted = Counter()
    for db, part in zip(x.db, aligned):
        omitted[db] += part
    total = sum(aligned)
    # The mean can change only on lists that have both a right and a wrong
    # outcome in the support. The recorded assignment itself is in the support.
    active = x.alt_ex.map(lambda v: 0 < v < 1)
    variable = x[active]
    assert variable.scored.eq(1).all()
    assert all(r.alt_ex == r.full_ex for r in x[~active].itertuples())
    assert total == int(variable.full_ex.sum()) - sum(variable.alt_ex)
    return dict(
        **base,
        mixed=len(e),
        need=x.need.sum(),
        changed=x.change2.sum(),
        unchanged_needed=x.need.sum() - x.change2.sum(),
        within_same=x.same_calls.sum(),
        within_changed=x.different_calls.sum(),
        larger=x.larger.sum(),
        winner_gained=x.promoted.sum(),
        new_group_max_rose=x.raised.sum(),
        old_group_max_fell=x.fell.sum(),
        omit_correct=x.omit_ex.sum(),
        split_correct=x.split_ex.sum(),
        full_correct=x.full_ex.sum(),
        first_fixes=(x.step1 > 0).sum(),
        first_harms=(x.step1 < 0).sum(),
        second_fixes=(x.step2 > 0).sum(),
        second_harms=(x.step2 < 0).sum(),
        step1=x.step1.sum(),
        step2=x.step2.sum(),
        **span(x, "step1"),
        **span(x, "step2"),
        **span(x, "difference"),
        relabeled_correct=float(sum(x.alt_ex)),
        relabeled_changes=float(sum(x.alt_changed)),
        relabeled_gain_over_split=float(sum(x.alt_ex) - int(x.split_ex.sum())),
        full_gain_over_relabeled=float(total),
        align_omit_min=float(total - max(omitted.values())),
        align_omit_max=float(total - min(omitted.values())),
        variable_lists=len(variable),
        variable_split_correct=variable.split_ex.sum(),
        variable_relabeled_correct=float(sum(variable.alt_ex)),
        variable_full_correct=variable.full_ex.sum(),
    )


def voting(x):
    tests = [
        ("all", x),
        ("all_success", x[x.all_ok]),
        ("no_repeats", x[~x.repeats]),
        ("repeats", x[x.repeats]),
        ("no_repeats_success", x[(~x.repeats) & x.all_ok]),
        ("at_least_one", x[x.kind != "none"]),
        ("multiple", x[x.kind.isin(["unique", "tie"])]),
    ]
    for name, d in tests + list(x.groupby("kind")):
        if d.empty:
            continue
        yield dict(
            panel=d.panel.iloc[0],
            model=d.model.iloc[0],
            subset=name,
            lists=len(d),
            scored=d.scored.sum(),
            databases=d.db.nunique(),
            distinct_correct=d.distinct_ex.sum(),
            vote_correct=d.vote_ex.sum(),
            full_correct=d.full_ex.sum(),
            repeated_changes=d.vote_change.sum(),
            repeated_fixes=(d.repeat_gain > 0).sum(),
            repeated_harms=(d.repeat_gain < 0).sum(),
            full_fixes=(d.gap > 0).sum(),
            full_harms=(d.gap < 0).sum(),
            gap=d.gap.sum(),
            **span(d, "gap"),
            **span(d, "repeat_gain"),
            full_fixes_on_screened_sql=((d.gap > 0) & d.skipped_winner).sum(),
            full_harms_on_unavailable_sql=((d.gap < 0) & d.failed_winner).sum(),
        )


def pair_quality(x):
    """Call-weighted by default. For the common question subset, weight questions equally."""
    for (panel, model), d in x.groupby(["panel", "model"]):
        for k in ("0", "1", "2", "all"):
            subset = list("012") if k == "all" else [k]
            pairs, correct, flips = (
                sum(d[name + t] for t in subset) for name in ["pairs", "correct", "flips"]
            )
            count = pairs.sum()
            if not count:
                continue
            usable = pairs > 0
            n = pairs[usable].groupby(d.db).sum()
            hits = correct[usable].groupby(d.db).sum()
            omitted = 50 * (correct.sum() - hits) / (count - n)
            yield {
                "panel": panel,
                "model": model,
                "successes": k,
                "questions": usable.sum(),
                "databases": len(n),
                "pairs": count,
                "flips": flips.sum(),
                "correct": correct.sum(),
                "accuracy_pct": 50 * correct.sum() / count,
                "omit_min_pct": omitted.min(),
                "omit_max_pct": omitted.max(),
            }
    ok = x[x.matched_wording & x.pairs2.gt(0)]
    both = ok[ok.duplicated(["model", "qid"], keep=False)]
    assert both.groupby(["model", "qid"]).panel.nunique().eq(2).all()
    for (panel, model), d in both.groupby(["panel", "model"]):
        score = 50 * d.correct2 / d.pairs2
        reduced = (score.sum() - score.groupby(d.db).sum()) / (len(d) - d.db.value_counts())
        yield {
            "panel": panel,
            "model": model,
            "successes": "paired_questions",
            "questions": len(d),
            "databases": d.db.nunique(),
            "pairs": d.pairs2.sum(),
            "flips": d.flips2.sum(),
            "correct": d.correct2.sum(),
            "accuracy_pct": score.mean(),
            "omit_min_pct": reduced.min(),
            "omit_max_pct": reduced.max(),
        }


def build(root, panels):
    raw = root / "diagnostic-rows"
    offline = pd.read_csv(raw / "offline.csv")
    selected = offline[(offline.k == 2) & ((offline.cohort == "DPC-new") | (offline.draws == 8))]
    ledger = {("dpc" if z.draws == 5 else "ops", z.qid, z.model): z for z in selected.itertuples()}
    assert len(ledger) == len(selected) == 7608
    records, pair_rows = [], []
    for name, panel in panels.items():
        for q in panel.values():
            if q.old:
                continue
            for model in JUDGES:
                score, pair = decisions(q, model, ledger.pop((name, q.qid, model)))
                records.append(score)
                pair_rows.append(pair)
    assert not ledger
    writecsv(raw / "scores.csv", records)
    writecsv(raw / "executable-pairs.csv", pair_rows)
    x, y = pd.DataFrame(records), pd.DataFrame(pair_rows)
    x["difference"] = x.step1 - x.step2
    recorded = matrix(root)
    scores, ballots = [], []
    for _, d in x.groupby(["panel", "model"]):
        scores.append(components(d, "all"))
        scores.append(components(d[d.all_ok], "all_success"))
        ballots.extend(voting(d))
    folder = root / "diagnostics"
    for name, rows in (
        ("scores", scores),
        ("ballots", ballots),
        ("executable-pairs", list(pair_quality(y))),
        ("vote-length", list(length_controls(panels, recorded))),
        ("added-draws", list(added_draws(root, panels, recorded))),
    ):
        pd.DataFrame(rows).to_csv(folder / (name + ".csv"), index=False, float_format="%.9f")


def length_controls(panels, recorded):
    """Keep draws in source order and use the measured Full winners at each length."""
    rows = []
    for z in recorded.itertuples():
        q = panels[z.panel][z.qid]
        if q.old:
            continue
        draws = q.draws[: z.draws]
        assert len(set(draws)) == z.n
        freq = Counter(q.labels[i] for i in draws if q.success[i])
        pick = max(freq, key=lambda g: (freq[g], -g), default=0)
        valid = q.ex[pick] is not None
        assert pick < z.n and z.winner < z.n
        if len(freq) <= 1:
            kind = "none" if not freq else "one"
        else:
            kind = "tie" if list(freq.values()).count(max(freq.values())) > 1 else "unique"
        rows.append(
            {
                "suite": z.suite,
                "model": z.model,
                "k": z.k,
                "qid": z.qid,
                "db": z.db,
                "scored": valid,
                "kind": kind,
                "vote": q.ex[pick] or 0,
                "full": q.ex[z.winner] or 0,
                "gap": (q.ex[z.winner] or 0) - (q.ex[pick] or 0),
                "clean": (z.n == z.draws and bool(z.all_success)),
                "eight": (z.panel == "ops" and len(q.labels) == 8 and all(q.success)),
            }
        )
    x = pd.DataFrame(rows)
    for (suite, model, k), d in x.groupby(["suite", "model", "k"]):
        subsets = [("all", d), ("distinct_success", d[d.clean])]
        if suite == "OmniSQL-5":
            assert d[d.eight].clean.all()
            subsets.append(("matched_eight", d[d.eight]))
        for subset, f in subsets:
            for kind, u in [("all", f), *list(f.groupby("kind"))]:
                yield dict(
                    suite=suite,
                    model=model,
                    k=k,
                    subset=subset,
                    kind=kind,
                    lists=len(u),
                    scored=u.scored.sum(),
                    databases=u.db.nunique(),
                    valid_vote=u.vote.sum(),
                    full=u.full.sum(),
                    fixes=(u.gap > 0).sum(),
                    harms=(u.gap < 0).sum(),
                    gap=u.gap.sum(),
                    **span(u, "gap"),
                )


def append_prefix_choices(q, lookup, rows):
    """Use source indices for SQL and the first member index for a group."""
    m, n = q.first5, len(q.labels)
    group_size = Counter(q.labels)
    counts = Counter(q.labels[i] for i in q.draws if q.success[i])
    best_good = max((v for g, v in counts.items() if q.ex[g]), default=0)
    best_bad = max((v for g, v in counts.items() if q.ex[g] == 0), default=0)

    def vote(t):
        freq = Counter(q.labels[i] for i in q.draws[:t] if q.success[i])
        return max(freq, key=lambda g: (freq[g], -g), default=0)

    def record(model, k, a, b):
        assert a < m and b < n
        change = (q.ex[b] or 0) - (q.ex[a] or 0)
        new_opportunity = any(q.ex) and not any(q.ex[:m])
        assert not (new_opportunity and change > 0 and b < m)
        new_win = q.labels[b] >= m
        assert not new_win or b >= m
        if new_opportunity and k == 0:
            if best_good == best_bad == 0:
                assert b == 0 and change == 0
            elif best_good != best_bad:
                assert (change > 0) == (best_good > best_bad)
        rows.append(
            {
                "model": model,
                "k": k,
                "db": q.db,
                "qid": q.qid,
                "scored": q.ex[0] is not None,
                "all_ok": all(q.success),
                "distinct": n == 8,
                "new_sql": n > m,
                "new_group": len(set(q.labels)) > len(set(q.labels[:m])),
                "earlier": a,
                "later": b,
                "opportunity5": any(q.ex[:m]),
                "opportunity8": any(q.ex),
                "new_opportunity": new_opportunity,
                "converted": new_opportunity and change > 0,
                "correct5": q.ex[a] or 0,
                "correct8": q.ex[b] or 0,
                "net": change,
                "outside": b >= m,
                "fix": change > 0,
                "harm": change < 0,
                "fix_old": change > 0 and b < m,
                "harm_old": change < 0 and b < m,
                "group_change": q.labels[a] != q.labels[b],
                "new_group_winner": new_win,
                "fixed_new_group": change > 0 and new_win,
                "harmed_new_group": change < 0 and new_win,
                "fixed_old_group": change > 0 and not new_win,
                "harmed_old_group": change < 0 and not new_win,
                "singleton_new_harm": change < 0 and new_win and group_size[q.labels[b]] == 1,
                "unavailable_new_harm": change < 0 and new_win and not q.success[b],
                "no_good_vote": new_opportunity and not best_good,
                "behind": new_opportunity and 0 < best_good < best_bad,
                "tied": new_opportunity and 0 < best_good == best_bad,
                "ahead": new_opportunity and best_good > best_bad,
            }
        )

    record("valid_vote", 0, vote(5), vote(8))
    for model in JUDGES:
        answered = wins(q, model)
        for k in [1, 2]:
            prior = [0] * n
            added = [0] * n
            for pair, obs in zip(q.pairs, answered, strict=True):
                for w in obs[:k]:
                    (prior if pair["j"] < m else added)[w] += 1
            first = lookup[model, k, q.qid, 5]
            last = lookup[model, k, q.qid, 8]
            a, b = first.winner, last.winner
            assert a == leader(prior, range(m))
            assert b == leader([u + v for u, v in zip(prior, added)], range(n))
            if a != b and b < m:
                assert added[b] > added[a]
            record(model, k, a, b)


def added_draws(root, panels, recorded):
    """Join the two nested winners, then account for each change in correctness."""
    lookup = {(z.model, z.k, z.qid, z.draws): z for z in recorded.itertuples() if z.panel == "ops"}
    rows = []
    for q in panels["ops"].values():
        append_prefix_choices(q, lookup, rows)
    writecsv(root / "diagnostic-rows" / "added-draws.csv", rows)
    x = pd.DataFrame(rows)
    totals = [
        "scored",
        "new_sql",
        "new_group",
        "opportunity5",
        "opportunity8",
        "new_opportunity",
        "converted",
        "correct5",
        "correct8",
        "net",
        "outside",
        "fix",
        "harm",
        "fix_old",
        "harm_old",
        "group_change",
        "new_group_winner",
        "fixed_new_group",
        "harmed_new_group",
        "fixed_old_group",
        "harmed_old_group",
        "singleton_new_harm",
        "unavailable_new_harm",
        "no_good_vote",
        "behind",
        "tied",
        "ahead",
    ]
    for (model, k), d in x.groupby(["model", "k"]):
        assert len(d) == 1534
        for tag, u in [
            ("all", d),
            ("all_success", d[d.all_ok]),
            ("distinct_success", d[d.all_ok & d.distinct]),
            ("same_groups", d[~d.new_group & d.new_sql]),
            ("same_sql", d[~d.new_sql]),
        ]:
            assert u.correct8.sum() - u.correct5.sum() == u.net.sum()
            assert (u.fixed_new_group.astype(int) + u.fixed_old_group == u.fix).all()
            assert (u.harmed_new_group.astype(int) + u.harmed_old_group == u.harm).all()
            assert (
                sum(u[a].sum() for a in ["no_good_vote", "behind", "tied", "ahead"])
                == u.new_opportunity.sum()
            )
            assert (
                u.net.sum()
                == u.fixed_new_group.sum()
                - u.harmed_new_group.sum()
                + u.fixed_old_group.sum()
                - u.harmed_old_group.sum()
            )
            yield dict(
                model=model,
                k=k,
                subset=tag,
                lists=len(u),
                **{name: u[name].sum() for name in totals},
                net_old=u.fix_old.sum() - u.harm_old.sum(),
                net_new_group=u.fixed_new_group.sum() - u.harmed_new_group.sum(),
                net_existing_group=u.fixed_old_group.sum() - u.harmed_old_group.sum(),
                **span(u, "net"),
            )
