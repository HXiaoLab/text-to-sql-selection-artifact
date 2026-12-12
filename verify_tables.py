"""Check numerical table rows and both Section 7 audits against an offline replay."""
import argparse
import csv
import json
import re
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("main_tex", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    tex = args.main_tex.read_text(encoding="utf-8")
    paper = args.results / "paper"

    def rows(pattern):
        return records(paper / ("table-" + pattern + ".csv"))

    def ci(r, name):
        return "[" + ", ".join(cells(r, name+"_lo "+name+"_hi", 1)) + "]"

    verify(tex, "work", [cells(r, "questions Full R G Full_minus_R R_minus_G")
                         for r in rows("02-work")], [2,4,5,6,7,8])
    verify(tex, "vote", [cells(r, "frequency_R frequency_G first_R first_G")
                         for r in rows("03-voting")], range(2,6))
    verify(tex, "tournament", [cells(r, "source_R source_G cross_R cross_G")
                               for r in rows("04-copeland")], range(2,6))
    verify(tex, "clocks", [cells(r, "Full_ms R_ms G_ms Full_minus_R_ms FR_sd",1) + [ci(r,"FR")] +
                            cells(r,"R_minus_G_ms RG_sd",1) + [ci(r,"RG")]
                            for r in rows("05-latency")], range(1,10))
    verify(tex, "ex", [cells(r,"correct")+cells(r,"EX_pct",1) for r in rows("06-accuracy")], [1,2])
    verify(tex, "drift", [cells(r,"same_round_R same_round_G Full_pair_SQL Full_pair_rows")
                          for r in rows("07-drift")], range(2,6))
    verify(tex, "intervals", [cells(r,"R_minus_G_ms",1)+[ci(r,"round"),ci(r,"db")]
                              for r in rows("08-intervals")], range(2,5))
    verify(tex, "preview", [cells(r,"preview_ms capped_ms eager_ms",2)
                            for r in rows("09-previews")], range(2,5))
    verify_audits(tex, args.results)


if __name__ == "__main__":
    main()
