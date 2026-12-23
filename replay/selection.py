"""Reconstruct Table 1, the order checks, previews, and Figures 3 and 4."""

from collections import Counter, defaultdict
from itertools import combinations, product
from math import fsum

from .common import DPC, OMNI, figure, read, records, table, write
from .rules import direct, evaluate, feasible, fixed_methods, multiplier
from .sampling import rate
from .verifiers import gradesql, lever

WEIGHTS = ("unit", "copies", "distinct", "draws")


def points(n, digits):
    assert set(digits) <= set("012")
    return dict(zip(combinations(range(n), 2), map(int, digits), strict=True))


def example(g, p, out):
    """Figure 3. Enumerate the completions at each step, even after a stop."""
    assert g[0] == g[1] != g[2]
    rows = []
    for name, order in [("Source", [(0, 1), (0, 2), (1, 2)]), ("Cross", [(0, 2), (1, 2), (0, 1)])]:
        seen = []
        r = gstop = False
        for step, ab in enumerate(order, 1):
            seen.append(ab)
            left = [e for e in p if e not in seen]
            can = set()
            for z in product(range(3), repeat=len(left)):
                full = p | dict(zip(left, z, strict=True))
                can.add(direct(g, full, [1] * 3, "all"))
            fixed = len(can) == 1
            same = len({g[i] for i in can}) == 1
            name_for = lambda seq: "".join("ABC"[i] for i in seq)
            rows.append(
                dict(
                    qid=837,
                    judge="14B schema",
                    k=2,
                    order=name,
                    step=step,
                    pair=name_for(ab),
                    first_points=p[ab],
                    second_points=2 - p[ab],
                    possible=name_for(sorted(can)),
                    stop_R=int(fixed and not r),
                    stop_G=int(same and not gstop),
                    skip=int(r),
                )
            )
            r, gstop = fixed, same
    figure(out, "trace", rows)


def copeland(g, p):
    """Section 6 uses the first viable SQL at the first row stop."""
    snapshots = []

    def capture(won, high, left, sql, rows):
        if rows and not snapshots:
            available = feasible(len(g), won, (e for e in left for _ in range(2)))
            assert len({g[i] for i in available}) == 1
            snapshots.append(available)

    k, _, sql, rows = evaluate(g, p, [1] * len(g), "all", "cross_loss", capture)
    assert k in snapshots[0] and k == direct(g, p, [1] * len(g), "all")
    return snapshots[0][0], k, sql, rows


def weighted_preview(g, w, p, counts):
    """At the row stop, compare earliest and highest-scoring possible winners."""
    snap = []

    def capture(won, hi, pending, sql, rows):
        if rows and not snap:
            snap.append((won, hi))

    k, _, sql, rows = evaluate(g, p, w, "split", "upper", capture)
    if rows == sql:
        return
    won, hi = snap[0]
    best = max((w[i] * s, -i) for i, s in enumerate(won))
    opts = [i for i, x in enumerate(hi) if (w[i] * x, -i) >= best]
    assert k in opts and len(opts) > 1 and len({g[i] for i in opts}) == 1
    if rows:
        counts["later"] += 1
        counts["earliest"] += int(k != opts[0])
        counts["by_score"] += int(k != max(opts, key=lambda i: w[i] * won[i]))
    else:
        assert g[k] == g[max(range(len(g)), key=w.__getitem__)]
        support = Counter(g[i] for i in range(len(g)))
        full = [support[h] - 1 for h in g]
        for (i, j), x in p.items():
            if g[i] != g[j]:
                full[i] += x
                full[j] += 2 - x
        final = [a * b for a, b in zip(full, w, strict=True)]
        assert k == final.index(max(final))
        counts["initial"] += 1
        if k != opts[0]:
            counts["replaced"] += 1
            return opts[0], k
        counts["retained_tie"] += int(final.count(max(final)) > 1)


def repeatability(out):
    history = defaultdict(list)
    for z in read("selection/repeated.csv.gz"):
        history[z["question"]].append((z["session"], z["round"], z["selected"]))
    assert len(history) == 132 and all(len(set(q)) == 16 for q in history.values())
    rows = []
    for same in (True, False):
        d = [
            a[2] != b[2]
            for x in history.values()
            for a, b in combinations(x, 2)
            if (a[0] == b[0]) == same
        ]
        assert round(100 * sum(d) / len(d), 1) == 2.5
        rows.append(
            dict(
                session="same" if same else "different",
                different_sql=sum(d),
                pairs=len(d),
                percent=100 * sum(d) / len(d),
            )
        )
    write(out / "repeated.csv", rows)


