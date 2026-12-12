"""Export the structure, order and tail tables after the three descriptive checks."""
import argparse
import csv
from pathlib import Path


def read(p):
    with p.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(p, data):
    with p.open("x", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(data)


def export(results):
    data = results / "workloads"
    out = results / "paper"
    grade = read(data / "grade.csv")
    frozen = read(data / "copeland-frozen.csv")
    mode = {"one prompt order": "single", "both prompt orders": "dual"}
    strata = ("single", "unanimous", "distinct", "mixed", "all")
    structure = []
    for label, rows, fields in (
        ("GradeSQL", grade, ("R", "G", "R_minus_G", "strict_gap")),
        ("Copeland", [v for v in frozen if (v["size_B"], v["prompts"]) == ("32", "dual")],
         ("source_R", "source_G", "source_gap", "source_strict"))
    ):
        assert {x["stratum"] for x in rows} == set(strata) and len(rows) == len(strata)
        for group in strata:
            r = next(v for v in rows if v["stratum"] == group)
            row = dict(selector=label, stratum=group, questions=r["questions"], Full=r["Full"])
            row.update(zip(("R", "G", "R_minus_G", "strict_gap"), (r[f] for f in fields), strict=True))
            assert int(row["R_minus_G"]) == int(row["R"]) - int(row["G"])
            structure.append(row)
    write(out / "table-03-structure.csv", structure)

    orders = read(results / "checks/copeland-calls.csv")
    assert len(orders) == 6
    rounds = read(data / "copeland-round-signs.csv")
    db = read(data / "copeland-db-signs.csv")
    for r in orders:
        def get(rows):
            row, = [v for v in rows if (v["size_B"], v["prompts"], v["stratum"]) ==
                    (r["size_B"], mode[r["prompts"]], "all")]
            return row
        totals = get(frozen)
        assert all(r[k] == totals[k] for k in ("source_R", "source_G", "cross_R", "cross_G"))
        for how, rows, n in (("round", rounds, 8), ("db", db, 11)):
            values = get(rows)
            assert int(values["n"]) == n
            for field in ("R_min", "R_max", "G_min", "G_max", "both"):
                r[how+"_"+field] = values[field]
    write(out / "table-05-copeland.csv", orders)

    arms = read(data / "latency-arms.csv")
    by_arm = {(r["size_B"], r["prompts"], r["arm"]): r for r in arms}
    assert len(by_arm) == len(arms) == 30
    tails = []
    for c in read(data / "latency-contrasts.csv"):
        if (c["left"], c["right"]) != ("full", "source-R"):
            continue
        key = c["size_B"], c["prompts"]
        row = dict(prompts=c["prompts"], size_B=c["size_B"])
        for arm, label in (("full", "Full"), ("source-R", "R"), ("source-G", "G")):
            a = by_arm[key+(arm,)]
            assert int(a["questions"]) == 1056
            for p in (50, 95, 99):
                row[f"{label}_p{p}"] = a[f"p{p}_ms"]
        row.update({k: c[k] for k in ("loo_min_ms", "loo_max_ms")})
        tails.append(row)
    assert len(tails) == 6
    write(out / "table-07-tails.csv", tails)
    print("Exported the structure, Copeland and latency distribution tables.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    if not __debug__:
        parser.error("Enable assertions")
    export(parser.parse_args().results)
