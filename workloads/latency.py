"""Describe the measured service blocks and verify the released paired contrasts."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
from itertools import product
import json
import math
from pathlib import Path
import statistics as st

ROOT = Path(__file__).resolve().parents[1]
MODES = {"single": "one prompt order", "dual": "both prompt orders"}
CONFIGS = tuple(product(MODES, ("7", "14", "32")))
ARMS = ("full", "source-R", "source-G", "cross-R", "cross-G")
PAIRS = (("source-R", "source-G"), ("cross-R", "cross-G"),
         ("cross-G", "source-G"), ("cross-R", "source-R"),
         ("full", "cross-G"), ("full", "source-R"))
ROUNDS = range(1, 9)
COMPONENTS = ("arrival_slip", "admission_wait", "after_admission")
QUANTILES = (50, 95, 99)


def index(rows, *fields):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in fields)
        assert key not in result, ("duplicate", key)
        result[key] = row
    return result


def table(path, *fields):
    with path.open(newline="", encoding="utf-8") as f:
        return index(csv.DictReader(f), "size_B", "prompts", *fields)


def check(row, **expected):
    for field, value in expected.items():
        if isinstance(value, int):
            assert int(row[field]) == value, (field, row[field], value)
        else:
            assert math.isclose(float(row[field]), value, abs_tol=1e-7, rel_tol=0), (field, row[field], value)


def read_data(results):
    def load(name):
        with gzip.open(ROOT / "a100/judges" / (name + ".json.gz")) as f:
            return json.load(f)
    pools = load("pools")
    blocks = load("service")
    live = json.loads((results/"a100/judges.json").read_text())["live"]
    assert Counter(p["db"] for p in pools.values()) == {i: 12 for i in range(11)}
    assert len(blocks) == len(live["blocks"]) == 240
    cells = index(live["blocks"], "model", "mode", "rep", "arm")
    rows = table(results/"checks/rounds.csv", "round", "arm")
    data = defaultdict(dict)
    clocks = {}
    for block in blocks:
        size, mode, rep, arm = (block[k] for k in ("model", "mode", "rep", "arm"))
        key = (mode, size, rep)
        assert (mode, size) in CONFIGS and rep in ROUNDS and arm in ARMS and arm not in data[key]
        rate = live["rates"][size][mode]
        assert 0 < rate == block["rate"]
        requests = block["rows"]
        assert requests.keys() == pools.keys()
        offsets = {q: r[0] for q, r in requests.items()}
        assert offsets == clocks.setdefault(key, offsets)
        for q, r in requests.items():
            assert len(r) == 8 and all(type(v) is int and v >= 0 for v in r[:5])
            possible = math.comb(len(pools[q]["labels"]), 2) * (1 + (mode == "dual"))
            assert len(r[7]) <= r[4] <= possible
            if arm == "full":
                assert len(r[7]) == r[4] == possible
        data[key][arm] = list(requests.values())
        stats = summarize(data[key][arm])
        check(rows.pop((size, MODES[mode], str(rep), arm)),
              **{k: stats[k] for k in ("questions", "calls", "mean_ms", *(c+"_ms" for c in COMPONENTS))})
        check(cells.pop((size, mode, rep, arm)), paid=stats["calls"], mean=stats["mean_ms"],
              wait_mean=stats["admission_wait_ms"], outstanding=sum(v[4]-len(v[7]) for v in requests.values()))
    assert not cells and not rows
    assert len(data) == live["paired_rounds"] == 48
    for mode, size in CONFIGS:
        for rep in ROUNDS:
            arms = data[mode, size, rep]
            assert set(arms) == set(ARMS)
            if rep % 2 == 0:
                assert list(arms) == list(data[mode, size, rep-1])[::-1]
    return data, live


def summarize(records):
    n = len(records)
    assert n in (132, 1056)
    calls = sum(r[4] for r in records)
    totals = sorted(sum(r[1:4]) for r in records)
    parts = {c+"_ms": sum(r[j] for r in records) / (n*10**6) for j, c in enumerate(COMPONENTS, 1)}
    # Empirical inverse CDF, one-based rank ceil(p*n). Sort totals, never the components.
    tails = {f"p{p}_ms": totals[(p*n+99)//100 - 1] / 10**6 for p in QUANTILES}
    mean = sum(totals) / (n*10**6)
    assert math.isclose(sum(parts.values()), mean, abs_tol=1e-8)
    return dict(questions=n, calls=calls, calls_per_round=calls*132/n, **parts, mean_ms=mean, **tails)


def difference(left, right):
    assert left["questions"] == right["questions"]
    diff = {c+"_diff_ms": left[c+"_ms"]-right[c+"_ms"] for c in (*COMPONENTS, "p50", "p95", "p99")}
    return dict(calls_diff=left["calls"]-right["calls"],
                calls_diff_per_round=left["calls_per_round"]-right["calls_per_round"], **diff)


def contrasts(key, raw, by_round, pooled, old, timings, output):
    size, prompts = key["size_B"], key["prompts"]
    mode = next(k for k, name in MODES.items() if name == prompts)
    shifts = {}
    for left, right in PAIRS:
        labels = dict(**key, left=left, right=right)
        source = old.pop((size, prompts, left, right))
        # The live JSON measures source minus cross. The paper uses cross minus source.
        sign = -1 if left.startswith("cross") and right.startswith("source") else 1
        a, b = (left, right) if sign == 1 else (right, left)
        ref = timings.pop((size, mode, a, b))
        assert source["denominator"] == a
        check(ref, mean_A=pooled[a]["mean_ms"], mean_B=pooled[b]["mean_ms"])
        ns, pct, counts = [], [], []
        for i, r in enumerate(ROUNDS):
            u, v = by_round[r, left], by_round[r, right]
            # Integer totals determine all signs and exact ties.
            d = sum(sum(row[1:4]) for row in raw[r][left]) - sum(sum(row[1:4]) for row in raw[r][right])
            ns.append(d)
            ms = d / (132*10**6)
            delta = difference(u, v)
            counts.append(delta["calls_diff"])
            pct.append(100*ms/by_round[r, a]["mean_ms"])
            check(source, **{f"round{r}_ms": ms})
            assert abs(ms-sign*ref["round_ms"][i]) < 1e-7
            assert counts[-1] == sign*ref["round_calls"][i]
            output["round-contrasts"].append(dict(**labels, round=r, mean_diff_ms=ms, **delta))
        scale = 1056*10**6
        mean = sum(ns)/scale
        rounds = [d/(132*10**6) for d in ns]
        assert abs(mean-(pooled[left]["mean_ms"]-pooled[right]["mean_ms"])) < 1e-7
        loo = [(sum(ns)-d)/(924*10**6) for d in ns]
        signs = dict(positive_rounds=sum(d > 0 for d in ns), zero_rounds=ns.count(0),
                     negative_rounds=sum(d < 0 for d in ns))
        c_low, c_high = sorted(sign*v for v in ref["round95"])
        d_low, d_high = sorted(sign*v for v in ref["db95"])
        intervals = dict(round_lo_ms=c_low, round_hi_ms=c_high, db_lo_ms=d_low, db_hi_ms=d_high)
        check(source, mean_diff_ms=mean, round_sd_ms=st.stdev(rounds), positive_rounds=signs["positive_rounds"],
              median_round_pct=st.median(pct), pooled_pct=100*mean/pooled[a]["mean_ms"], **intervals)
        check(ref, mean_A_minus_B_ms=sign*mean, sd_ms=st.stdev(rounds), faster=sum(sign*d > 0 for d in ns))
        delta = difference(pooled[left], pooled[right])
        assert sum(counts) == delta["calls_diff"]
        assert abs(sum(delta[c+"_diff_ms"] for c in COMPONENTS)-mean) < 1e-7
        output["contrasts"].append(dict(**labels, mean_diff_ms=mean, **signs, loo_min_ms=min(loo),
                                         loo_max_ms=max(loo), **delta, **intervals,
                                         **{f"omit_{r}_ms": x for r,x in zip(ROUNDS,loo,strict=True)}))
        if sign == -1:
            shifts[left[-1]] = ns
    r, g = shifts["R"], shifts["G"]
    both = [int(x > 0 and y < 0) for x,y in zip(r,g,strict=True)]
    output["directions"].append(dict(**key, R_positive_rounds=sum(x > 0 for x in r),
                                     G_negative_rounds=sum(y < 0 for y in g), joint_rounds=sum(both),
                                     **{f"round{i}": v for i,v in enumerate(both,1)}))


def analyze(results):
    data, live = read_data(results)
    old = table(results/"checks/contrasts.csv", "left", "right")
    timings = index(live["timing"], "model", "mode", "A", "B")
    means = table(results/"checks/means.csv")
    output = defaultdict(list)
    for mode, size in CONFIGS:
        key = dict(size_B=size, prompts=MODES[mode])
        raw = {r: data[mode, size, r] for r in ROUNDS}
        rate = live["rates"][size][mode]
        by_round, pooled = {}, {}
        released = means.pop((size, MODES[mode]))
        for arm in ARMS:
            for r in ROUNDS:
                stats = summarize(raw[r][arm])
                by_round[r, arm] = stats
                output["blocks"].append(dict(**key, arm=arm, round=r, rate_qps=rate, **stats))
            stats = summarize([row for r in ROUNDS for row in raw[r][arm]])
            pooled[arm] = stats
            assert stats["calls"] == sum(by_round[r, arm]["calls"] for r in ROUNDS)
            column = "Full_ms" if arm == "full" else arm.replace("-", "_")+"_ms"
            check(released, **{column: stats["mean_ms"]})
            output["arms"].append(dict(**key, arm=arm, rate_qps=rate, **stats))
        contrasts(key, raw, by_round, pooled, old, timings, output)
    assert not means and not old and not timings
    assert {k: len(v) for k,v in output.items()} == {
        "blocks": 240, "arms": 30, "contrasts": 36, "round-contrasts": 288, "directions": 6}
    for name in ("arms", "blocks"):
        assert sum(r["questions"] for r in output[name]) == live["requests"] == 31680
        assert sum(r["calls"] for r in output[name]) == live["paid"] == 317018
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    if not __debug__:
        parser.error("Enable Python assertions.")
    args = parser.parse_args()
    tables = analyze(args.results)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        with (args.output / f"latency-{name}.csv").open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    print("Verified 240 blocks, 31,680 requests, 317,018 dispatched calls and 36 paired contrasts.")


if __name__ == "__main__":
    main()
