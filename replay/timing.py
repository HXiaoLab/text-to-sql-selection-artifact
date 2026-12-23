"""Rebuild the paired clocks in Sections 4 and 5 from individual timed runs."""

from collections import Counter, defaultdict
from itertools import combinations
from statistics import fmean

from .common import DPC, figure, records, write
from .paths import validate
from .rules import direct, multiplier
from .sampling import rate
from .selection import points

PANEL = [("dpc", x, 0) for x in DPC] + [("ops", "g9", 0)]
FRESH = [("fresh", c, t) for c in ("bird", "spider") for t in (3, 9)]


def status(g, d):
    if len(set(g)) == 1:
        return "unanimous"
    freq = Counter(g[i] for i in d)
    high = {h: (freq[h] * (2 * len(g) - g.count(h) - 1), -g.index(h)) for h in set(g)}
    low = {h: (freq[h] * (g.count(h) - 1), -g.index(h)) for h in set(g)}
    first = max(low, key=low.get)
    return "initial" if low[first] > max(v for h, v in high.items() if h != first) else "open"


def group_runs(r):
    arms = defaultdict(list)
    for p in r["passes"]:
        arms[p["arm"]].append(p)
    assert all([x["rep"] for x in arm] == [0, 1, 2] for arm in arms.values())
    return arms


def mean(visits, stop):
    return fmean(p[stop + "_ns"] for p in visits) / 1e6


def schedule(r):
    a = group_runs(r)
    rep = mean(a["rep"], "r")
    seq = a["upper"]
    rows = mean(seq, "g")
    sql = mean(seq, "r")
    initial = fmean(p["g_ns"] if p["G"] == 0 else p["r_ns"] for p in seq) / 1e6
    case = status(r["g"], r["draw"])
    assert all((p["G"] == 0) == (case != "open") for p in seq)
    item = dict(
        one=1,
        delta=rows - rep,
        delta_sql=sql - rep,
        delta_initial=initial - rep,
        rep=rep,
        G=rows,
        initial=initial,
        R=sql,
        saved=sql - rows,
    )
    if "gen_ns" in r:
        item["total"] = (r["gen_ns"] + r["exec_ns"]) / 1e6 + sql
    return case, item


def performance(tag, requests):
    """Resample the two selectors together, after averaging the three passes."""
    cols = defaultdict(list)
    for r in requests:
        a = group_runs(r)
        x = [v["sql"] for v in a["upper"]]
        y = [v["sql"] for v in a["rep"]]
        g, ex = r["g"], r["labels"]
        scored = int(None not in ex)
        cols["sql"].append(fmean(i != j for i, j in zip(x, y)))
        cols["rows"].append(fmean(g[i] != g[j] for i, j in zip(x, y)))
        cols["scored"].append(scored)
        cols["repair"].append(fmean(ex[i] > ex[j] for i, j in zip(x, y)) if scored else 0)
        cols["loss"].append(fmean(ex[i] < ex[j] for i, j in zip(x, y)) if scored else 0)
        cols["gain"].append(cols["repair"][-1] - cols["loss"][-1])
        cols["one"].append(1)
    spec = {k: (k, "scored" if k == "gain" else "one", 100) for k in ("gain", "sql", "rows")}
    intervals = rate("accuracy" + str(tag) + "rep", [r["db"] for r in requests], cols, spec)
    return dict(
        setting=tag[1],
        theta=tag[2] / 10 if tag[2] else "",
        n=len(requests),
        scored=sum(cols["scored"]),
        **{
            x["metric"] + "_" + k: f"{round(float(x[k]), 9) or 0:.9f}"
            for x in intervals
            for k in ("value", "lo", "hi")
        },
    )


