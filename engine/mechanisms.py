"""Post hoc accounting for the measured schedules. No inference or new policy runs."""

from itertools import combinations

import numpy as np
import pandas as pd
from files import outfile, stream, wins
from flow import possible_by_flow
from possible import feasible
from replay import _edges, _matrix, _schedule, _small

SETTING = ["model", "mode", "load"]
BLOCK = SETTING + ["round"]
MATCH = BLOCK + ["qid"]
MATCHED = {"loss-G": "loss", "cross_loss-G": "priority", "full": "full"}
DETAIL = "diagnostic-rows"


def save(frame, path):
    frame.to_csv(path, index=False, float_format="%.10g", lineterminator="\n")


def cross_only(groups, k, decisions):
    """Mask all internal outcomes. Index the remaining judgments by pair and prompt."""
    scores, unread = [0] * len(groups), []
    for i, j in combinations(range(len(groups)), 2):
        for direction in range(k):
            if groups[i] == groups[j]:
                unread.append((i, j))
            else:
                w = decisions[i, j, direction]
                assert w in (i, j)
                scores[w] += 1
    opts = feasible(len(groups), scores, unread)
    # Compare complete candidate sets, before mapping candidates to result groups.
    assert opts == possible_by_flow(tuple(scores), tuple(unread))
    return len({groups[c] for c in opts})


def replay_rows(root, panels):
    paths = sorted((root / "ledgers").glob("matrix-*/*-questions.csv"))
    x = pd.concat((pd.read_csv(f) for f in paths), ignore_index=True)
    assert len(x) == 28544
    x["k"] = x.prompts.map({"single": 1, "dual": 2})
    x["cohort"] = np.select(
        [x.panel == "ops", x.old == 1], ["OmniSQL", "DPC-original"], default="DPC-new"
    )
    x["cross_calls"] = x.k * (x.pairs - x.matching)
    x["winner_full"] = (x.n - 1) * x.k
    for order in ("source", "loss", "cross", "cross_loss"):
        x[order + "_rivals"] = x[order + "_R"] - x[order + "_winner_calls"]
        assert x[order + "_rivals"].ge(0).all()
        assert x[order + "_winner_calls"].le(x.winner_full).all()
    assert x.loss_winner_calls.eq(x.winner_full).all()
    x["extra_winner"] = x.loss_winner_calls - x.source_winner_calls
    x["saved_rivals"] = x.source_rivals - x.loss_rivals
    x["cross_extra_rivals"] = x.cross_rivals - x.source_rivals
    assert (x.saved_rivals - x.extra_winner == x.source_R - x.loss_R).all()
    remaining = []
    for z in x.itertuples():
        q = panels[z.panel][z.qid]
        decisions = {
            (edge["i"], edge["j"], t): w
            for edge, pair in zip(q.pairs, wins(q, z.model), strict=True)
            for t, w in enumerate(pair)
        }
        remaining.append(cross_only(q.groups[: z.n], z.k, decisions))
    x["groups_left"] = remaining
    x["needs_within"] = x.groups_left > 1
    for order in ("cross", "cross_loss"):
        assert x.needs_within.eq(x[order + "_G"] > x.cross_calls).all()
    assert (x.loc[x.stratum != "mixed", "adaptive_G_delta"] == 0).all()
    assert x.cross_loss_G_within.eq((x.cross_loss_G - x.cross_calls).clip(lower=0)).all()
    for order in ("loss", "cross_loss"):
        within = x[order + "_G_within"]
        assert (within % x.k == 0).all() and within.le(x[order + "_G"]).all()
        x[order + "_within_pairs"] = within // x.k
        x[order + "_across_pairs"] = (x[order + "_G"] - within) // x.k
    x["within_pairs_saved"] = x.loss_within_pairs - x.cross_loss_within_pairs
    x["across_pairs_added"] = x.cross_loss_across_pairs - x.loss_across_pairs
    assert ((x.across_pairs_added - x.within_pairs_saved) * x.k == x.adaptive_G_delta).all()
    x["added"] = x.adaptive_G_delta.clip(lower=0)
    x["saved"] = (-x.adaptive_G_delta).clip(lower=0)
    x["floor_excess"] = (x.cross_calls + x.k - x.loss_G).clip(lower=0) * x.needs_within
    assert x.floor_excess.le(x.added).all()
    names = [
        "cohort",
        "db",
        "qid",
        "model",
        "k",
        "draws",
        "n",
        "groups",
        "stratum",
        "all_success",
        "winner",
        "winner_full",
        "source_winner_calls",
        "loss_winner_calls",
        "source_rivals",
        "loss_rivals",
        "extra_winner",
        "saved_rivals",
        "cross_extra_rivals",
        "cross_calls",
        "groups_left",
        "needs_within",
        "loss_G",
        "cross_loss_G",
        "adaptive_G_delta",
        "added",
        "saved",
        "floor_excess",
        "loss_G_within",
        "cross_loss_G_within",
        "within_pairs_saved",
        "across_pairs_added",
    ]
    save(x[names], root / DETAIL / "offline.csv")
    return x


def minimum_pairs(n, width, choices, winner):
    """Same complete-pair subsets as the acquisition diagnostic, exact SQL only."""
    assert n <= 5
    table, powers = _small(n, width)
    offsets = [
        unit * (width + 1 - pair.count(i))
        for (i, _), unit, pair in zip(_edges(n), powers, choices, strict=True)
    ]
    unknown = len(table) - 1
    state = [unknown] * (1 << len(choices))
    best = len(choices)
    for mask in range(len(state)):
        if mask:
            bit = mask & -mask
            state[mask] = state[mask ^ bit] - offsets[bit.bit_length() - 1]
        possible = table[state[mask]]
        assert possible & (1 << winner)
        if possible == 1 << winner:
            best = min(best, mask.bit_count())
    return best * width


