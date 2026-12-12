"""Reconstruct and check the measured inputs for Figures 2–7 offline."""
import argparse
import gzip
import json
import math
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
SIZES = ("7", "14", "32")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def same(x, y, key="root"):
    if isinstance(y, dict):
        if set(x) != set(y):
            raise ValueError(f"{key}: different fields {set(x)^set(y)}")
        for k in x:
            same(x[k], y[k], f"{key}.{k}")
    elif isinstance(y, list):
        for i, (u, v) in enumerate(zip(x, y, strict=True)):
            same(u, v, f"{key}[{i}]")
    elif isinstance(y, (float, int)):
        if not math.isclose(x, y, rel_tol=1e-11, abs_tol=1e-8):
            raise ValueError(f"{key}: {x} != {y}")
    elif x != y:
        raise ValueError(f"{key}: {x} != {y}")


def driver():
    # The public tape encodes agreement, not database values. Index 1607
    # in the zero-based release corresponds to question 1608 in this tape.
    with gzip.open(HERE.parent / "tapes/vote.jsonl.gz", "rt") as stream:
        rows = (json.loads(line) for line in stream)
        q = next(r for r in rows if r["question"] == 1608 and r["size"] == 7)
    same(q["slots"], [0, 0, 1, 1, 1, 1, 1, 1], "driver.positions")
    a, b = q["u"]
    if (a["form"] == b["form"] or a["full"] != b["full"] or a["full"] < 0
            or q["native_rep"] != 0 or any(r["rows"] != 1 or r["width"] != 1 for r in (a, b))):
        raise ValueError("Driver example disagrees with the voting tape")


def credits(quality, frozen):
    costs = quality["GradeSQL"]["costs"]
    rows = []
    for label, data in [
        ("LEVER · Spider", quality["LEVER"]["Spider"]["costs"]),
        ("GradeSQL · BIRD", costs["BIRD"]["G"]),
        ("   with guard", costs["BIRD"]["guard"]),
        ("Spider · balanced", costs["balanced"]["G"]),
        ("   competitive", costs["competitive"]["G"]),
    ]:
        rows.append(dict(label=label, entry=data["entry"]["R"],
                         total=data["all"]["R"] - data["all"]["G"]))
    for size in SIZES:
        source = frozen[size]["dual"]["source"]
        label = ("Copeland · " if size == "7" else "   ") + size + "B"
        rows.append(dict(label=label, entry=source["entry"], total=source["R"] - source["G"]))
    return rows


def judges_data(judges, quality):
    counts = quality["LEVER"]["BIRD132"]["counts"]
    same(judges["frozen"]["baselines"], {k: counts[v] for k, v in
         zip(("first", "first_executable", "vote", "lever", "upper_bound"),
             ("first", "executable", "vote", "best", "oracle"))}, "BIRD132")
    frozen = judges["frozen"]["judges"]
    blocks = judges["live"]["blocks"]

    def series(size, mode, arm):
        series = [b for b in blocks if (b["model"], b["mode"], b["arm"]) == (size, mode, arm)]
        series.sort(key=lambda b: b["rep"])
        same([b["rep"] for b in series], list(range(1, 9)), f"{size}.{mode}.{arm}.rounds")
        return series

    def means(size, mode, arm):
        return [b["mean"] for b in series(size, mode, arm)]

    # Figure 4 measures change from source order with the contract fixed.
    scheduling = []
    for size in SIZES:
        totals = frozen[size]["dual"]
        for contract in ("G", "R"):
            source = means(size, "dual", "source-" + contract)
            cross = means(size, "dual", "cross-" + contract)
            scheduling.append(dict(size=size, contract=contract,
                calls=totals["cross"][contract] - totals["source"][contract],
                round_pct=[100 * (b/a - 1) for a, b in zip(source, cross)]))

    # Figure 5 measures savings from R in source order. Every round has 132 requests.
    latency = []
    for mode in ("single", "dual"):
        for size in SIZES:
            r = means(size, mode, "source-R")
            g = means(size, mode, "source-G")
            latency.append(dict(size=size, mode=mode,
                round_pct=[100 * (1-b/a) for a, b in zip(r, g)],
                pooled=100 * (1-fmean(g)/fmean(r))))
    fourteen = [{k: b[k] for k in ("arm", "rep", "paid", "mean", "wait_mean")}
                for b in blocks if b["model"] == "14" and b["mode"] == "single"
                and b["arm"] in ("source-G", "source-R")]
    full = dict(source="a100/judges.json", selector=dict(model="14", mode="single", arm="full"),
                field="live.blocks", units="Mean latency in ms per request",
                rounds=[dict(rep=b["rep"], mean=b["mean"]) for b in series("14", "single", "full")])
    return dict(credit=credits(quality, frozen), scheduling=scheduling,
                latency=latency, fourteen=fourteen), full


def retrieval(point, engines):
    sqlite = point["batch"]["1"]
    # SQLite stores Capped minus Eager. Negate the point and reverse the interval.
    mean, low, high = sqlite["S_minus_U_ms"]
    result = {"spider_sqlite": dict(U_minus_S_ms_95=[-mean, -high, -low],
              policies_mean_ms=[sqlite["arms"][k]["ms"]["mean"] for k in ("R", "S", "U")])}
    for name in ("bird_duck", "bird_pg", "spider_duck", "spider_pg"):
        cell = engines[name]
        diff = cell["contrasts"]["U-S"]
        result[name] = dict(U_minus_S_ms_95=[diff["mean_ms"], *diff["db95_ms"]],
            policies_mean_ms=[cell["policies"][k]["mean_ms"] for k in ("Zero", "S", "U")])
    for name, row in result.items():
        _, capped, eager = row["policies_mean_ms"]
        same(eager - capped, row["U_minus_S_ms_95"][0], name)
    return result


def chronological(judges):
    cells = {(v['model'],v['mode'],v['rep'],v['arm']): v['mean'] for v in judges['live']['blocks']}
    with gzip.open(HERE.parent/'a100/judges/service.json.gz') as f:
        tape = json.load(f)
    rows = []
    for index,b in enumerate(tape, 1):
        key = (b['model'],b['mode'],b['rep'],b['arm'])
        mean = sum(sum(r[1:4]) for r in b['rows'].values())/(132*10**6)
        same(mean, cells.pop(key), f'block {index}')
        if b['model']=='14' and b['rep'] >= 7:
            rows.append(dict(block=index, mode=b['mode'], rep=b['rep'], arm=b['arm'], mean_ms=mean))
    assert not cells and [r['block'] for r in rows] == list(range(141,161))
    return rows


def build(root):
    data, full = judges_data(read(root/"judges.json"), read(root/"quality.json"))
    data["engines"] = retrieval(read(root/"pointwise.json"), read(root/"engines.json"))
    with gzip.open(HERE.parent/'a100/judges/pools.json.gz') as stream:
        pool = json.load(stream)['769']
    assert all(pool['success'])
    data['witness'] = dict(question=769, groups=pool['labels'],
                           votes=[list(p) for p in zip(*pool['judgments']['7'], strict=True)])
    data["chronology"] = chronological(read(root/"judges.json"))
    return data, full


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="a100 folder containing the four replay reports")
    root = parser.parse_args().directory
    driver()
    data, full = build(root)
    reports = {"plot-data.json": data, "full-14b.json": full}
    for name, values in reports.items():
        same(values, read(HERE/name), name)
    for name, values in reports.items():
        (root/name).write_text(json.dumps(values, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print("Verified the driver vote, BIRD controls and all plot inputs, including eight Full rounds.")


if __name__ == "__main__":
    main()
