"""Compare SQL outputs to each other and, separately, to the reference."""

from collections import defaultdict
from itertools import combinations

from .changes import EMPTY, FAMILIES, all_pairs, cells, estimate, evaluate
from .common import OMNI, figure, read, records, table, write
from .sampling import summarize

BIRD = "BIRD, OmniSQL"
CODEX = "Spider, Codex"
NAMES = {"initial": "Weighted Split at start", "lora": "Copeland", "grade": "GradeSQL"}


def check_copies(bird):
    # Recount the affected source rows and the observations in their five partitions.
    assert (
        sum(
            len(d) for v in bird.values() for (f, i), d in v.items() if not f.startswith("deletion")
        )
        == 127374
    )
    reports = list(read("reuse/copies.csv"))
    actual = {
        (r["db"], r["table"], r["family"], int(r["copy"])): int(r["changed"]) for r in reports
    }
    assert len(actual) == len(reports) == 75 * 25
    first = [r for r in reports if r["family"] == "repeat" and r["copy"] == "0"]
    assert sum(int(r["takes_part"]) == 0 for r in first) == 5
    audit = list(read("reuse/repair.csv"))
    assert len(audit) == 15 and sum(int(r["executions"]) for r in audit) == 5595
    for f in ("repeat", "record", "tie"):
        group = [r for r in audit if r["family"] == f]
        assert {int(r["copy"]) for r in group} == set(range(5))
        assert sum(int(r["excluded"]) for r in group) == 49
        for r in group:
            assert int(r["before"]) == int(r["after"]) == 49 and int(r["added"]) == 0
            fixed = actual["european_football_2", "Player_Attributes", f, int(r["copy"])]
            assert (
                fixed
                == int(r["corrected_insertions"])
                == int(r["previous_insertions"]) - int(r["excluded"])
            )
    removed = {(r["db"], int(r["copy"])): int(r["removed"]) for r in read("reuse/deletions.csv")}
    assert len(removed) == 66
    examples = []
    for row in read("reuse/school.csv"):
        n = -1 if row["image"] == "original" else int(row["image"])
        assert int(row["rows_removed"]) == removed["california_schools", n]
        image = bird[9]["deletion_original" if n == -1 else "deletion", n]
        assert image[0]["ex"] == image[-1]["ex"]
        assert (image[1]["ex"] == image[-1]["ex"]) == (row["final"] == row["reference"])
        if row["final"] != row["reference"]:
            examples.append(n)
    assert examples == [1, 2]


def panel(labels, a, b, names):
    """Test a Spider pair on every image of its specified suite."""
    if not names:
        return dict(EMPTY, complete=0, bad=[])
    source = labels["original"]
    tests = [labels[name] for name in names]
    gold = source[-1]
    ok = lambda im, k: k in im and im[k]["state"] == "ok"
    if not all(ok(im, i) for im in [source, *tests] for i in (a, b)):
        return dict(EMPTY, complete=0, bad=[])
    assert source[a]["typed"] == source[b]["typed"]
    scored = all(ok(im, -1) for im in [source, *tests])
    start = scored and source[a]["ex"] == source[b]["ex"] == gold["ex"]
    match = lambda i: start and all(im[i]["ex"] == im[-1]["ex"] for im in tests)
    first, last = match(a), match(b)
    bad = [
        name
        for name, im in zip(names, tests)
        if start and any(im[i]["ex"] != im[-1]["ex"] for i in (a, b))
    ]
    return dict(
        complete=1,
        **{k: int(any(im[a][k] != im[b][k] for im in tests)) for k in ("typed", "bag", "ex")},
        scored=int(scored),
        start=int(start),
        both=int(first and last),
        preview_only=int(first and not last),
        final_only=int(last and not first),
        neither=int(start and not first and not last),
        limit=int(gold["limited"]),
        moves=int(scored and any(int(im[-1]["ref_change"]) for im in tests)),
        bad=bad,
    )