def exact_cost(root, x, panels):
    """Hindsight accounting, never consulted by an evaluation order."""
    rows, example = [], []
    for z in x.itertuples():
        q = panels[z.panel][z.qid]
        labels, pairs = _matrix(q, wins(q, z.model), z.draws)
        votes = tuple(p[: z.k] for p in pairs)
        w, n = z.winner, z.n
        edges = _edges(n)
        assert n == len(labels) and z.loss_winner_calls == (n - 1) * z.k
        lost = [
            (i, j)
            for (i, j), v in zip(edges, votes, strict=True)
            if w in (i, j)
            for h in v
            if h != w
        ]
        d = len(lost)
        small = minimum_pairs(n, z.k, votes, w) if n <= 5 else None
        base, extra, position = small, None, None
        if z.k == 1:
            base = n - 1 if d == 0 else (n - 1) * d + w
            assert small is None or small == base
            # All winner pairs were observed. A loss charged to the winner
            # contributes nothing to the exclusion of any rival.
            extra = z.loss_R - base - d
            assert extra >= 0
            if w == 0 and d == 1:
                position = lost[0][1]
            if (z.panel, z.draws, z.model, z.qid) == ("ops", 8, "q14", 1236):
                lookup = dict(zip(edges, votes, strict=True))
                for name, calls in (("source", z.source_R), ("loss", z.loss_R)):
                    trace = []
                    r, _ = _schedule(labels, votes, z.k, name, trace)
                    assert r == (calls, w)
                    for step, (i, j) in enumerate(trace, 1):
                        example.append((name, step, i, j, lookup[i, j][0]))
        if base is not None:
            assert base <= min(z.source_R, z.loss_R, z.cross_R, z.cross_loss_R)
        rows.append(
            dict(
                panel=z.panel,
                cohort=z.cohort,
                draws=z.draws,
                model=z.model,
                prompts=z.prompts,
                k=z.k,
                db=z.db,
                qid=z.qid,
                n=n,
                winner=w,
                winner_losses=d,
                source=z.source_R,
                losses=z.loss_R,
                enumerated=small,
                minimum=base,
                excess_rivals=extra,
                loss_position=position,
            )
        )
    data = pd.DataFrame(rows)
    assert len(data) == 28544 and data.enumerated.count() == 21928
    assert (data.minimum.isna() == ((data.k == 2) & (data.n > 5))).all()
    save(data, root / DETAIL / "minimum.csv")
    save(
        pd.DataFrame(example, columns=["order", "step", "i", "j", "winner"]),
        root / DETAIL / "question-1236.csv",
    )
    records = []
    fields = ["cohort", "draws", "model", "k"]
    for key, g in data.groupby(fields):
        sets = {"all": g}
        if key[3] == 1:
            sets["unbeaten"] = g[g.winner_losses == 0]
            sets["beaten"] = g[g.winner_losses > 0]
            if key[1] == 8:
                focus = g[(g.n == 8) & g.loss_position.notna()]
                sets["first_loss_against_B"] = focus[focus.loss_position == 1]
                sets["first_loss_against_C_to_H"] = focus[focus.loss_position > 1]
        else:
            # Separate and label incomplete coverage. Never sum a partly missing column.
            if g.minimum.isna().any():
                sets["m_le_5"] = g[g.n <= 5]
        for label, s in sets.items():
            a, b = int(s.source.sum()), int(s.losses.sum())
            full = s.minimum.notna().all()
            opt = int(s.minimum.sum()) if full else None
            records.append(
                dict(
                    zip(fields, key),
                    subset=label,
                    lists=len(s),
                    source=a,
                    losses=b,
                    smaller=int((s.losses < s.source).sum()),
                    larger=int((s.losses > s.source).sum()),
                    winner_losses=int(s.winner_losses.sum()),
                    enumerated=int(s.enumerated.count()),
                    covered=int(s.minimum.count()),
                    minimum=opt,
                    at_minimum=int((s.losses == s.minimum).sum()) if full else None,
                    gap_closed_pct=100 * (a - b) / (a - opt) if full and a > opt else None,
                    excess_rivals=int(s.excess_rivals.sum()) if key[3] == 1 else None,
                )
            )
    out = pd.DataFrame(records)
    save(out, root / "diagnostics/minimum.csv")
    all8 = out[(out.draws == 8) & (out.k == 1) & (out.subset == "all")]
    assert len(all8) == 4 and (all8.lists == 1534).all()
    assert (out.loc[out.subset == "unbeaten", "larger"] == 0).all()
    assert (all8.losses - all8.minimum == all8.winner_losses + all8.excess_rivals).all()
    return dict(
        enumerations=int(data.enumerated.count()),
        formula_checks=int(data.query("k==1").enumerated.count()),
        all_single=int(data.k.eq(1).sum()),
        example_pairs=len(example),
    )