def contrast(tag, requests):
    """Take differences in milliseconds before dividing by the same mean baseline."""
    case, q = zip(*(schedule(r) for r in requests))
    cols = {k: [r[k] for r in q] for k in q[0]}
    spec = {
        "G": ("delta", "rep", 100),
        "initial": ("delta_initial", "rep", 100),
        "R": ("delta_sql", "rep", 100),
        "difference": ("delta", "one", 1),
    }
    if tag[0] == "fresh":
        spec["end_to_end"] = ("saved", "total", 100)
    stats = rate("clock" + str(tag), [r["db"] for r in requests], cols, spec)
    ci = {c["metric"]: c for c in stats}
    base = fmean(cols["rep"])
    setting = tag[1]
    theta = tag[2] / 10 if tag[2] else ""
    row = dict(setting=setting, theta=theta, rep_ms=f"{base:.6f}")
    for s in ("G", "initial", "R"):
        for k in ("lo", "value", "hi"):
            row[s + "_" + k] = f"{1 + ci[s][k] / 100:.7f}"
    parts = []
    for name in ("unanimous", "initial", "open"):
        items = [v for v, c in zip(q, case) if c == name]
        net = sum(x["delta"] for x in items) / len(q)
        row[name + "_pct"] = f"{100 * net / base:.7f}"
        row[name + "_n"] = len(items)
        parts.append(
            dict(
                setting=setting,
                theta=theta,
                stage=name,
                n=len(items),
                **{k + "_ms": fmean(v[k] for v in items) for k in ("G", "initial", "R", "rep")},
                weighted_difference_ms=net,
            )
        )
    assert abs(sum(p["weighted_difference_ms"] for p in parts) - ci["difference"]["value"]) < 1e-7
    source = fmean(mean(group_runs(r)["source"], "g") for r in requests) if tag[0] == "dpc" else ""
    if source:
        assert fmean(cols["G"]) < base < min(source, fmean(cols["initial"]))
    share = 100 * sum(v["initial"] - v["G"] for v in q) / sum(cols["saved"])
    detail = dict(
        setting=setting,
        theta=theta,
        n=len(q),
        source_ms=source,
        **{k + "_ms": fmean(cols[k]) for k in ("G", "initial", "R", "rep")},
        difference_ms=ci["difference"]["value"],
        lo=ci["difference"]["lo"],
        hi=ci["difference"]["hi"],
        in_flight_pct=share,
        **{"end_to_end_" + k: ci.get("end_to_end", {}).get(k, "") for k in ("value", "lo", "hi")},
    )
    return row, detail, parts


def pipeline(tag, requests):
    result = []
    for arm in ("upper", "cop"):
        n = len(requests)
        a = Counter()
        for r in requests:
            for p in group_runs(r)[arm]:
                for k in ("gen", "exec"):
                    a[k] += r[k + "_ns"]
                a["R"] += p["r_ns"]
                a["G"] += p["g_ns"]
                stage = (
                    "unanimous" if len(set(r["g"])) == 1 else "initial" if not p["G"] else "later"
                )
                a[stage] += p["r_ns"] - p["g_ns"]
        a["total_R"] = a["R"] + a["gen"] + a["exec"]
        a["total_G"] = a["G"] + a["gen"] + a["exec"]
        assert sum(a[k] for k in ("unanimous", "initial", "later")) == a["total_R"] - a["total_G"]
        assert a["unanimous" if arm == "upper" else "initial"] == 0
        fmt = lambda k: f"{a[k] / (3 * n * 1e6):.7f}"
        result.append(
            dict(
                setting=tag[1],
                theta=tag[2] / 10,
                arm=arm,
                n=n,
                **{k: fmt(k) for k in ("unanimous", "initial", "later")},
                **{k + "_ms": fmt(k) for k in ("R", "G", "total_R", "total_G", "gen", "exec")},
                saved_pct=100 * (1 - a["total_G"] / a["total_R"]),
            )
        )
    return result