def table_row(value):
    accuracy, full, sql, rows, u, initial, later = value
    assert abs(sql - rows - u - initial - later) < 1e-6
    fmt = lambda x: f"{x:,.0f}"
    return [
        "--" if accuracy is None else f"{accuracy:.2f}",
        fmt(full),
        fmt(sql),
        fmt(rows),
        "--" if not sql else f"{100 * (1 - rows / sql):.1f}",
        fmt(u),
        fmt(initial),
        fmt(later),
    ]


def changes(rows):
    # Keep the ordering of tied observations in the original paired draws.
    blocks = {(r["judge"], int(r["qid"])): int(r["block"]) for r in read("selection/blocks.csv.gz")}
    result = []
    for judge in OMNI:
        col = rows[judge]
        x = [v for v in col if v["gain"] is not None]
        (ci,) = rate(
            "frequency:OmniSQL:" + judge,
            [r["db"] for r in x],
            {
                "block": [blocks[judge, r["qid"]] for r in x],
                "one": [1] * len(x),
                "gain": [r["gain"] for r in x],
            },
            {"gain": ("gain", "one", 100)},
        )
        result.append(
            dict(
                judge=judge,
                eligible=len(col),
                scored=len(x),
                different_rows=sum(r["changed"] for r in col),
                fixes=sum(r["gain"] > 0 for r in x),
                harms=sum(r["gain"] < 0 for r in x),
                ex_gain=ci["value"],
                lo=ci["lo"],
                hi=ci["hi"],
            )
        )
    assert all(round(r["lo"], 2) > 0 for r in result if r["judge"] != "p14")
    picker = next(r for r in result if r["judge"] == "p14")
    assert [round(picker[k], 2) for k in ("ex_gain", "lo", "hi")] == [-1.51, -2.69, -0.39]
    return result