def alternatives(root, x):
    """Two one-factor changes from Source R. Compare Cross G separately."""
    z = x[x.stratum == "mixed"].copy()
    group = ["cohort", "draws", "model", "k"]
    fields = ["source_R", "source_G", "cross_G", "loss_R", "loss_G", "cross_loss_G"]
    prefix = z[(z.cohort == "OmniSQL") & (z.draws == 5)]
    ids = set(prefix.qid)
    both = z[(z.cohort == "OmniSQL") & z.qid.isin(ids)].copy()
    assert len(ids) == 598 and len(both) == 2 * 8 * 598
    assert both.groupby(["draws", "model", "k"]).qid.nunique().eq(598).all()
    for name in ("source", "loss", "cross", "cross_loss"):
        assert (z[name + "_G"] <= z[name + "_R"]).all()

    def block(frame, subset):
        metrics = frame.groupby(group)[fields].sum()
        metrics["lists"] = frame.groupby(group).size()
        metrics["subset"] = subset
        metrics["reorder_saved"] = metrics.source_R - metrics.loss_R
        metrics["relax_saved"] = metrics.source_R - metrics.source_G
        metrics["relax_after_reorder_saved"] = metrics.loss_R - metrics.loss_G
        metrics["cross_minus_losses_G"] = metrics.cross_G - metrics.loss_G
        metrics["cross_G_minus_losses_R"] = metrics.cross_G - metrics.loss_R
        assert (
            metrics.cross_G_minus_losses_R
            == metrics.cross_minus_losses_G - metrics.relax_after_reorder_saved
        ).all()
        return metrics.reset_index()

    main = block(z, "mixed")
    assert len(main) == 32 and (main.reorder_saved > main.relax_saved).all()
    matched = block(both, "mixed_at_five")
    assert len(matched) == 16
    omissions = pd.concat(
        [block(both[both.db != db], db) for db in sorted(both.db.unique())], ignore_index=True
    )
    assert len(omissions) == 16 * 11
    for f in (matched, omissions):
        assert f.loc[f.draws == 5, "cross_G_minus_losses_R"].lt(0).all()
        assert f.loc[f.draws == 8, "cross_G_minus_losses_R"].gt(0).all()
    save(pd.concat([main, matched], ignore_index=True), root / "diagnostics/contracts.csv")
    save(omissions, root / DETAIL / "contract-omissions.csv")


def replay_tables(root, x):
    out = root / "diagnostics"
    key = ["cohort", "draws", "model", "k"]
    z = x[x.stratum == "mixed"].copy()
    z["size"] = np.where(z.n == 8, "eight", "shorter")
    z["group_count"] = np.where(z.groups == 2, "two", "three_plus")
    z["within_delta"] = z.adaptive_G_delta * z.needs_within
    z["across_delta"] = z.adaptive_G_delta - z.within_delta
    metrics = dict(
        lists=("qid", "size"),
        winner_extra=("extra_winner", "sum"),
        rivals_saved=("saved_rivals", "sum"),
        cross_extra_rivals=("cross_extra_rivals", "sum"),
        need=("needs_within", "sum"),
        sufficient_delta=("across_delta", "sum"),
        needed_delta=("within_delta", "sum"),
        signed=("adaptive_G_delta", "sum"),
        added=("added", "sum"),
        saved=("saved", "sum"),
        floor_excess=("floor_excess", "sum"),
        mean_cross=("cross_calls", "mean"),
        mean_loss=("loss_G", "mean"),
        within_pairs_saved=("within_pairs_saved", "sum"),
        across_pairs_added=("across_pairs_added", "sum"),
    )
    overall = z.groupby(key, as_index=False).agg(**metrics)
    assert (
        len(overall) == 32
        and (overall.needed_delta > 0).all()
        and (overall.sufficient_delta < 0).all()
    )
    assert (overall.cross_extra_rivals > 0).all()
    paired = overall[overall.draws == 8].pivot(
        index="model", columns="k", values="within_pairs_saved"
    )
    assert (paired[2] > paired[1]).all()
    save(overall, out / "schedules.csv")
    omni = z[z.draws == 8].copy()
    group_key = ["model", "k", "size", "group_count"]

    def breakdown(data):
        result = data.groupby(group_key, as_index=False).agg(**metrics)
        assert len(result) == 32 and ((result.signed < 0) == (result.group_count == "two")).all()
        return result

    groups = breakdown(omni)
    sensitivity = []
    for name, data in (("all", omni), ("successful", omni[omni.all_success == 1])):
        for db in ["none"] + sorted(omni.db.unique()):
            tmp = breakdown(data[data.db != db])
            sensitivity.append(tmp[group_key + ["lists", "signed"]].assign(sample=name, omitted=db))
    save(pd.concat(sensitivity, ignore_index=True), root / DETAIL / "group-omissions.csv")
    save(groups, out / "groups.csv")
    # Both lists are mixed, the number of groups is unchanged, and all eight draws differ.
    join = ["db", "qid", "model", "k"]
    prefix = z[(z.cohort == "OmniSQL") & (z.draws == 5)]
    both = omni[omni.n.eq(8)].merge(prefix, on=join, validate="1:1", suffixes=("_8", "_5"))
    both = both[both.groups_8 == both.groups_5].copy()
    assert both.n_5.eq(5).all()
    nested = both.groupby(["model", "k", "group_count_8"], as_index=False).agg(
        lists=("qid", "size"),
        mean_cross_5=("cross_calls_5", "mean"),
        mean_cross_8=("cross_calls_8", "mean"),
        delta_5=("adaptive_G_delta_5", "sum"),
        delta_8=("adaptive_G_delta_8", "sum"),
    )
    many = nested[nested.group_count_8 == "three_plus"]
    two = nested[nested.group_count_8 == "two"]
    assert len(many) == len(two) == 8 and many.lists.eq(55).all() and two.lists.eq(70).all()
    assert (many.delta_8 > many.delta_5).all() and (two[["delta_5", "delta_8"]] < 0).all().all()
    save(nested, out / "prefixes.csv")
    return overall, groups, nested


