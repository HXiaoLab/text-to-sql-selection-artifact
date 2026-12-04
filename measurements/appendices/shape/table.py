"""Assemble the published result-shape table. The source supplement called it Table 13."""
import csv

SHAPES = (
    ("Empty", "empty", "0 rows"),
    ("1 row, 1 column", "1x1", "1x1"),
    ("1 row, multiple columns", "1xmany", "1xmulti"),
    ("Multiple rows, 1 column", "manyx1", "multix1"),
    ("Multiple rows and columns", "manyxmany", "multixmulti"),
    ("All candidates failed", "all_error", None),
)


def csv_rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def table_a6(out):
    voting = {(r["panel"], r["shape"]): r for r in csv_rows(out / "vote/by-shape.csv")}
    lever = {r["shape"]: r for r in csv_rows(out / "scored/shape.csv") if r["dataset"] == "LEVER"}
    result = []
    totals = [0] * 6
    for title, vote_label, lever_label in SHAPES:
        values = []
        for record in (voting["Spider", vote_label], voting["BIRD", vote_label], lever.get(lever_label)):
            values.extend((int(record["positive"]), int(record["n"])) if record else (0, 0))
        totals = [total + value for total, value in zip(totals, values)]
        result.append([title, *values])
    if any(int(row["n"]) for (panel, label), row in voting.items() if label in {"unknown", "delivery_error"}):
        raise ValueError("A voting category outside the published table has observations")
    if int(lever["unknown"]["n"]):
        raise ValueError("LEVER includes winners with unknown shape")
    with (out / "table-a6.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["winning_result", "spider_positive", "spider_total", "bird_positive", "bird_total",
                         "lever_positive", "lever_total"])
        writer.writerows(result)
        writer.writerow(["All", *totals])