def replay(out):
    repeatability(out)
    bird = list(records("selection/bird.jsonl.gz"))
    db = {q["qid"]: q["db"] for q in bird if q["panel"] == "OmniSQL"}
    grade, grade_pairs = gradesql({q["qid"]: q for q in bird if q["panel"] == "OmniSQL"}, out)
    lev, lever_pairs, lev_db = lever(out)
    costs = defaultdict(Counter)
    compare = defaultdict(list)
    folds = defaultdict(Counter)
    pairs = defaultdict(dict)
    pairs["grade"] = grade_pairs
    eligible = Counter()
    correct = Counter()
    detail = defaultdict(list)
    preview = Counter()
    for q in bird:
        panel = q["panel"]
        omni = panel == "OmniSQL"
        i = q["qid"]
        ids = [k for k, h in enumerate(q["groups"]) if h is not None]
        if not ids:
            assert not q["points"]
            continue
        eligible[panel] += 1
        g = [q["groups"][k] for k in ids]
        d = [ids.index(k) for k in q["draw"] if k in ids]
        assert list(dict.fromkeys(d)) == list(range(len(g)))
        ex = [q["ex"][k] for k in ids]
        scored = None not in ex
        correct[panel] += scored
        if scored:
            assert len(set(zip(g, ex))) == len(set(g))
        weights = multiplier(g, d)
        mixed = 1 < len(set(g)) < len(g)
        if omni:
            preview["mixed"] += mixed
        for judge in OMNI if omni else DPC:
            p = points(len(g), q["points"][judge])
            if omni and judge == "original" and i == 837:
                example(g, p, out)
            if omni and judge == "lora":
                for name, (acc, full, cost) in fixed_methods(
                    g, d, p, ex if scored else [0] * len(g)
                ).items():
                    detail[name].append([acc, full, cost, cost, 0, 0, 0])
                if mixed:
                    pair = weighted_preview(g, weights["draws"], p, preview)
                    if pair:
                        first, final = pair
                        assert g[max(range(len(g)), key=weights["draws"].__getitem__)] == g[first]
                        pairs["initial"][i] = ids[first], ids[final]

            def measure(rule, weight, order):
                w = weights[weight]
                who, full, r, t = evaluate(g, p, w, rule, order)
                assert who == direct(g, p, w, rule)
                key = (panel, judge, rule, weight, order)
                c = costs[key]
                c["n"] += 1
                c["SQL"] += r
                c["rows"] += t
                if not omni and rule == "split" and weight == "draws":
                    folds[judge, q["db"], order].update(SQL=r, rows=t)
                if omni and judge == "lora" and order == "source" and weight in ("unit", "draws"):
                    u = int(len(set(g)) == 1)
                    a = int(not u and t == 0)
                    detail[rule + "_" + weight].append(
                        [ex[who] if scored else 0, full, r, t, u * r, a * r, (r - t) if t else 0]
                    )
                return who

            picks = {w: measure("split", w, "source") for w in WEIGHTS}
            if omni:
                for w in WEIGHTS:
                    measure("split", w, "loss")
                    measure("all", w, "source")
                if judge == "lora":
                    measure("omit", "unit", "source")
                y, z = picks["draws"], picks["unit"]
                compare[judge].append(
                    dict(
                        qid=i,
                        db=q["db"],
                        changed=int(g[y] != g[z]),
                        gain=ex[y] - ex[z] if scored else None,
                    )
                )
                a, b, r, t = copeland(g, p)
                costs[panel, judge, "all", "unit", "cross_loss"].update(n=1, SQL=r, rows=t)
                if a != b:
                    pairs[judge][i] = ids[a], ids[b]
            else:
                for order in ("loss", "upper"):
                    measure("split", "draws", order)
    assert eligible == {"DPC": 343, "OmniSQL": 1528} and correct == {"DPC": 342, "OmniSQL": 1527}
    assert preview == dict(
        mixed=697, initial=332, replaced=55, retained_tie=266, later=201, earliest=60, by_score=38
    ), preview
    write(out / "previews.csv", [preview])
    names = [
        "vote",
        "weighted",
        "grouped",
        "omit_unit",
        "split_unit",
        "split_draws",
        "all_unit",
        "all_draws",
    ]
    totals = []
    for name in names:
        assert len(detail[name]) == eligible["OmniSQL"]
        r = list(map(fsum, zip(*detail[name], strict=True)))
        r[0] *= 100 / correct["OmniSQL"]
        totals.append(table_row(r))
    table(out, "preserve", totals + [table_row(grade), table_row(lev)])
    rows = []
    for (panel, judge, rule, w, order), c in sorted(costs.items()):
        assert c["n"] == eligible[panel]
        rows.append(
            dict(
                panel=panel,
                judge=judge,
                rule=rule,
                weight=w,
                order=order,
                **c,
                saved_pct=100 * (1 - c["rows"] / c["SQL"]),
            )
        )
    write(out / "orders.csv", rows)
    values = []
    for w in WEIGHTS:
        for judge in OMNI:
            c = costs["OmniSQL", judge, "split", w, "source"]
            base = costs["OmniSQL", judge, "split", "unit", "source"]
            values.append(
                dict(
                    weight="split" if w == "unit" else "split_" + w,
                    judge=judge,
                    R=c["SQL"],
                    G=c["rows"],
                    saved_pct=f"{100 * (1 - c['rows'] / c['SQL']):.4f}",
                    sql_change_pct=f"{100 * (c['SQL'] / base['SQL'] - 1):.4f}",
                )
            )
    figure(out, "weights", values)
    write(out / "accuracy.csv", changes(compare))
    selection = []
    for j, d, o in sorted(folds):
        if o != "source":
            continue
        for stop in ("SQL", "rows"):
            train = {
                k: costs["DPC", j, "split", "draws", k][stop] - folds[j, d, k][stop]
                for k in ("source", "loss", "upper")
            }
            winner = min(train, key=train.get)
            assert winner == "upper", (j, d, train)
            selection.append(
                dict(
                    judge=j,
                    held_out=d,
                    stop=stop,
                    **train,
                    choice=winner,
                    held_out_calls=folds[j, d, winner][stop],
                )
            )
    assert len(selection) == 88
    write(out / "dpc_folds.csv", selection)
    spider = defaultdict(dict)
    sp_db = {}
    for q in records("selection/spider.jsonl.gz"):
        g = q["g"]
        if not g:
            continue
        i, theta = q["qid"], q["theta"]
        sp_db[i] = q["db"]
        a, b, r, t = copeland(g, points(len(g), q["points"]))
        costs["spider", theta].update(n=1, SQL=r, rows=t)
        if a != b:
            spider[theta][i] = (q["ids"][a], q["ids"][b])
    assert (len(pairs["lora"]), len(grade_pairs), len(spider[3]), len(spider[9])) == (
        292,
        211,
        51,
        133,
    )
    return db, pairs, sp_db, spider, lev_db, lever_pairs, costs