def service_blocks(root):
    """Every submitted call, including drained tails, must have contributed to both timers."""
    values = pd.DataFrame(stream("timers"))
    cells = pd.concat([pd.read_csv(f) for f in sorted((root / "ledgers").glob("live-*/cells.csv"))])
    key = BLOCK + ["arm"]
    blocks = cells[key + ["calls"]].merge(values, on=key, validate="1:1")
    assert len(blocks) == len(cells) == len(values) == 648
    assert blocks.calls.sum() == 839094
    for metric in ("queue", "prefill"):
        assert blocks[metric + "_count"].eq(blocks.calls).all()
        assert blocks[metric + "_seconds"].ge(0).all()
    return blocks


def intervals(admitted, delivered, calls, dual):
    """Union of intervals with an outstanding call, clipped at delivery."""
    end, busy, gaps = admitted, 0, []
    for call in calls:
        start, finish = call[5:7]
        assert admitted <= start <= finish and start <= delivered
        busy += max(0, min(delivered, finish) - max(start, end))
        end = max(end, finish)
    exposed = delivered - admitted - busy
    assert exposed >= 0
    if dual:
        previous = admitted
        assert len(calls) % 2 == 0
        for i in range(0, len(calls), 2):
            a, b = calls[i : i + 2]
            assert a[0] == b[0] and a[1] == 0 and b[1] == 1
            assert previous <= a[5] <= b[5]
            gaps.append(a[5] - previous)
            previous = max(a[6], b[6])
        assert previous <= delivered
        gaps.append(delivered - previous)
        assert sum(gaps) == exposed
    return busy, exposed, gaps


def live_rows(root, panels, offline):
    qs = panels["dpc"]
    old = offline[offline.cohort == "DPC-original"]
    frozen = {(z.qid, z.model, z.k): z.needs_within for z in old.itertuples()}
    records, windows, example = [], [], []
    responses = {}
    for model in (7, 14, 32):
        for blk in stream("live-q" + str(model)):
            task = blk["task"]
            if task["arm"] not in MATCHED:
                if task["mode"] == "dual":
                    for row in blk["rows"]:
                        admitted, delivered, calls = row[3], row[4], row[-1]
                        assert not row[-2]
                        _, _, gaps = intervals(admitted, delivered, calls, True)
                        windows.extend((model, task["load"], task["arm"], ns) for ns in gaps)
                continue
            arm = MATCHED[task["arm"]]
            k = 1 + (task["mode"] == "dual")
            for (
                qid,
                planned,
                arrival,
                admitted,
                delivered,
                pick,
                _,
                seen,
                outstanding,
                calls,
            ) in blk["rows"]:
                q = qs[qid]
                g = q.groups
                key = dict(
                    model=model, mode=task["mode"], load=task["load"], round=task["round"], qid=qid
                )
                assert len(seen) + outstanding == len(calls)
                assert all(c[5] <= d[5] for c, d in zip(calls, calls[1:]))
                inside = [g[q.pairs[c[0]]["i"]] == g[q.pairs[c[0]]["j"]] for c in calls]
                across = [not flag for flag in inside]
                common = dict(**key, planned_ns=planned, db=q.db, n=len(g), groups=len(set(g)))
                # Match on the unordered pair index and the exact prompt order.
                # Keep all submitted calls, even pending calls for k=1.
                observed = {(c[0], c[1]): c[4] for c in calls}
                assert len(observed) == len(calls)
                triple = tuple(key[h] for h in MATCH)
                assert arm not in responses.setdefault(triple, {})
                responses[triple][arm] = observed
                if arm == "full":
                    common["full_across"] = sum(across)
                    outcomes = {(q.pairs[c[0]]["i"], q.pairs[c[0]]["j"], c[1]): c[4] for c in calls}
                    assert len(outcomes) == k * len(q.pairs) and not outstanding
                    common.update(
                        needs_within=cross_only(g, k, outcomes) > 1,
                        frozen=frozen[qid, "q" + str(model), k],
                    )
                else:
                    if arm == "priority":
                        assert inside == sorted(inside)
                    busy, exposed, gaps = intervals(admitted, delivered, calls, k == 2)
                    if k == 2:
                        assert not outstanding
                        windows.extend((model, task["load"], task["arm"], ns) for ns in gaps)
                    common.update(
                        sent=len(calls),
                        within=sum(inside),
                        across=sum(across),
                        observed=len(seen),
                        lag_ms=(arrival - planned) / 1e6,
                        admission_ms=(admitted - arrival) / 1e6,
                        busy_ms=busy / 1e6,
                        other_ms=exposed / 1e6,
                        ms=(delivered - planned) / 1e6,
                    )
                records.append(
                    dict(**common, arm=arm, session=blk["session"], retries=blk["failed"])
                )
                if (model, k, task["load"], task["round"], qid) == (14, 2, "high", 9, 219):
                    assert g == [0, 1, 1, 3, 4] and pick == 1
                    for i, c in enumerate(calls):
                        j = q.pairs[c[0]]
                        example.append(
                            dict(
                                arm=arm,
                                pair=i // 2 + 1,
                                left="ABCDE"[j["i"]],
                                right="ABCDE"[j["j"]],
                                prompt=c[1] + 1,
                                winner="ABCDE"[c[4]],
                                within=inside[i],
                                sent_ms=(c[5] - planned) / 1e6,
                                received_ms=(c[6] - planned) / 1e6,
                                delivery_ms=(delivered - planned) / 1e6,
                            )
                        )
    # The separate Full block supplies the label, without access to either adaptive policy.
    live = pd.DataFrame(records)
    join = MATCH + ["planned_ns", "db", "n", "groups"]
    assert len(live) == 3 * 9504

    def select(arm):
        subset = live[live.arm == arm].drop(columns="arm").dropna(axis=1, how="all")
        return subset.rename(
            columns=lambda col: col if col in join or arm == "full" else arm + "_" + col
        )

    df = select("full")
    for arm in ("loss", "priority"):
        part = select(arm)
        for field in ("sent", "within", "across", "observed"):
            part[arm + "_" + field] = part[arm + "_" + field].astype(int)
        df = df.merge(part, on=join, validate="1:1")
    assert len(df) == 9504 and df.groupby(SETTING).size().eq(1188).all()
    df["needs_within"] = df.needs_within.astype(bool)
    df["frozen"] = df.frozen.astype(bool)
    assert len(responses) == len(df)
    aligned = [responses[tuple(getattr(z, h) for h in MATCH)] for z in df.itertuples()]
    for arm in ("loss", "priority"):
        df[arm + "_disagreements"] = [
            sum(outcome != r["full"][e] for e, outcome in r[arm].items()) for r in aligned
        ]
    df["agree"] = (df.loss_disagreements + df.priority_disagreements) == 0
    df["full_across"] = df.full_across.astype(int)
    stable = df[df.agree & (df["mode"] == "dual")]
    assert (stable.needs_within == (stable.priority_sent > stable.full_across)).all()
    df["mixed"] = (df.groups > 1) & (df.groups < df.n)
    df["same"] = df.loss_session == df.priority_session
    df["clean"] = df.same & (df.loss_retries + df.priority_retries == 0)
    df["same_three"] = df.clean & (df.session == df.loss_session) & (df.retries == 0)
    for col in (
        "sent",
        "within",
        "across",
        "observed",
        "lag_ms",
        "admission_ms",
        "busy_ms",
        "other_ms",
        "ms",
    ):
        df["delta_" + col] = df["priority_" + col] - df["loss_" + col]
    assert np.allclose(
        df.delta_ms,
        df.delta_lag_ms + df.delta_admission_ms + df.delta_busy_ms + df.delta_other_ms,
        rtol=0,
        atol=1e-8,
    )
    example = pd.DataFrame(example)
    assert len(example) == 48
    assert example.groupby(["left", "right", "prompt"]).winner.nunique().eq(1).all()
    assert example[example.within].groupby("arm").pair.min().to_dict() == dict(
        full=5, loss=2, priority=10
    )
    assert example[example.arm == "loss"].winner.eq("B").all()
    save(example, root / DETAIL / "question-219.csv")
    return df, pd.DataFrame(windows, columns=["model", "load", "arm", "ns"])


