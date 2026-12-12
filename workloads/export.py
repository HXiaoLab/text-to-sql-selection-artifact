"""Export the structure, order and tail tables and the frozen controls."""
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


def compare(results):
    root = results/'boundaries'
    def select(items, **key):
        r, = [r for r in items if all(r[k]==v for k,v in key.items())]
        return r
    totals = read(root/'orders-totals.csv')
    slices = read(root/'orders-slices.csv')
    joint = read(root/'orders-joint.csv')
    snap = read(root/'snapshot-lists.csv')
    success = {r['question'] for r in snap if int(r['full_all_ok'])}
    for x in read(root/'orders-questions.csv'):
        assert (x['question'] in success) == bool(int(x['all_success']))
    assert len(success) == 60
    rows = []
    for summary in read(root/'orders-random.csv'):
        key = {k: summary[k] for k in ('prompts','size_B')}
        row = dict(key)
        for name in ('within','reverse'):
            t = select(totals, **key, rule='original', order=name)
            row.update({name+'_'+k: t[k] for k in ('R','G')})
        for col in ('R','G'):
            for k in ('mean','min','max'):
                row['random_'+col+'_'+k] = summary[col+'_'+k]
        part = select(slices, **key, slice='all_success')
        assert int(part['questions']) == len(success)
        row.update({k: part[k] for k in ('delta_R','delta_G')})
        row['opposite'] = select(joint, **key)['up_down']
        rows.append(row)
    assert len(rows) == 6
    folder = results / 'evidence'
    write(folder / 'fixed-controls.csv', rows)
    cost = read(folder / 'evidence-totals.csv')
    comparisons = []
    for control in rows:
        item = select(cost, prompts=control['prompts'], size_B=control['size_B'], round='0', stratum='all')
        assert control['opposite'] == item['opposite']
        columns = ('prompts', 'size_B', 'min_R', 'min_G', 'loss_R', 'loss_G',
                   'cross_loss_R', 'cross_loss_G', 'opposite', 'incompatible', 'intersection')
        comparisons.append({k: item[k] for k in columns})
    write(results / 'paper/table-06-evidence.csv', comparisons)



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
    write(out / "table-08-tails.csv", tails)
    compare(results)
    print("Exported the structure, Copeland and latency distribution tables.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    if not __debug__:
        parser.error("Enable assertions")
    export(parser.parse_args().results)
