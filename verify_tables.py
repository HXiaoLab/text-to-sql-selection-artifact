"""Compare the manuscript tables and selected claims with an offline replay."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path


def records(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def cells(row, fields, digits=0):
    return [format(float(row[f]), f",.{digits}f") for f in fields.split()]


def read_tex(source, name):
    section = source.split(r"\label{tab:" + name + "}", 1)[1].split(r"\bottomrule", 1)[0]
    body = section.split(r"\midrule", 1)[1]
    data = []
    for line in body.splitlines():
        if "&" in line and line.strip().endswith(r"\\"):
            data.append([c.strip() for c in line.rstrip()[:-2].split("&")])
    return data


def verify(tex, name, expected, positions):
    actual = read_tex(tex, name)
    if len(actual) != len(expected):
        raise ValueError((name, len(actual), len(expected)))
    for i, (row, required) in enumerate(zip(actual, expected, strict=True), 1):
        present = [row[j] for j in positions]
        if present != required:
            raise ValueError((name, i, present, required))
    print(f"{name:12s} {len(expected):2} rows verified")

def verify_audits(tex, results):
    # Restrict the checks to the two paragraphs reporting the observations.
    paired = json.loads((results / "a100/paired.json").read_text())
    changes = json.loads((results / "changes/summary.json").read_text())
    categories = changes["categories"]
    if paired["R_SQL_mismatch"] or paired["G_rows_mismatch"]:
        raise ValueError("At least one same-record check disagrees with Full")
    if categories["unclassified"] or categories["unquoted_case"]:
        raise ValueError("The text omits a nonempty category")
    n, different = changes["changed"], categories["different_tree"]
    same = "one" if categories["same_tree"] == 1 else str(categories["same_tree"])
    checks = {
        r"\brief{Holding judgments fixed}": [
            f"{paired['full_observations']:,} records",
            f"{paired['checks_per_contract']:,} checks per contract",
            r"zero SQL disagreements for $\R$", r"zero result disagreements for $\G$"],
        f"All {n} GradeSQL substitutions": [
            f"{n} GradeSQL substitutions", f"{categories['spacing_or_comments']} differ only",
            f"{same} more has the same parse tree",
            f"{categories['alias_form']} more match after alias normalization",
            f"{different} pairs ({100*different/n:.1f}" + r"\%)",
            f"{changes['overlapping']['predicate']} with different",
            f"question {changes['first_question']['different_tree']} (zero-based)"],
    }
    for key, phrases in checks.items():
        paragraph = tex[tex.index(key):].split("\n\n", 1)[0]
        for phrase in phrases:
            if phrase not in " ".join(paragraph.split()):
                raise ValueError(f"Check the Section 7 paragraph for {phrase!r}")
    print("Verified both Section 7 findings against the replay.")


def verify_boundaries(tex, results, unstable):
    def read(name):
        return records(results / "boundaries" / (name + ".csv"))

    grade = {r["reason"]: r for r in read("grade-endpoints")}
    all_scores, early = grade["all"], grade["one_before_last"]
    assert int(all_scores["saved"]) == int(early["saved"]) + int(grade["singleton"]["saved"])

    # The panel counts are from the archived upstream audit. A fresh audit needs the original SQL.
    panel = records(Path(__file__).resolve().parent / "source/omni/order-audit.csv")
    assert len(panel) == 6 and all(int(r["differences"]) == 0 for r in panel)
    flags_checked = sum(int(r["lists"]) for r in panel)
    lists = read("snapshot-lists")
    assert len(lists) == 132 and sum(int(r["vote_ex"]) for r in lists) == 53
    assert {r["question"] for r in lists if int(r["changed_partition"])} == {"37", "937"}
    assert {r["question"] for r in lists if int(r["changed_success"])} == {"1227"}
    assert len({r["db"] for r in lists if not int(r["same_image"])}) == 5
    assert all(r["full_all_ok"] == r["mini_all_ok"] for r in lists)
    successful = {r["question"] for r in lists if int(r["full_all_ok"])}
    candidates = read("snapshot-candidates")
    assert Counter(r["full_status"] for r in candidates) == {"ok": 433, "error": 161, "volatile": 11}
    groups = defaultdict(list)
    for r in candidates:
        if r["question"] in successful:
            assert len(groups[r["question"]]) == int(r["index"])
            groups[r["question"]].append(r["full_group"])
    # Cross-group first is a stable partition of the source pair order.
    flags = [[i == j for i, j in combinations(row, 2)] for row in groups.values()]
    assert len(flags) == len(successful) == 60
    assert sum(any(f) and not all(f) for f in flags) == 30
    assert sum(f != sorted(f) for f in flags) == 28
    slices = read("orders-slices")
    assert len(slices) == 12 and all(int(r["both"]) == 11 and
        int(r["delta_R"]) > 0 > int(r["delta_G"]) for r in slices)

    totals = read("orders-totals")
    by_config = defaultdict(dict)
    for r in totals:
        by_config[r["rule"], r["prompts"], r["size_B"]][r["order"]] = r
    for prompts in ("single", "dual"):
        for size in ("7", "14", "32"):
            orders = by_config["original", prompts, size]
            assert len(orders) == 20
            for order, key in (("source", "R"), ("cross", "G")):
                assert int(orders[order][key]) == min(int(o[key]) for o in orders.values())
    dual = by_config["original", "dual", "32"]
    source, cross = dual["source"], dual["cross"]
    assert source["entry"] == cross["entry"] == "340"
    shares = [100 * int(r["entry"]) / int(r["gap"]) for r in (source, cross)]
    joint, = [r for r in read("orders-joint") if (r["prompts"], r["size_B"]) == ("dual", "32")]
    assert [int(joint[k]) for k in ("up_down", "down_down", "up_up", "tie_tie")] == [17, 13, 2, 17]
    credit = [by_config["credit", "dual", s]["source"] for s in ("7", "14", "32")]
    assert all(r["Full"] == "1568" for r in credit)
    assert [int(r["group_changes"]) for r in credit] == [2, 4, 2]

    def triple(key):
        a, b, c = [format(int(r[key]), ",") for r in credit]
        return f"{a}, {b} and {c}"

    blocks = [r for r in read("service-order") if r["size_B"] == "14"][-20:]
    assert [int(b["block"]) for b in blocks] == list(range(141, 161))
    assert all(b["prompts"] == "both prompt orders" for b in blocks[5:15])
    assert [b["arm"] for b in blocks[15:17]] == ["cross-G", "source-R"]
    contrasts = {(r["size_B"], r["prompts"], r["left"], r["right"]): r
                 for r in read("service-pair-omissions")}
    assert len(contrasts) == 36 and {k for k, r in contrasts.items() if int(r["changes_sign"])} == unstable
    first = contrasts["14", "one prompt order", "full", "source-R"]
    both = contrasts["14", "both prompt orders", "source-R", "source-G"]
    prose = " ".join(tex.split())
    phrases = [
        f'{int(all_scores["ones"]):,} equal one and {int(all_scores["zeros"]):,} equal zero',
        f'tied on {int(all_scores["tied_max"]):,} lists',
        f'{int(early["questions"]):,} lists a one occurs',
        f'saving {int(early["saved"]):,} evaluations',
        f'Singletons save another {grade["singleton"]["saved"]}',
        f'Only {joint["up_down"]} of {joint["mixed"]} mixed lists',
        f'from {source["gap"]} to {cross["gap"]}',
        f'{shares[0]:.1f}\\% to {shares[1]:.1f}\\%',
        f'from {source["after"]} to {cross["after"]}',
        f'On {len(successful)} lists every candidate executed successfully',
        f'{int(source["Full"]) - int(credit[0]["Full"])} calls removed',
        'Full uses 1,568 calls', triple("R"), triple("G"), triple("SQL_changes"),
        f"{flags_checked:,}", 'Delivery-group vote & 53', '37 and 937', '1227',
        f'{float(first["omit_7_8_ms"]):+.1f}$~ms',
        f'{float(both["mean_ms"]):,.1f} to {float(both["omit_7_8_ms"]):.1f}~ms',
    ]
    for phrase in phrases:
        if phrase not in prose:
            raise ValueError(f"Check the manuscript claim containing {phrase!r}")
    print("Verified score endpoints, snapshot differences, fixed orders, direct credit and paired omissions.")


def verify_evidence(tex, results):
    path = results / "evidence"
    def read(filename):
        return records(path / (filename + ".csv"))
    def one(rows, **key):
        r, = [x for x in rows if all(x[k] == v for k, v in key.items())]
        return r
    totals = read("evidence-totals")
    rounds = [r for r in totals if r["round"] != "0" and r["stratum"] == "all"]
    omissions = [r for r in read("evidence-omit-db") if r["stratum"] == "all"]
    assert len(rounds) == 48 and len(omissions) == 66
    assert all(r["cross_reversal"] == r["cross_loss_reversal"] == "1" for r in rounds + omissions)
    fixed = read("fixed-controls")
    assert len(fixed) == 6
    assert [min(int(r["delta_R"]) for r in fixed), max(int(r["delta_R"]) for r in fixed)] == [13, 46]
    assert [min(int(r["delta_G"]) for r in fixed), max(int(r["delta_G"]) for r in fixed)] == [-64, -20]
    pooled = [r for r in totals if r["round"] == "0" and r["stratum"] == "all"]
    assert len(pooled) == 6
    for row in pooled:
        assert all(int(row[base+"_"+c]) > int(row[adaptive+"_"+c])
                   for base, adaptive in (("source", "loss"), ("cross", "cross_loss"))
                   for c in ("R", "G"))
        assert row["cross_loss_reversal"] == "1"
    assert sorted(int(r["incompatible"]) for r in pooled) == [5, 9, 12, 13, 15, 16]
    ex = one(pooled, size_B="32", prompts="dual")
    assert cells(ex, "min_gap source_gap cross_gap opposite incompatible intersection") == [
        "434", "486", "714", "17", "16", "6"]
    assert cells(ex, "source_R loss_R") == ["1,844", "1,446"]
    assert cells(one(totals, size_B="7", prompts="dual", stratum="mixed", round="0"),
                 "min_gap source_gap") == ["124", "92"]
    repeats = [r for r in rounds if r["size_B"] == "32" and r["prompts"] == "dual"]
    assert len(repeats) == 8
    for k, span in [("min_gap", (432, 436)), ("incompatible", (15, 16))]:
        vals = [int(r[k]) for r in repeats]
        assert (min(vals), max(vals)) == span
    exposure = read("exposure")
    panels = ["DPC-132", "DPC-368", "OmniSQL-5", "OmniSQL-8"]
    assert [int(one(exposure, panel=name, subset="all")["changed_schedule"])
            for name in panels] == [62, 181, 502, 699]
    prose = " ".join(tex.split())
    for phrase in ["5--16", "only six of the 17", "432 to 436 calls", "181 of the other 368",
                   "1,844 to 1,446", "502 (32.7", "699 (45.6", "124 calls", "92 extra calls"]:
        if phrase not in prose:
            raise ValueError(f"Check the manuscript claim containing {phrase!r}")
    print("Verified minima, adaptive calls, overlap, omissions and the four structural panels.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("main_tex", type=Path)
    parser.add_argument("results", type=Path)
    if not __debug__:
        parser.error("Enable Python assertions")
    args = parser.parse_args()
    tex = args.main_tex.read_text(encoding="utf-8")
    paper = args.results / "paper"

    def rows(pattern):
        return records(paper / ("table-" + pattern + ".csv"))

    def ci(r, name):
        return "[" + ", ".join(cells(r, name+"_lo "+name+"_hi", 1)) + "]"

    verify(tex, "work", [cells(r, "questions Full R G Full_minus_R R_minus_G")
                         for r in rows("02-work")], [2,4,5,6,7,8])

    def signed(r, field):
        lo, hi = int(r[field + "_min"]), int(r[field + "_max"])
        interval = f"[{lo:+},{hi:+}]" if lo != hi else f"{lo:+}"
        return "$" + interval + "$"

    labels = {"single": "Single", "unanimous": "One group", "distinct": "Distinct",
              "mixed": "Mixed", "all": "Total"}
    verify(tex, "structure",
           [[labels[r["stratum"]]] + cells(r, "questions Full R G R_minus_G strict_gap")
            for r in rows("03-structure")], range(7))
    verify(tex, "vote", [cells(r, "frequency_R frequency_G first_R first_G")
                         for r in rows("04-voting")], range(2,6))
    verify(tex, "tournament", [cells(r, "source_R source_G cross_R cross_G")
                               + [signed(r, f) for f in ("round_R", "round_G", "db_R", "db_G")]
                               for r in rows("05-copeland")], range(2,10))
    verify(tex, "evidence", [cells(r, "min_R min_G loss_R loss_G cross_loss_R cross_loss_G "
                                   "opposite incompatible intersection")
                             for r in rows("06-evidence")], range(2, 11))
    verify_evidence(tex, args.results)
    verify(tex, "clocks", [cells(r, "Full_ms R_ms G_ms Full_minus_R_ms FR_sd",1) + [ci(r,"FR")] +
                            cells(r,"R_minus_G_ms RG_sd",1) + [ci(r,"RG")]
                            for r in rows("07-latency")], range(1,10))
    verify(tex, "tails", [cells(r, "Full_p50 Full_p95 Full_p99 R_p50 R_p95 R_p99 G_p50 G_p95 G_p99")
                         + ["[" + ", ".join(cells(r, "loo_min_ms loo_max_ms", 1)) + "]"]
                         for r in rows("08-tails")], range(2,12))
    verify(tex, "ex", [cells(r,"correct")+cells(r,"EX_pct",1) for r in rows("09-accuracy")], [1,2])
    verify(tex, "drift", [cells(r,"same_round_R same_round_G Full_pair_SQL Full_pair_rows")
                          for r in rows("10-drift")], range(2,6))
    verify(tex, "intervals", [cells(r,"R_minus_G_ms",1)+[ci(r,"round"),ci(r,"db")]
                              for r in rows("11-intervals")], range(2,5))
    verify(tex, "preview", [cells(r,"preview_ms capped_ms eager_ms",2)
                            for r in rows("12-previews")], range(2,5))
    verify_audits(tex, args.results)
    order = rows("05-copeland")
    assert len(order) == 6 and all(r["round_both"] == "8" and r["db_both"] == "11" for r in order)
    path = args.results / "workloads"
    live = records(path / "latency-directions.csv")
    assert len(live) == 6 and sum(int(r["joint_rounds"]) for r in live) == 47
    assert [(r["size_B"], r["prompts"], i) for r in live
            for i in range(1, 9) if r[f"round{i}"] != "1"] == [("14", "one prompt order", 8)]
    mixed, = [r for r in records(path / "copeland-frozen.csv")
              if (r["size_B"], r["prompts"], r["stratum"]) == ("32", "dual", "mixed")]
    assert [int(mixed[k]) for k in ("questions", "changed_schedule", "R_down", "G_up")] == [67,61,13,2]
    grade = {r["stratum"]: r for r in records(path / "grade.csv")}
    changes = [int(grade[k]["sql_changes"]) for k in ("unanimous", "mixed", "all")]
    assert changes == [194, 17, 211] and int(grade["all"]["strict_gap"]) == 867
    judgments = json.loads((args.results / "a100/judges.json").read_bytes())
    states = judgments["flow_crosscheck"]["distinct_states"]
    paired = records(path / "latency-contrasts.csv")
    unstable = {(r["size_B"], r["prompts"], r["left"], r["right"])
                for r in paired if float(r["loo_min_ms"]) <= 0 <= float(r["loo_max_ms"])}
    assert unstable == {("14", "one prompt order", a, b) for a, b in (
        ("full", "source-R"), ("cross-R", "source-R"), ("cross-G", "source-G"))}
    verify_boundaries(tex, args.results, unstable)
    by_key = {(r["size_B"], r["prompts"], r["left"], r["right"]): r for r in paired}
    q = by_key["14", "one prompt order", "full", "source-R"]
    tail = by_key["32", "both prompt orders", "cross-R", "source-R"]
    checks = [f"{states:,} distinct states", "on 867 GradeSQL lists",
              f"{changes[0]} occur on lists with one group and {changes[1]} on mixed lists",
              f'just {mixed["changed_schedule"]} lists',
              f'{-float(q["admission_wait_diff_ms"]):.1f}~ms is additional admission wait',
              f'{float(tail["mean_diff_ms"]):.1f}~ms but reduces p99 by {-float(tail["p99_diff_ms"]):.1f}~ms']
    prose = " ".join(tex.split())
    for phrase in checks:
        if phrase.lower() not in prose.lower():
            raise ValueError(f"Check the reported value in {phrase!r}")
    print("Verified all 48 replay directions, 66 database omissions and 48 paired latency directions.")


if __name__ == "__main__":
    main()