def classify(df, quantile=0.99):
    frame = df.copy()
    group = frame.groupby(SETTING)
    frame["threshold"] = group.loss_ms.transform("quantile", q=quantile)
    frame["other_threshold"] = group.priority_ms.transform("quantile", q=quantile)
    frame["loss_above"] = frame.loss_ms > frame.threshold
    frame["priority_above"] = frame.priority_ms > frame.threshold
    frame["enter"] = frame.priority_above & ~frame.loss_above
    frame["exit"] = frame.loss_above & ~frame.priority_above
    return frame


def sensitivity(df, root):
    records = []

    def record(data, kind, subset, p=0.99, flag="needs_within"):
        d = classify(data, p)
        f = d[flag]
        settings = d.drop_duplicates(SETTING)
        assert len(settings) == 8
        records.append(
            dict(
                analysis=kind,
                subset=str(subset),
                percentile=100 * p,
                paired=len(d),
                higher=int((settings.other_threshold > settings.threshold).sum()),
                flagged=int(f.sum()),
                loss_flag=int(d.loss_above[f].sum()),
                priority_flag=int(d.priority_above[f].sum()),
                loss_other=int(d.loss_above[~f].sum()),
                priority_other=int(d.priority_above[~f].sum()),
            )
        )

    for p in (0.95, 0.975, 0.98, 0.99, 0.995):
        record(df, "percentile", "all", p)
    record(df, "labels", "frozen", flag="frozen")
    for fld in ("clean", "same", "same_three"):
        record(df[df[fld]], "process", fld)
    for fld in ("round", "qid", "db"):
        for value in sorted(df[fld].unique()):
            record(df[df[fld] != value], "omit_" + fld, value)
    result = pd.DataFrame(records)
    assert len(result) == 161
    save(result, root / "diagnostics" / "sensitivity.csv")
    return result


def control_time(frame, windows, root):
    dual = pd.concat(
        pd.read_csv(f) for f in sorted((root / "ledgers").glob("live-*/questions.csv"))
    )
    dual = dual[(dual["mode"] == "dual") & (dual.arm != "full")]
    assert len(dual) == 47520 and dual.outstanding.eq(0).all()
    records = []
    for (model, load, arm), g in windows.groupby(["model", "load", "arm"]):
        z = dual[(dual.model == model) & (dual.load == load) & (dual.arm == arm)]
        elapsed = z.latency_ms.sum()
        assert len(z) == 1188 and len(g) == len(z) + z.calls.sum() // 2
        if arm in MATCHED:
            check = frame[(frame["mode"] == "dual") & (frame.model == model) & (frame.load == load)]
            assert abs(g.ns.sum() / 1e6 - check[MATCHED[arm] + "_other_ms"].sum()) < 1e-6
        records.append(
            dict(
                model=model,
                load=load,
                order=arm,
                requests=len(z),
                windows=len(g),
                median_us=g.ns.median() / 1000,
                p95_us=g.ns.quantile(0.95) / 1000,
                total_ns=g.ns.sum(),
                elapsed_ms=elapsed,
                ms_per_request=g.ns.sum() / 1e6 / len(z),
                pct=g.ns.sum() / 1e4 / elapsed,
            )
        )
    controls = pd.DataFrame(records)
    assert len(controls) == 40 and len(windows) == len(dual) + dual.calls.sum() // 2
    assert len(windows) == 314597 and controls.pct.max() < 0.32
    save(controls, root / "diagnostics" / "windows.csv")
    observed_ms = controls.total_ns.sum() / 1e6
    return dict(
        windows=len(windows),
        requests=int(controls.requests.sum()),
        median_us=round(windows.ns.median() / 1000, 3),
        p95_us=round(windows.ns.quantile(0.95) / 1000, 3),
        ms_per_request=round(observed_ms / controls.requests.sum(), 5),
        pct=round(100 * observed_ms / controls.elapsed_ms.sum(), 5),
        max_cell_pct=round(controls.pct.max(), 5),
    )


