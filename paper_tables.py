"""Export manuscript checks from the public numerical artifact and its full CPU replay."""
import argparse
import csv
import gzip
from policies.groups import replay as flash_replay
import json
import math
import statistics as st
from collections import defaultdict
from itertools import combinations, product
from pathlib import Path

MODES = {"single": "one prompt order", "dual": "both prompt orders"}
CONFIGS = list(product(MODES, ("7", "14", "32")))
ARMS = ("full", "source-R", "source-G", "cross-R", "cross-G")


def write(out, name, columns, rows):
    with (out / name).open("x", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(columns.split())
        w.writerows(rows)


def work(out, artifact, records, replay, pools, judges):
    table = []
    headers = "selector panel schedule unit questions Full R G Full_minus_R R_minus_G zero_G_questions entry_extra later_extra"
    def add(name, panel, schedule, unit, n, full, r, g, zero, entry):
        assert full >= r >= g >= 0 and 0 <= entry <= r-g and 0 <= zero <= n
        table.append([name, panel, schedule, unit, n, full, r, g, full-r, r-g, zero, entry, r-g-entry])

    with gzip.open(replay / "schedules/vote-questions.csv.gz", "rt") as f:
        votes = [r for r in csv.DictReader(f) if r["order"] == "frequency"]
    for panel in ("Spider/OmniSQL-7B/8", "BIRD/OmniSQL-7B/8/spider"):
        v = [r for r in votes if r["panel"] == panel]
        assert all(int(r["G"]) > 0 for r in v)
        add("OmniSQL 7B vote", panel.split("/")[0], "frequency first", "execution",
            len(v), *(sum(int(r[k]) for r in v) for k in ("keys", "R", "G")), 0, 0)

    flash = flash_replay(artifact)
    add("Flash-SQLite", "Three samples", "largest group first", "verifier score",
        flash["questions"], flash["Full"], flash["R"], flash["G"], flash["zero_G"], 0)

    quality = json.loads((replay / "a100/quality.json").read_bytes())
    def verifier(name, panel, schedule, total, costs):
        a, b = costs["all"], costs["entry"]
        add(name, panel, schedule, "verifier score", a["n"], total, a["R"], a["G"], b["n"], b["extra"])
        assert a["R"]-a["G"] == b["extra"] + costs["contested"]["extra"]
    lever = sum(len(set(q["tokens"])) for q in records("tapes/lever.jsonl.gz"))
    verifier("LEVER", "Spider", "highest bound first", lever, quality["LEVER"]["Spider"]["costs"])
    grade = defaultdict(int)
    roster = json.loads((artifact/"source/gradesql/roster.json").read_bytes())
    screen = json.loads((artifact/"source/gradesql/screen.json").read_bytes())
    images = json.loads((artifact/"source/gradesql/evidence/source.json").read_bytes())
    assert {x["family"] for x in images} == set(roster["population_by_db"])
    assert len(roster["screen_order"]) == 400 and len(screen) == 182
    assert [x["q"] for x in screen] == roster["screen_order"][:len(screen)]
    assert all(roster["database_by_id"][str(x["q"])] == x["family"] for x in screen)
    selected = [x for x in screen if x["eligible"]]
    assert len(selected) == 40 and len({x["family"] for x in selected}) == 27
    spider = records("a100/pointwise/data/gradesql.jsonl.gz")
    assert sorted(roster["natural"]) == sorted(q["q"] for q in spider if q["role"] == "natural")
    assert sorted(x["q"] for x in selected) == sorted(q["q"] for q in spider if q["role"] == "stress")
    for q in spider:
        tier = max(s["tier"] for s in q["slots"])
        grade[{"natural":"balanced", "stress":"competitive"}[q["role"]]] += len(
            {s["key"] for s in q["slots"] if s["tier"] == tier})
    grade["BIRD"] = sum(len({s["key"] for s in q["scores"]}) for q in records("a100/quality/data/grade-scores.jsonl.gz"))
    assert grade["BIRD"] == quality["GradeSQL"]["BIRD"]["top_tier_scores"]
    for k, guard in (("balanced", False), ("competitive", False), ("BIRD", False), ("BIRD", True)):
        label = ("BIRD guarded" if guard else "BIRD") if k == "BIRD" else "Spider "+k
        verifier("GradeSQL", label, "source order", grade[k], quality["GradeSQL"]["costs"][k]["guard" if guard else "G"])

    labels = [p["labels"] for p in pools.values()]
    zero = [l for l in labels if len(set(l)) == 1]
    ko = json.loads((replay / "a100/pairwise.json").read_bytes())["32B"]["canonical"]["bills"]["knockout-source"]
    add("Knockout 32B", "BIRD", "source order", "judge call", len(labels), sum(len(l)-1 for l in labels),
        ko["R"], ko["G"], len(zero), sum(len(l)-1 for l in zero))
    for mode, size in CONFIGS:
        c = judges["frozen"]["judges"][size][mode]
        assert c["full"] == sum(math.comb(len(l), 2) for l in labels) * (1 + (mode == "dual"))
        for key, order in (("source", "source order"), ("cross", "cross-group first")):
            z = c[key]
            assert z["zero_G"] == len(zero) and z["entry"] == c["source"]["entry"]
            add(f"Copeland {size}B {MODES[mode]}", "BIRD", order, "judge call", len(labels),
                c["full"], z["R"], z["G"], len(zero), z["entry"])
    primary = [r for r in table if "Copeland" not in r[0] or
               ("32B" in r[0] and r[2] == "source order")]
    assert [r[9] for r in primary] == [85,85,0,610,57,3,1872,1061,116,250,486]
    write(replay/"paper", "table-02-work.csv", headers.split(" zero_G_questions")[0], [r[:10] for r in primary])
    write(out, "work.csv", headers, table)


def live(out, blocks, pools, judges):
    totals, pairs, detail, contrasts = [], [], [], []
    for mode, size in CONFIGS:
        key = [size, MODES[mode]]
        data = {(b["rep"], b["arm"]): b["rows"] for b in blocks if (b["mode"], b["model"]) == (mode, size)}
        assert len(data) == 40 and all(r.keys() == pools.keys() for r in data.values())
        means = defaultdict(list)
        for (rep, arm), rows in sorted(data.items()):
            # Each record starts with planned offset, arrival slip, admission wait, and service duration in ns.
            slip, wait, service = (st.mean(r[i] for r in rows.values()) / 1e6 for i in range(1, 4))
            if arm == "full":
                for q, r in rows.items():
                    scores = [0] * len(pools[q]["labels"])
                    assert len(r[7]) == r[4] == math.comb(len(scores), 2) * (1 + (mode == "dual"))
                    for _, winner in r[7]:
                        scores[winner] += 1
                    assert scores.index(max(scores)) == r[5]
            means[arm].append(slip+wait+service)
            detail.append([*key, rep, arm, len(rows), sum(r[4] for r in rows.values()), slip, wait, service, means[arm][-1]])
        totals.append([*key, *(st.mean(means[a]) for a in ARMS)])
        for t in judges["live"]["timing"]:
            if (t["mode"], t["model"]) != (mode, size):
                continue
            a, b = t["A"], t["B"]
            # Order effects use cross minus source. Savings use the original baseline minus the alternative.
            order = a.startswith("source") and b.startswith("cross")
            sign = -1 if order else 1
            diff = [sign*(x-y) for x, y in zip(means[a], means[b], strict=True)]
            assert len(diff) == 8 and all(abs(x-sign*y)<1e-7 for x,y in zip(diff,t["round_ms"], strict=True))
            pct = [100*d/x for d,x in zip(diff,means[a])]
            assert abs(st.median(pct) - sign*t["round_median_pct"]) < 1e-7
            assert abs(100*sum(diff)/sum(means[a]) - sign*t["mean_ratio_pct"]) < 1e-7
            ci = sorted(sign*x for x in t["round95"])
            db = sorted(sign*x for x in t["db95"])
            contrasts.append([*key, b if order else a, a if order else b, a, st.mean(diff), st.stdev(diff),
                              *ci, *db, st.median(pct), 100*sum(diff)/sum(means[a]), sum(d>0 for d in diff), *diff])
        # A question's winner index identifies one distinct SQL. Its label identifies the result under G.
        diff_r = diff_g = 0
        for left, right in combinations(range(1, 9), 2):
            for q, pool in pools.items():
                i, j = (data[k, "full"][q][5] for k in (left, right))
                diff_r += i != j
                diff_g += pool["labels"][i] != pool["labels"][j]
        pairs.append([*key, 28, len(pools), 28*len(pools), diff_r, diff_g])
    assert len(contrasts) == 36 and len(detail) == 240 and sum(r[5] for r in detail) == 317018
    write(out, "means.csv", "size_B prompts Full_ms source_R_ms source_G_ms cross_R_ms cross_G_ms", totals)
    write(out, "rounds.csv", "size_B prompts round arm questions calls arrival_slip_ms admission_wait_ms after_admission_ms mean_ms", detail)
    write(out, "contrasts.csv", "size_B prompts left right denominator mean_diff_ms round_sd_ms round_lo_ms round_hi_ms "
          "db_lo_ms db_hi_ms median_round_pct pooled_pct positive_rounds "+" ".join(f"round{i}_ms" for i in range(1,9)), contrasts)
    write(out, "full-pairs.csv", "size_B prompts round_pairs questions comparisons R_SQL_differences G_result_differences", pairs)


def read_csv(p):
    with p.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def export(results):
    artifact = Path(__file__).resolve().parent
    paper = results/"paper"
    checks = results/"checks"
    paper.mkdir()
    checks.mkdir()

    def records(path):
        with gzip.open(artifact/path, "rt", encoding="utf-8") as f:
            return [json.loads(line) for line in f] if path.endswith(".jsonl.gz") else json.load(f)

    pools = records("a100/judges/pools.json.gz")
    judges = json.loads((results/"a100/judges.json").read_bytes())
    work(checks, artifact, records, results, pools, judges)
    live(checks, records("a100/judges/service.json.gz"), pools, judges)
    summary = read_csv(results/"schedules/vote-summary.csv")
    votes = {(v["panel"], v["order"]): v for v in summary}
    panels = ["Spider/OmniSQL-7B/8", "Spider/OmniSQL-14B/8", "Spider/OmniSQL-32B/8",
              "BIRD/OmniSQL-7B/8/spider", "Spider/OmniSQL-7B/5", "Spider/DPC-Qwen7B/5"]
    results_by_question = read_csv(checks/"work.csv")
    numbers = {r["panel"]: int(r["questions"]) for r in results_by_question[:2]}
    assert [numbers[x] for x in ("Spider", "BIRD")] == [2147, 1534]
    assert len(pools) == 132
    pointwise = json.loads((results/"a100/pointwise.json").read_bytes())
    previews = pointwise["batch"]["1"]["arms"]["U"]["reads_per_100"]
    assert previews == 1780 and pointwise["bootstrap"]["clusters"] == 19
    # Descriptive metadata for Table 1. Counts overlap between the study samples.
    flash_counts = defaultdict(int)
    for r in records("tapes/flash.jsonl.gz"):
        flash_counts[r["panel"]] += 1
    assert [flash_counts[k] for k in ("qwen","luthor","omni")] == [480,28,32]
    write(paper, "table-01-design.csv", "study sample questions initial_results",
          [["Voting", "Spider test", numbers["Spider"], "none"],
           ["Voting", "BIRD development", numbers["BIRD"], "none"],
           *[["Flash-SQLite", name, flash_counts[k], "complete"] for k,name in
             (("qwen","Spider"),("luthor","Luthor"),("omni","Spider 2.0-Lite"))],
           *[[r["selector"], r["panel"], r["questions"], "complete"] for r in results_by_question[3:7]],
           ["Pairwise judging", "BIRD Mini-Dev questions, Full Dev groups", len(pools), "complete"],
           ["Preview study", "Spider development", 100, "partial"],
           ["Preview study", "BIRD Mini-Dev questions", len(pools), "partial"]])

    schedules = []
    for name in panels:
        freq = votes[name,"frequency"]
        first = votes[name,"first_frequency"]
        changes = [int(first[k])-int(freq[k]) for k in ("R","G")]
        assert changes == [int(first[k+"_change"]) for k in ("R","G")]
        schedules.append([name, freq["n"], freq["R"], freq["G"], first["R"], first["G"],
                          *changes, *[first[k+"_change"+suffix] for k in ("R","G")
                                      for suffix in ("_per100","_ci_lo","_ci_hi")]])
    assert [r[6:8] for r in schedules] == [[-93,-10],[-80,12],[-80,18],[-74,10],[-15,67],[-18,72]]
    write(paper, "table-04-voting.csv",
          "panel questions frequency_R frequency_G first_R first_G change_R change_G "
          "R_per100_change R_low R_high G_per100_change G_low G_high", schedules)
    frozen = judges["frozen"]
    write(checks, "copeland-calls.csv", "prompts size_B source_R source_G cross_R cross_G",
          [[MODES[mode], size, *[frozen["judges"][size][mode][o][k]
                                  for o in ("source","cross") for k in ("R","G")]]
           for mode, size in CONFIGS])

    comparisons = {(x["size_B"], x["prompts"], x["left"], x["right"]): x
                   for x in read_csv(checks/"contrasts.csv")}
    clocks, intervals, sensitivity = [], [], []
    for row in read_csv(checks/"means.csv"):
        config = row["size_B"], row["prompts"]
        saving = comparisons[config+("full","source-R")]
        gap = comparisons[config+("source-R","source-G")]
        assert int(gap["positive_rounds"]) == 8
        if row["prompts"] == MODES["dual"]:
            clocks.append([row["size_B"], row["Full_ms"], row["source_R_ms"], row["source_G_ms"],
                           *[x[k] for x in (saving,gap)
                             for k in ("mean_diff_ms","round_sd_ms","round_lo_ms","round_hi_ms")]])
        intervals.append([row["prompts"],row["size_B"],*[gap[k] for k in
                          ("mean_diff_ms","round_lo_ms","round_hi_ms","db_lo_ms","db_hi_ms")]])
        diffs = [float(gap[f"round{i}_ms"]) for i in range(1,9)]
        sensitivity.append([*config,gap["median_round_pct"],gap["pooled_pct"],max(diffs)/sum(diffs),
                            sum(sorted(diffs)[-2:])/sum(diffs),*diffs])
    write(paper, "table-07-latency.csv", "size_B Full_ms R_ms G_ms Full_minus_R_ms FR_sd FR_lo FR_hi "
          "R_minus_G_ms RG_sd RG_lo RG_hi", clocks)
    write(checks, "round-sensitivity.csv", "size_B prompts median_saved_pct pooled_saved_pct largest_share "
          "top_two_share "+" ".join(f"gap_ms_{i}" for i in range(1,9)), sensitivity)
    write(paper, "table-11-intervals.csv", "prompts size_B R_minus_G_ms round_lo round_hi db_lo db_hi", intervals)

    baselines = frozen["baselines"]
    accuracy = [(k, baselines[k]) for k in ("first","first_executable","vote","lever")]
    accuracy += [(f"Copeland {size}B {MODES[mode]}",frozen["judges"][size][mode]["gold"]["correct"])
                 for size in ("7","14","32") for mode in MODES]
    accuracy.append(("upper_bound", baselines["upper_bound"]))
    write(paper, "table-09-accuracy.csv", "reference correct scorable EX_pct",
          [["delivery_group_vote" if name == "vote" else name, v, len(pools), 100*v/len(pools)] for name,v in accuracy])

    drift = {(r["mode"],r["model"]):r for r in judges["live"]["drift"]}
    rows = []
    for (mode,size), pairs in zip(CONFIGS, read_csv(checks/"full-pairs.csv"), strict=True):
        cell = drift[mode,size]
        assert pairs["size_B"] == size and pairs["prompts"] == MODES[mode]
        assert cell["n_per_contract"] == 2112 and int(pairs["comparisons"]) == 3696
        assert cell["n_full_pairs"] == int(pairs["comparisons"])
        assert cell["full_pair_R"] == int(pairs["R_SQL_differences"])
        assert cell["full_pair_G"] == int(pairs["G_result_differences"])
        rows.append([MODES[mode], size, cell["n_per_contract"],cell["full_R"],cell["full_G"],
                     pairs["comparisons"],pairs["R_SQL_differences"],pairs["G_result_differences"]])
    write(paper, "table-10-drift.csv", "prompts size_B n_per_contract same_round_R same_round_G "
          "n_Full_pairs Full_pair_SQL Full_pair_rows", rows)
    engines = json.loads((results/"a100/plot-data.json").read_bytes())["engines"]
    write(paper,"table-12-previews.csv","workload preview_ms capped_ms eager_ms eager_minus_capped_ms db_lo db_hi",
          [[name,*engines[name]["policies_mean_ms"],*engines[name]["U_minus_S_ms_95"]]
           for name in ("spider_sqlite","spider_pg","spider_duck","bird_pg","bird_duck")])
    print("Exported the original comparisons, all 240 service blocks and 36 paired contrasts.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    export(parser.parse_args().results.resolve())
