"""Regenerate the manuscript tables and figure inputs from offline ledgers."""

import argparse
import csv
from pathlib import Path

from files import lists, wins, writecsv

MODELS = [("q7", "7B"), ("q14", "14B"), ("q32", "32B"), ("phi", "Phi-4")]
JUDGES = [(m, n, k, p) for m, n in MODELS for k, p in enumerate(("single", "dual"), 1)]
SERVICE = (
    [(7, "dual", "high")]
    + [(14, p, load) for p in ("single", "dual") for load in ("low", "mid", "high")]
    + [(32, "dual", "high")]
)


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def lookup(rows, keys):
    result = {tuple(x[k] for k in keys.split()): x for x in rows}
    assert len(result) == len(rows)
    return result


def tex(row):
    return " & ".join(map(str, row)) + r" \\"


def count(x):
    return f"{int(x):,}"


def latency(x):
    return f"{float(x):,.1f}"


def delta(x):
    return "$" + format(int(x), "+,d").replace(",", r"{,}") + "$"


def build(root):
    data = root / "tables"
    paper = root / "paper"
    paper.mkdir(exist_ok=True)

    def rows(name):
        return read(data / (name + ".csv"))

    ledger = root / "ledgers"
    matrix = lookup(rows("matrix"), "panel cohort draws stratum model prompts")
    ex = lookup(rows("accuracy"), "panel cohort draws model prompts rule")
    tables = {}
    # Display a measured three-candidate example. The two results that
    # coincide use the same group ID, regardless of their source frequency.
    q = lists()["ops"][837]
    assert q.labels == [0, 0, 2] and q.first5 == 2
    results = wins(q, "q14")
    (record,) = [
        z
        for z in read(ledger / "matrix-q14" / "ops-questions.csv")
        if z["qid"] == "837" and z["draws"] == "8" and z["prompts"] == "single"
    ]
    calls = []
    for order in ["source", "cross"]:
        indices = list(range(3))
        if order == "cross":
            indices.sort(key=lambda k: q.labels[q.pairs[k]["i"]] == q.labels[q.pairs[k]["j"]])
        for step, index in enumerate(indices, 1):
            edge = q.pairs[index]
            win = results[index][0]
            lose = edge["i"] + edge["j"] - win
            calls.append(
                dict(
                    qid=q.qid,
                    judge="14B",
                    k=1,
                    order=order.title(),
                    step=step,
                    wins="ABC"[win],
                    loses="ABC"[lose],
                    stop_R=int(step == int(record[order + "_R"])),
                    stop_G=int(step == int(record[order + "_G"])),
                    skip=int(step > int(record[order + "_R"])),
                )
            )
    writecsv(paper / "example.csv", calls)
    design = []
    for dataset, cohort, n, name in [
        ("dpc", "old", 5, "DPC, original"),
        ("dpc", "new", 5, "DPC, new"),
        ("ops", "all", 5, "OmniSQL, prefix"),
        ("ops", "all", 8, "OmniSQL, all"),
    ]:
        key = (dataset, cohort, str(n))
        a = matrix[key + ("all", "q7", "single")]
        mix = matrix[key + ("mixed", "q7", "single")]
        questions = read(ledger / "matrix-q7" / (dataset + "-questions.csv"))
        available = [
            x
            for x in questions
            if x["draws"] == str(n)
            and x["prompts"] == "single"
            and (cohort == "all" or int(x["old"]) == int(cohort == "old"))
        ]
        assert len(available) == int(a["questions"])
        sql = sum(int(q["n"]) for q in available)
        fs = [float(ex[key + (mod, mode, "Full")]["EX_pct"]) for mod, _, k, mode in JUDGES]
        first = ex[key + ("q7", "single", "first")]
        upper = ex[key + ("q7", "single", "oracle")]
        design.append(
            tex(
                [
                    name,
                    n,
                    count(len(available)),
                    count(sql),
                    count(a["pairs"]),
                    count(mix["questions"]),
                    count(first["eligible"]),
                    latency(first["EX_pct"]),
                    f"{min(fs):.1f}--{max(fs):.1f}",
                    latency(upper["EX_pct"]),
                ]
            )
        )
    tables["design"] = design
    details = root / "diagnostics"
    controls = lookup(read(details / "rules.csv"), "panel model k rule subset")

    def expectation(num):
        return (
            f"{float(num):,.1f}"
            if abs(round(float(num)) - float(num)) > 1e-6
            else f"{float(num):,.0f}"
        )

    comparisons = []
    for key, title in (
        ("first", "First"),
        ("first_valid", "First valid"),
        ("vote", "Vote"),
        ("valid_vote", "Valid vote"),
        ("first_proxy", "First representative"),
        ("random_proxy", "Random representative"),
        ("weighted", "Weighted representative"),
        ("across", "Omit"),
        ("split", "Split"),
        ("full", "Copeland"),
    ):
        row = [title]
        for panel in ("dpc", "ops"):
            x = controls[panel, "q14", "2", key, "all"]
            row.append(f"{float(x['ex_pct']):.2f}")
            row.extend(expectation(x[name]) for name in ("paid", "R", "G", "group_change"))
        gap = r"\addlinespace[2pt] " if key in ("first_proxy", "across") else ""
        comparisons.append(gap + tex(row))
    tables["rules"] = comparisons

    effort = lookup(read(details / "orders.csv"), "panel model k")
    comp = []
    for title, left, right in (
        ("Full", "Full", "Full"),
        ("Random", "random_R", "random_G"),
        ("Source", "source_R", "source_G"),
        ("Cross", "cross_R", "cross_G"),
        ("Beretta", "beretta", None),
        ("Beretta + common test", "beretta_R", "beretta_G"),
        ("Losses", "loss_R", "loss_G"),
        ("Cross+Losses", "cross_loss_R", "cross_loss_G"),
    ):
        row = [title]
        for panel in ("dpc", "ops"):
            for k in ("1", "2"):
                x = effort[panel, "q14", k]
                row.extend(f"{float(x[f]):,.0f}" if f else "---" for f in (left, right))
        comp.append(tex(row))
    tables["calls"] = comp
    switched = read(details / "switch.csv")
    choices = []
    for suite, text in (
        ("DPC-original", "DPC, original"),
        ("DPC-new", "DPC, new"),
        ("OmniSQL-5", "OmniSQL, prefix"),
        ("OmniSQL-8", "OmniSQL, all"),
    ):
        selected = [r for r in switched if r["suite"] == suite and r["subset"] == "all"]
        assert len(selected) == 8
        (x,) = [r for r in selected if r["model"] == "q14" and r["k"] == "2"]
        wins_both = sum(
            int(r["switch"]) < min(int(r["priority"]), int(r["loss"])) for r in selected
        )
        choices.append(
            tex([text, *[count(x[f]) for f in ("loss", "priority", "switch")], f"{wins_both}/8"])
        )
    tables["switch"] = choices
    mixed = []
    for m, name, k, mode in JUDGES:
        x = matrix[("ops", "all", "8", "mixed", m, mode)]
        a, b, c, d = [int(x[key]) for key in ("source_R", "loss_R", "loss_G", "source_G")]
        mixed.append(
            dict(
                judge=name,
                k=k,
                lists=x["questions"],
                source_R=a,
                loss_R=b,
                loss_G=c,
                source_G=d,
                order_pct=100 * (b - a) / a,
                contract_pct=100 * (d - a) / a,
                after_reorder_pct=100 * (c - b) / b,
            )
        )
    writecsv(paper / "mixed.csv", mixed)
    entry = lookup(read(root / "diagnostics/entry-live.csv"), "model mode load group_count")
    by_groups = []
    service = []
    tail = []
    paired = lookup(read(details / "p99-paired.csv"), "model k load")
    live = lookup(rows("live"), "model mode load arm")
    diff = lookup(rows("live-contrasts"), "model mode load A B")
    for model, mode, load in SERVICE:
        key = (str(model), mode, load)
        k = 1 if mode == "single" else 2

        def obs(arm, metric="mean_ms", key=key):
            return float(live[key + (arm,)][metric])

        def interval(a, b, key=key, obs=obs):
            d = diff[key + (a, b)]
            vals = tuple(float(d[v]) for v in ("mean_diff_ms", "round_ci_low", "round_ci_high"))
            assert abs(vals[0] - (obs(a) - obs(b))) < 1e-5
            return "{:.0f} [{:.0f}, {:.0f}]".format(*vals)

        rate = obs("full", "qps")
        service.append(
            tex(
                [
                    str(model) + "B",
                    k,
                    f"{rate:.2f}",
                    latency(obs("full")),
                    latency(obs("source-R")),
                    latency(obs("loss-R")),
                    interval("source-R", "loss-R"),
                    latency(obs("cross-G")),
                    latency(obs("loss-G")),
                    latency(obs("cross_loss-G")),
                    interval("cross-G", "cross_loss-G"),
                ]
            )
        )
        z = dict(judge=str(model) + "B", k=k, rate=rate, deliveries=int(obs("full", "questions")))
        for name in ["mean", "p99"]:
            a, b = [obs(arm, name + "_ms") for arm in ["loss-G", "cross_loss-G"]]
            z.update(
                {name + "_loss_ms": a, name + "_cross_loss_ms": b, name + "_pct": 100 * (b - a) / a}
            )
        interval_row = paired[str(model), str(k), load]
        assert (
            abs(float(interval_row["difference_ms"]) - z["p99_cross_loss_ms"] + z["p99_loss_ms"])
            < 1e-5
        )
        for field in ("difference_ms", "question_low", "question_high", "round_low", "round_high"):
            z[field] = interval_row[field]
        tail.append(z)
        g = dict(judge=str(model) + "B", k=k, rate=rate)
        for tag in ("two", "three_plus"):
            v = entry[key + (tag,)]
            for field in ("questions", "requests", "loss_ms", "priority_ms", "change_pct"):
                g[tag + "_" + field] = v[field]
        by_groups.append(g)
    writecsv(paper / "bygroups.csv", by_groups)
    tables["live"] = service
    writecsv(paper / "tail.csv", tail)
    # Groups are defined before scheduling. The two cross-only tests use hidden outcomes.
    groups = lookup(read(root / "diagnostics/groups.csv"), "model k size group_count")
    grouped = []
    for size, m in (("shorter", "$<8$"), ("eight", "$8$")):
        for kind, g in (("two", "$2$"), ("three_plus", r"$\ge 3$")):
            v = groups[("q14", "2", size, kind)]
            grouped.append(
                tex(
                    [
                        m,
                        g,
                        count(v["lists"]),
                        latency(v["mean_cross"]),
                        latency(v["mean_loss"]),
                        count(v["need"]),
                        delta(v["signed"]),
                    ]
                )
            )
    tables["groups"] = grouped
    counts = lookup(read(root / "diagnostics/exceedances.csv"), "kind")
    tails = []
    for kind, label in (
        ("needed", "Within required"),
        ("sufficient", "Cross sufficient"),
        ("other", "Other lists"),
    ):
        v = counts[(kind,)]
        tails.append(
            tex(
                [label, count(v["pairs"]), delta(v["sent"]), count(v["loss"]), count(v["priority"])]
            )
        )
    tables["exceed"] = tails
    trace = read(root / "diagnostic-rows/question-219.csv")
    plotted = []
    for arm in ("loss", "priority"):
        calls = [r for r in trace if r["arm"] == arm]
        for i in range(0, len(calls), 2):
            a, b = calls[i : i + 2]
            assert a["left"] == b["left"] and a["right"] == b["right"] and a["pair"] == b["pair"]
            plotted.append(
                dict(
                    order="Losses" if arm == "loss" else "Cross+Losses",
                    position=a["pair"],
                    pair=a["left"] + a["right"],
                    within=int(a["within"] == "True"),
                    start_ms=a["sent_ms"],
                    end_ms=max(float(x["received_ms"]) for x in (a, b)),
                    delivery_ms=a["delivery_ms"],
                )
            )
    writecsv(paper / "delayed.csv", plotted)
    grade = lookup(rows("grade"), "run arm")
    verifier = []
    for arm in ["Full", "R", "Entry", "G"]:
        x = grade["pooled", arm]
        for col in ["scores", "zero", "changed_sql"]:
            assert all(int(x[col]) == 4 * int(grade[str(r), arm][col]) for r in range(1, 5))
        verifier.append(
            tex(
                [
                    arm if len(arm) > 1 else "$\\" + arm + "$",
                    count(int(x["scores"]) // 4),
                    count(int(x["zero"]) // 4),
                    *[latency(x[col]) for col in ("mean_ms", "p95_ms", "p99_ms")],
                ]
            )
        )
    tables["grade"] = verifier
    for name, lines in tables.items():
        (paper / (name + ".tex")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tables


def compare(tables, path):
    src = path.read_text(encoding="utf-8")
    for name, lines in tables.items():
        a, b = "% BEGIN " + name, "% END " + name
        assert src.count(a) == src.count(b) == 1
        found = src.split(a, 1)[1].split(b, 1)[0].strip().splitlines()
        if lines != found:
            raise ValueError("Manuscript differs from computed rows of " + name)
    print(f"All {len(tables)} tables match the manuscript ({sum(map(len, tables.values()))} rows).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--verify", type=Path, metavar="MAIN.TEX")
    args = parser.parse_args()
    result = build(args.results)
    if args.verify:
        compare(result, args.verify)