def elapsed_times(d, blocks, root):
    """Non-overlapping two-prompt pairs. Decompose total duration, never percentile values."""
    flagged = d[d.needs_within]
    dual = flagged[flagged["mode"] == "dual"].copy()
    for arm in ("loss", "priority"):
        dual[arm + "_pairs"] = dual[arm + "_sent"] // 2
        assert dual[arm + "_pairs"].gt(0).all()
        dual[arm + "_average"] = dual[arm + "_busy_ms"] / dual[arm + "_pairs"]
    dual["count_ms"] = (
        (dual.priority_pairs - dual.loss_pairs) * (dual.priority_average + dual.loss_average) / 2
    )
    dual["duration_ms"] = (
        (dual.priority_average - dual.loss_average) * (dual.priority_pairs + dual.loss_pairs) / 2
    )
    assert np.allclose(dual.count_ms + dual.duration_ms, dual.delta_busy_ms, rtol=0, atol=1e-7)
    dual["required_pairs"] = ((dual.full_across + 2 - dual.loss_sent) // 2).clip(lower=0)
    same = dual[dual.agree]
    assert len(dual) == 509 and len(same) == 434
    assert int(same.enter.sum()) == int(dual.enter.sum()) == 33
    assert (same.required_pairs <= (same.priority_pairs - same.loss_pairs).clip(lower=0)).all()
    entrants = flagged[flagged.enter]
    both = blocks[blocks.arm == "cross_loss-G"].merge(
        entrants.groupby(BLOCK, as_index=False).agg(
            entering=("qid", "size"),
            loss_sent=("loss_sent", "sum"),
            priority_sent=("priority_sent", "sum"),
            delta_ms=("delta_ms", "sum"),
        ),
        on=BLOCK,
        validate="1:1",
    )
    assert both.entering.sum() == len(entrants)
    save(both, root / DETAIL / "blocks-with-entrants.csv")
    combined = []
    for subset, group in (("flagged", dual), ("entrants", dual[dual.enter])):
        sample = group.groupby(SETTING, as_index=False).agg(
            requests=("qid", "size"),
            loss_pairs=("loss_pairs", "sum"),
            priority_pairs=("priority_pairs", "sum"),
            elapsed_ms=("delta_ms", "sum"),
            in_flight_ms=("delta_busy_ms", "sum"),
            count_ms=("count_ms", "sum"),
            duration_ms=("duration_ms", "sum"),
        )
        combined.append(sample.assign(subset=subset))
    save(pd.concat(combined, ignore_index=True), root / "diagnostics" / "durations.csv")

    def seconds(x):
        return round(float(x.sum()) / 1000, 5)

    return dict(
        entering=len(entrants),
        leaving=int(flagged.exit.sum()),
        questions=int(entrants.qid.nunique()),
        more_calls=int(entrants.delta_sent.gt(0).sum()),
        across=int(entrants.delta_across.sum()),
        within=int(entrants.delta_within.sum()),
        delta_seconds=seconds(entrants.delta_ms),
        blocks=len(both),
        queue_seconds=round(float(both.queue_seconds.sum()), 5),
        admission_ms=round(float(entrants.priority_admission_ms.sum()), 5),
        agreement={
            label: dict(
                requests=len(z),
                questions=int(z.qid.nunique()),
                loss_pairs=int(z.loss_pairs.sum()),
                priority_pairs=int(z.priority_pairs.sum()),
                added_pairs=int((z.priority_pairs - z.loss_pairs).clip(lower=0).sum()),
                floor_pairs=int(z.required_pairs.sum()),
                count_seconds=seconds(z.count_ms),
                duration_seconds=seconds(z.duration_ms),
                higher=int(z.delta_sent.gt(0).sum()),
            )
            for label, z in (("all_flagged", same), ("entrants", same[same.enter]))
        },
        dual_pairs={
            label: dict(
                n=len(z),
                loss_pairs=int(z.loss_pairs.sum()),
                priority_pairs=int(z.priority_pairs.sum()),
                delta_seconds=seconds(z.delta_ms),
                count_seconds=seconds(z.count_ms),
                duration_seconds=seconds(z.duration_ms),
                busy_seconds=seconds(z.delta_busy_ms),
            )
            for label, z in (("all_flagged", dual), ("entrants", dual[dual.enter]))
        },
    )


def service_tables(frame, windows, root):
    out = root / "diagnostics"
    blocks = service_blocks(root)
    d = classify(frame)
    assert not (d.needs_within & ~d.mixed).any()
    d["kind"] = np.select([d.needs_within, d.mixed], ["needed", "sufficient"], default="other")
    save(d, root / DETAIL / "requests.csv")
    metrics = dict(
        pairs=("qid", "size"),
        loss=("loss_above", "sum"),
        priority=("priority_above", "sum"),
        entered=("enter", "sum"),
        left=("exit", "sum"),
        sent=("delta_sent", "sum"),
        across=("delta_across", "sum"),
        within=("delta_within", "sum"),
    )
    tail = d.groupby(SETTING + ["kind"], as_index=False).agg(
        **metrics,
        loss_p99=("threshold", "first"),
        priority_p99=("other_threshold", "first"),
        mean_delta_ms=("delta_ms", "mean"),
    )
    assert len(tail) == 24 and tail.groupby(SETTING).loss.sum().eq(12).all()
    z = tail[tail.kind == "needed"]
    assert (z.priority > z.loss).all()
    assert (tail.priority_p99 > tail.loss_p99).all()
    assert (tail.groupby(SETTING).priority.sum() > 12).all()
    save(tail, out / "tails.csv")
    total = d.groupby("kind", as_index=False).agg(**metrics)
    assert (total.entered - total.left == total.priority - total.loss).all()
    save(total, out / "exceedances.csv")
    entry_service(d, root)
    sensitivity(frame, root)
    return dict(
        control_windows=control_time(d, windows, root), crossings=elapsed_times(d, blocks, root)
    )


def entry_and_credit(x, root):
    """Entry-visible groups, the measured split-credit control and structural work."""
    out = root / "diagnostics"
    mixed = x[x.stratum == "mixed"].copy()
    mixed["group_count"] = np.where(mixed.groups == 2, "two", "three_plus")
    by = ["cohort", "draws", "model", "k"]
    entry = mixed.groupby(by + ["group_count"], as_index=False).agg(
        lists=("qid", "size"),
        loss=("loss_G", "sum"),
        priority=("cross_loss_G", "sum"),
        more=("adaptive_G_delta", lambda a: int((a > 0).sum())),
        less=("adaptive_G_delta", lambda a: int((a < 0).sum())),
    )
    entry["saved_pct"] = 100 * (entry.loss - entry.priority) / entry.loss
    assert len(entry) == 64 and entry[entry.group_count == "two"].saved_pct.gt(0).all()
    save(entry, out / "entry-replay.csv")
    dual = x[x.k == 2].copy()
    assert dual.direct_group_change[~dual.needs_within].eq(0).all()
    credit = dual.groupby(by, as_index=False).agg(
        lists=("qid", "size"), need=("needs_within", "sum"), changed=("direct_group_change", "sum")
    )
    credit["pct_among_needed"] = 100 * credit.changed / credit.need
    save(credit, out / "split-credit.csv")
    # Each observed k=2 pair induces one new check after the check at entry.
    # Multiplying by the transform size counts work with every lookup a miss.
    # Do not infer a time or an observed cache hit rate from these counts.
    longer = dual[(dual.draws == 8) & (dual.n >= 6)].copy()
    longer["checks"] = 1 + longer.loss_R // longer.k
    longer["adds_if_uncached"] = longer.checks * longer.n * (2 ** (longer.n - 1))
    work = longer.groupby(["model", "n"], as_index=False).agg(
        lists=("qid", "size"),
        checks=("checks", "sum"),
        calls=("loss_R", "sum"),
        mean_adds_if_uncached=("adds_if_uncached", "mean"),
    )
    save(work, out / "check-work.csv")


def entry_service(d, root):
    """Compare existing blocks within strata. No latency from a simulated hybrid."""
    mixed = d[d.mixed].copy()
    mixed["group_count"] = np.where(mixed.groups == 2, "two", "three_plus")
    z = mixed.groupby(SETTING + ["group_count"], as_index=False).agg(
        questions=("qid", "nunique"),
        requests=("qid", "size"),
        loss_ms=("loss_ms", "mean"),
        priority_ms=("priority_ms", "mean"),
        loss_sent=("loss_sent", "sum"),
        priority_sent=("priority_sent", "sum"),
        loss_above=("loss_above", "sum"),
        priority_above=("priority_above", "sum"),
    )
    z["change_pct"] = 100 * (z.priority_ms - z.loss_ms) / z.loss_ms
    two = z[z.group_count == "two"]
    rest = z[z.group_count == "three_plus"]
    assert len(two) == len(rest) == 8 and two.questions.eq(22).all() and rest.questions.eq(45).all()
    assert two.change_pct.lt(0).all() and (two.priority_sent < two.loss_sent).all()
    assert (rest.priority_above > rest.loss_above).all()
    assert (rest.change_pct > 0).sum() == 6
    save(z, root / "diagnostics" / "entry-live.csv")
    # Recompute quantiles within the strata; do not reuse the full-sample cutoff.
    idx = SETTING + ["needs_within"]
    quantiles = d.groupby(idx)[["loss_ms", "priority_ms"]].quantile(0.99).reset_index()
    quantiles["increase"] = quantiles.priority_ms > quantiles.loss_ms
    assert quantiles[quantiles.needs_within].increase.sum() == 8
    assert quantiles[~quantiles.needs_within].increase.sum() == 1
    save(quantiles, root / "diagnostics" / "within-p99.csv")


def substitutions(root, x, panels):
    """Compare selected syntax counts, with unparsed substitutions in the denominator."""
    profiles = {}
    profile_coverage = []
    for z in stream("operators"):
        key = (z["panel"], z["qid"])
        q = panels[key[0]][key[1]]
        assert key not in profiles and len(z["counts"]) == len(q.groups)
        profiles[key] = z["counts"]
        for ok, counts in zip(q.success, z["counts"], strict=True):
            if counts is not None:
                assert ok and len(counts) == 3 and all(type(c) is int and c >= 0 for c in counts)
            profile_coverage.append((ok, counts is not None))
    assert len(profiles) == 2034 and len(profile_coverage) == 10709
    assert np.sum(profile_coverage, axis=0).tolist() == [9804, 9791]
    changes = []

    def compare(cohort, panel, draws, model, k, qid, full, selected, stratum):
        q = panels[panel][qid]
        changed = full != selected
        assert q.groups[full] == q.groups[selected] and (
            not changed or (q.success[full] and q.success[selected])
        )
        before, after = [profiles[panel, qid][j] for j in (full, selected)]
        unparsed = changed and (before is None or after is None)
        delta = (
            [False] * 3
            if unparsed or not changed
            else [u != v for u, v in zip(before, after, strict=True)]
        )
        changes.append(
            dict(
                cohort=cohort,
                draws=draws,
                model=model,
                k=k,
                qid=qid,
                stratum=stratum,
                full=full,
                selected=selected,
                changed=int(changed),
                unparsed=int(unparsed),
                joins=int(delta[0]),
                distinct=int(delta[1]),
                group_by=int(delta[2]),
                any_change=int(any(delta)),
            )
        )

    for r in x.itertuples():
        compare(
            r.cohort,
            r.panel,
            r.draws,
            r.model,
            r.k,
            r.qid,
            r.winner,
            r.cross_loss_G_winner,
            r.stratum,
        )
    ver = pd.read_csv(root / "ledgers/grade/questions.csv")
    assert ver.groupby(["q", "arm"]).winner.nunique().eq(1).all()
    by_list = ver[ver["round"] == 1].pivot(index="q", columns="arm", values="winner")
    for qid, r in by_list.iterrows():
        if r.Full != r.Entry:
            assert r.Entry == r.G
        stage = "entry" if r.Full != r.Entry else "later" if r.Full != r.G else "same"
        compare("OmniSQL", "ops", 8, "GradeSQL", 0, qid, r.Full, r.G, stage)
    records = pd.DataFrame(changes)
    assert len(records) == 28544 + 1534
    save(records, root / DETAIL / "substitutions.csv")
    fields = ["cohort", "draws", "model", "k", "stratum"]
    tags = ["changed", "unparsed", "joins", "distinct", "group_by", "any_change"]
    combined = pd.concat([records, records.assign(stratum="all")])
    totals = (
        combined.groupby(fields)
        .agg(lists=("qid", "size"), **{c: (c, "sum") for c in tags})
        .reset_index()
    )
    save(totals, root / "diagnostics/substitutions.csv")
    q9 = records[(records.qid == 9) & (records.model == "GradeSQL")].iloc[0]
    assert profiles["ops", 9][q9.full] == [1, 0, 0] and profiles["ops", 9][q9.selected] == [2, 1, 0]
    return dict(
        successful=9804,
        parsed=9791,
        school_full=profiles["ops", 9][q9.full],
        school_same_rows=profiles["ops", 9][q9.selected],
    )


def verifier(root, panels):
    """Join actual choices back to the same Dev accuracy labels, once per question."""
    q = panels["ops"]
    v = pd.read_csv(root / "ledgers/grade/questions.csv")
    v["first"] = [q[i].ex[0] for i in v.q]
    v["correct"] = [q[r.q].ex[r.winner] for r in v.itertuples()]
    assert v.loc[v.correct.isna(), "q"].unique().tolist() == [701]
    assert v.groupby("q").correct.nunique().le(1).all()
    f = v[(v["round"] == 1) & (v.arm == "Full") & v.correct.notna()]
    assert len(f) == f.q.nunique() == 1533
    pair = v.pivot(index=["round", "q"], columns="arm", values=["scores", "elapsed_ms"])
    shorter = pair.scores.Entry > pair.scores.G
    assert shorter.groupby(level=1).nunique().eq(1).all()
    # The verifier uses one-based nearest rank. Read the cutoff independently.
    before = pair.elapsed_ms.Entry
    after = pair.elapsed_ms.G
    cut = sorted(before)[int(np.ceil(0.99 * len(before))) - 1]
    expected = pd.read_csv(root / "tables/grade.csv")
    row = expected[(expected.run == "pooled") & (expected.arm == "Entry")]
    assert abs(cut - row.p99_ms.item()) < 1e-6
    return dict(
        scored=len(f),
        first_correct=int(f["first"].sum()),
        full_correct=int(f.correct.sum()),
        corrections=int((f.correct > f["first"]).sum()),
        regressions=int((f.correct < f["first"]).sum()),
        shortened=int(shorter.sum()),
        total=len(pair),
        at_least_five=int((shorter & (pair.scores.Entry >= 5)).sum()),
        entry_above=int((before > cut).sum()),
        repeated_above=int((after > cut).sum()),
        entry_above_shorter=int(((before > cut) & shorter).sum()),
        repeated_above_shorter=int(((after > cut) & shorter).sum()),
    )


def build(root, panels):
    for name in (DETAIL, "diagnostics"):
        (root / name).mkdir(exist_ok=True)
    x = replay_rows(root, panels)
    schedules, groups, _ = replay_tables(root, x)
    alternatives(root, x)
    entry_and_credit(x, root)
    paired, gaps = live_rows(root, panels, x)
    facts = service_tables(paired, gaps, root)
    ref = groups[(groups.model == "q14") & (groups.k == 2)]
    numeric = [
        "lists",
        "need",
        "sufficient_delta",
        "needed_delta",
        "signed",
        "floor_excess",
        "added",
        "saved",
    ]
    facts["omni_14b_dual"] = ref.groupby("size")[numeric].sum().to_dict("index")
    facts["winner_calls"] = dict(
        rows=len(x), missing=int((x.winner_full - x.loss_winner_calls).sum())
    )
    facts["contrasts"] = len(schedules)
    facts["flow_checked_records"] = len(x) + len(paired)
    facts["exact_sql"] = exact_cost(root, x, panels)
    facts["syntax"] = substitutions(root, x, panels)
    facts["verifier"] = verifier(root, panels)
    outfile(root / "diagnostics" / "accounting.json", facts)
    print(
        f"  checked {len(x):,} frozen schedules and {len(paired):,} paired adaptive G requests",
        flush=True,
    )