def bird_controls(requests, out):
    """Fixed judgments for Vote. Actual runs for resampling and static batching."""
    cnt = Counter()
    batch = []
    for r in requests:
        g = r["g"]
        w = multiplier(g, r["draw"])["draws"]
        vote = w.index(max(w))
        picked = direct(g, points(len(g), r["points"]), w, "split")
        labels = r["labels"]
        if None not in labels:
            cnt["scored"] += 1
            cnt["fixed"] += int(labels[picked] > labels[vote])
            cnt["harmed"] += int(labels[picked] < labels[vote])
        a = group_runs(r)
        reps = [p["sql"] for p in a["rep"]]
        for x, y in combinations(reps, 2):
            cnt["self_changes"] += int(x != y)
        batch.append(mean(a["upper"], "g") if not a["upper"][0]["G"] else mean(a["batch"], "r"))
    assert (cnt["fixed"], cnt["harmed"], cnt["self_changes"]) == (48, 14, 2309)
    assert round(fmean(batch) / 1000, 2) == 1.07
    write(
        out / "bird_controls.csv",
        [
            dict(
                n=len(requests),
                **cnt,
                comparisons=len(requests) * 3,
                self_change_pct=100 * cnt["self_changes"] / (3 * len(requests)),
                static_batch_ms=fmean(batch),
            )
        ],
    )


def replay(out):
    raw = defaultdict(list)
    fresh = defaultdict(set)
    keys = set()
    for r in records("timing/requests.jsonl.gz"):
        validate(r)
        assert r["key"] not in keys
        keys.add(r["key"])
        tag = (r["panel"], r.get("corpus", r["model"]), r["theta"])
        separate = r["panel"] == "fresh" and r["gpu"] == "r6000"
        if r["panel"] == "fresh":
            fresh[r["corpus"], r["gpu"], r["theta"]].add(r["qid"])
        if r["g"]:
            raw[separate, tag].append(r)
    for c, n, m in [("bird", 1330, 204), ("spider", 902, 132)]:
        a, b = fresh[c, "a6000", 3], fresh[c, "r6000", 3]
        assert len(a) == n and len(b) == m and not a & b
        assert a == fresh[c, "a6000", 9] and b == fresh[c, "r6000", 9]
    assert len(keys) == 8036
    estimates = []
    parts = []
    ratios = []
    accuracy = []
    for tag in PANEL + FRESH:
        values = raw[False, tag]
        row, detail, by_stage = contrast(tag, values)
        ratios.append(row)
        estimates.append(detail)
        parts.extend(by_stage)
        accuracy.append(performance(tag, values))
    figure(out, "contrasts", ratios)
    # Match timed_accuracy.csv precision when serializing the intervals. BLAS
    # reductions can differ in the last binary digits on different CPUs.
    reported = []
    for row in estimates:
        display = row.copy()
        for key in (
            "lo",
            "hi",
            "difference_ms",
            "end_to_end_value",
            "end_to_end_lo",
            "end_to_end_hi",
        ):
            if display[key] != "":
                display[key] = f"{round(float(display[key]), 9) or 0:.9f}"
        reported.append(display)
    write(out / "timing.csv", reported)
    write(out / "timing_by_class.csv", parts)
    write(out / "timed_accuracy.csv", accuracy)
    clocks = [v for tag in FRESH for v in pipeline(tag, raw[False, tag])]
    figure(
        out,
        "pipeline",
        [
            {k: x for k, x in v.items() if k not in ("gen_ms", "exec_ms", "saved_pct")}
            for v in clocks
        ],
    )
    write(out / "pipeline_a6000.csv", clocks)
    write(out / "pipeline_rtx6000.csv", [v for tag in FRESH for v in pipeline(tag, raw[True, tag])])
    bird_controls(raw[False, ("fresh", "bird", 9)], out)
    significant = {
        (r["setting"], r["theta"]): [round(float(r["gain_" + k]), 2) for k in ("value", "lo", "hi")]
        for r in accuracy
        if float(r["gain_lo"]) * float(r["gain_hi"]) > 0
    }
    assert significant == {("q32", ""): [2.05, 0.29, 3.90], ("bird", 0.3): [-0.47, -0.94, -0.03]}, (
        significant
    )
    assert [round(float(estimates[6]["end_to_end_" + k]), 1) for k in ("value", "lo", "hi")] == [
        6.1,
        5.4,
        6.9,
    ]
    assert [round(f(r["in_flight_pct"] for r in estimates)) for f in (min, max)] == [31, 49]
    assert [round(-estimates[1][k], 1) for k in ("difference_ms", "hi", "lo")] == [19.6, 5.7, 32.9]
    print(
        "Checked 8,036 request records, paired times and accuracy across nine settings.", flush=True
    )