def spider_data(out, db, spider, lev_db, lever):
    index = {r["qid"]: r for r in records("reuse/images.jsonl.gz")}
    cells = defaultdict(lambda: defaultdict(dict))
    for path in ("spider_tests", "lever_tests"):
        for r in read("reuse/" + path + ".csv.gz"):
            cells[int(r["theta"]), int(r["qid"])][r["image"]][int(r["id"])] = r
    demo = list(read("reuse/kennel.csv"))
    for r in demo:
        name = "original" if r["image"] == "original" else f"dog_kennels-{r['image']}_ts.sqlite"
        ref, a, b = [cells[0, 990][name][i] for i in (-1, 0, 1)]
        assert ref["bag"] == b["bag"] and r["reference_rows"] == r["final_rows"]
        assert (
            (ref["bag"] == a["bag"])
            == (r["reference_rows"] == r["preview_rows"])
            == (name == "original")
        )
    write(out / "paper/example.csv", demo)
    ties = {
        (int(r["question"]), r["image"]): int(r["tie_at_limit"]) for r in read("reuse/cutoff.csv")
    }
    groups = {}
    for t, members in [(3, spider[3]), (9, spider[9]), (0, lever)]:
        items = []
        for q, (a, b) in sorted(members.items()):
            data = cells[t, q]
            names = index[q]["shared" if t else "target"]
            r = panel(data, a, b, names)
            bad = r.pop("bad")
            conflict = int(r["limit"] and any(ties.get((q, i), 0) for i in bad))
            assert (db if t else lev_db)[q] == index[q]["db"]
            items.append(
                dict(qid=q, db=index[q]["db"], preview=a, final=b, cutoff_tie=conflict, **r)
            )
        groups[t] = items
    eligible = [r for t in (3, 9) for r in groups[t] if r["start"]]
    changed = [r for r in eligible if r["preview_only"] or r["final_only"]]
    assert (
        len(eligible),
        sum(x["limit"] for x in eligible),
        len(changed),
        sum(x["limit"] for x in changed),
        sum(x["cutoff_tie"] for x in changed),
    ) == (149, 50, 17, 16, 15)
    wide = []
    for (t, q), images in sorted(cells.items()):
        if t:
            continue
        source = images["original"]
        cases = []
        for a, b in combinations([k for k in source if k >= 0], 2):
            if (
                source[a]["state"] == source[b]["state"] == "ok"
                and source[a]["typed"] == source[b]["typed"]
            ):
                item = panel(images, a, b, index[q]["target"])
                if item["complete"]:
                    cases.append(item)
        if cases:
            wide.append(dict(db=lev_db[q], typed=max(z["typed"] for z in cases), complete=1))
    assert len(wide) == 547
    return groups, wide


def plot(group, source, selector, ci):
    return dict(
        group=group,
        source=source,
        selector=selector,
        disagree=int(float(ci["num"])),
        tested=int(float(ci["den"])),
        **{k: f"{float(ci[k]):.4f}" for k in ("value", "lo", "hi")},
    )


def panel_ci(rows, tag, mode):
    # Preserve the column order of the joint paired draw for each panel.
    calc = [(x, lambda z, k=x: z[k], lambda z: z["complete"], 100) for x in ("typed", "bag", "ex")]
    if mode == "bird":
        calc.append(("moves", lambda z: z["moves"], lambda z: z["scored"], 100))
    calc += [
        (x, lambda z, k=x: z[k], lambda z: z["start"], 100)
        for x in ("final_only", "preview_only", "neither", "both")
    ]
    calc.append(
        ("balance", lambda z: z["preview_only"] - z["final_only"], lambda z: z["start"], 100)
    )
    if mode == "single":
        calc = calc[:1]
    stats = summarize(rows, tag, calc)
    return stats[0], stats[-1]


def counts(items):
    start = [r for r in items if r["start"]]
    cols = [len(start), sum(r["both"] for r in start)]
    cols.extend(
        sum(r[k] for r in start if r["limit"] == limit)
        for limit in (0, 1)
        for k in ("preview_only", "final_only")
    )
    cols.append(sum(r["neither"] for r in start))
    assert sum(cols[1:]) == len(start)
    return cols


def initial(members, db):
    rows = []
    for r in read("reuse/initial_split.csv"):
        q = int(r["question"])
        assert members[q] == (int(r["preview"]), int(r["final"]))
        same, a, b = [r[k] for k in ("equal_rows", "preview_correct", "final_correct")]
        assert same[0] == "1" and a[0] == b[0] and len(a) == len(b) == len(same) == 6
        start = int(a[0])
        assert not start or a == b == "111111"
        rows.append(
            dict(
                qid=q,
                db=db[q],
                preview=members[q][0],
                final=members[q][1],
                typed=int("0" in same),
                complete=1,
                start=start,
                both=start,
                neither=0,
                preview_only=0,
                final_only=0,
                limit=0,
            )
        )
    assert len(rows) == len(members) == 55
    return rows


def effect(what, judge, x, reverse=False):
    sign = -1 if reverse else 1
    row = dict(
        comparison=what,
        setting=judge,
        n=int(float(x["den"])),
        net=int(sign * float(x["num"])),
        points=f"{sign * float(x['value']):.4f}",
    )
    for scale in ("", "db_"):
        lo, hi = [float(x[scale + k]) for k in ("lo", "hi")]
        if reverse:
            lo, hi = -hi, -lo
        row.update({scale + "lo": f"{lo:.4f}", scale + "hi": f"{hi:.4f}"})
    return row


def replay(out, state):
    db, pairs, sp_db, spider, lev_db, lever_pairs, costs = state
    seen = cells()
    check_copies(seen)
    groups, leverwide = spider_data(out, sp_db, spider, lev_db, lever_pairs)
    first = initial(pairs["initial"], db)
    results = {}
    ci = {}
    for j in (*OMNI, "grade", "initial"):
        selector, run = (
            ("weighted_split_start", "lora")
            if j == "initial"
            else ("gradesql", "grade")
            if j == "grade"
            else ("copeland", j)
        )
        items = [
            dict(qid=q, db=db[q], preview=a, final=b, families=evaluate(seen[q], a, b, q != 701))
            for q, (a, b) in sorted(pairs[j].items())
        ]
        if j in OMNI:
            ci[j] = {r["metric"]: r for r in estimate(items, selector, run)}
        results[j] = {
            f: [
                dict(
                    qid=r["qid"],
                    db=r["db"],
                    preview=r["preview"],
                    final=r["final"],
                    **r["families"][f],
                )
                for r in items
            ]
            for f in (*FAMILIES, "all_new")
        }
    results["initial"]["deletion"] = first
    order = ("initial", "lora", "grade")
    nine = [results[j][f] for f in ("deletion", "all_new") for j in order] + list(groups.values())
    table(out, "reuse", [counts(x) for x in nine])
    plots = []
    for j in order:
        tag, mode = {
            "initial": ("reuse:figure:BIRD, OmniSQL:Weighted Split at start", "single"),
            "lora": ("reuse:lora:priority:all", "bird"),
            "grade": ("reuse:grade:repeated:all", "bird"),
        }[j]
        v, _ = panel_ci(results[j]["deletion"], tag, mode)
        plots.append(plot("replaced", BIRD, NAMES[j], v))
    effects = []
    for i, rows in groups.items():
        tag = f"spider:common:{i}:priority" if i else "spider:target:0:G-challenger"
        v, z = panel_ci(rows, tag, "spider")
        name = f"Spider, 14B (0.{i})" if i else CODEX
        plots.append(plot("replaced", name, "Copeland" if i else "LEVER", v))
        effects.append(effect("final minus preview", name, z, reverse=True))
    for f in (*FAMILIES, "all_new"):
        plots.append(plot("change", BIRD, f, ci["lora"][f + ":typed"]))
        if f in FAMILIES[1:]:
            x = ci["lora"][f + "-deletion:typed"]
            assert min(float(x["lo"]), float(x["db_lo"])) > 2
            effects.append(effect(f + " minus deletion", "lora", x))
    wide = all_pairs(seen, db)
    for f, target in zip(("deletion", "all_new"), [(491, 1186), (23, 1185)]):
        test = [r["families"][f] for r in wide if r["families"][f]["scored"]]
        assert (sum(1 - z["moves"] for z in test), len(test)) == target
    every = [dict(db=x["db"], **x["families"]["deletion"]) for x in wide]
    plots.append(
        plot(
            "every",
            BIRD,
            "Any two",
            panel_ci(every, "reuse:figure:every:BIRD, OmniSQL", "single")[0],
        )
    )
    any_changed = next(
        x for x in estimate(wide, "any_two", "recorded", False) if x["metric"] == "all_new:typed"
    )
    plots.append(plot("every", BIRD, "Any two, all_new", any_changed))
    plots.append(
        plot(
            "every",
            CODEX,
            "Any two",
            panel_ci(leverwide, "reuse:figure:every:Spider, Codex", "single")[0],
        )
    )
    figure(out, "reuse", plots)
    test = results["lora"]["all_new"]
    assert sum(r["start"] * r["limit"] for r in test) == 42
    refs = {
        (int(r["qid"]), int(r["id"])): (r["tables"], r["columns"])
        for r in read("reuse/reference_ids.csv.gz")
    }
    references = []
    for f in ("deletion", "repeat"):
        for different in (True, False):
            group = [
                r
                for r in results["lora"][f]
                if (refs[r["qid"], r["preview"]] != refs[r["qid"], r["final"]]) == different
            ]
            references.append(
                dict(
                    test=f,
                    different=int(different),
                    diverge=sum(x["typed"] for x in group),
                    total=len(group),
                )
            )
    assert [(x["diverge"], x["total"]) for x in references] == [
        (6, 53),
        (1, 239),
        (6, 53),
        (27, 239),
    ]
    write(out / "references.csv", references)
    finish = []
    for j in (*OMNI, 3, 9):
        bird = j in OMNI
        c = costs["OmniSQL", j, "all", "unit", "cross_loss"] if bird else costs["spider", j]

        def gain(rows):
            return sum(r["final_only"] - r["preview_only"] for r in rows)

        finish.append(
            dict(
                setting=j,
                n=c["n"],
                sql=c["SQL"],
                rows=c["rows"],
                after_pct=f"{100 * (1 - c['rows'] / c['SQL']):.3f}",
                withheld=gain(results[j]["deletion"]) if bird else "",
                **{family: gain(results[j][family]) if bird else "" for family in FAMILIES[1:]},
                changed=gain(results[j]["all_new"]) if bird else gain(groups[j]),
            )
        )
        if bird:
            effects.append(
                effect("final minus preview, changed", j, ci[j]["all_new:final_minus_preview"])
            )
    assert [x["changed"] for x in finish[-2:]] == [2, 7]
    for metric, expected in [("changed", (-22, 17)), ("withheld", (-3, 4))]:
        vals = [x[metric] for x in finish[:-2]]
        assert (min(vals), max(vals)) == expected
    # Compare five images per family before taking the union of 25 changed images.
    missing = [row["missing"] for row in finish[:-2]]
    other = [row[k] for row in finish[:-2] for k in ("repeat", "record", "tie", "update")]
    assert (min(missing), max(missing)) == (-5, 5)
    assert (min(other), max(other)) == (-15, 14)
    assert {j for j in OMNI if float(ci[j]["all_new:final_minus_preview"]["lo"]) > 0} == {
        "p14",
        "g9",
        "s79343",
    }
    assert {j for j in OMNI if float(ci[j]["all_new:final_minus_preview"]["hi"]) < 0} == {
        "original"
    }
    write(out / "finishing.csv", finish)
    write(out / "effects.csv", effects)
    check = []
    for setting, cases in [(j, results[j]["all_new"]) for j in order] + list(groups.items()):
        ok = [x for x in cases if x["complete"]]
        check.append(
            dict(
                setting=setting,
                eligible=len(ok),
                **{k: sum(x[k] for x in ok) for k in ("typed", "bag", "ex")},
            )
        )
    assert tuple(check[1][k] for k in ("eligible", "typed", "bag", "ex")) == (292, 65, 65, 51)
    assert [r["typed"] for r in check] == [13, 65, 53, 12, 18, 17]
    assert check[3]["typed"] - check[3]["ex"] == 4
    write(out / "equivalence.csv", check)
    # Make the denominators in the test and reference comparisons auditable.
    rows = []
    for label, study in [(j, results[j]) for j in order] + [
        (i, {"spider": g}) for i, g in groups.items()
    ]:
        for f, cases in study.items():
            if label in ("grade", "initial") and f not in ("deletion", "all_new"):
                continue
            for r in cases:
                v = {
                    k: r.get(k, "")
                    for k in (
                        "qid",
                        "db",
                        "preview",
                        "final",
                        "complete",
                        "typed",
                        "bag",
                        "ex",
                        "scored",
                        "start",
                        "both",
                        "preview_only",
                        "final_only",
                        "neither",
                        "limit",
                        "cutoff_tie",
                    )
                }
                if label == "initial" and f == "deletion":
                    v.update(limit="", scored="")
                rows.append(dict(setting=label, family=f, **v))
    write(out / "replacements.csv", rows)
