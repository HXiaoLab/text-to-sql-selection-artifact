"""Optional provenance utility. Project numerical observations from the three original lane directories."""
import argparse
import csv
import gzip
import io
import json
from pathlib import Path


def records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def save(out, name, columns, rows):
    with (out / (name + ".csv.gz")).open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="ascii", newline="") as text:
                writer = csv.writer(text, lineterminator="\n")
                writer.writerow(columns.split())
                writer.writerows(rows)


def labels(values):
    return {key: i + 1 for i, key in enumerate(sorted(set(values)))}


def project_vote(folder, out):
    rows = []
    for size in (7, 14, 32):
        paths = records(folder / f"paths{size}.jsonl.gz")
        observed = records(folder / f"observed{size}.jsonl.gz")
        clusters = labels(p["db"] for p in paths)
        for q, (p, o) in enumerate(zip(paths, observed, strict=True), 1):
            assert (p["db"], p["id"]) == (o["db"], o["id"])
            lexical = p["lex"]
            units = o["u"]
            safe = (not o["clock"] and not o["unordered_limit"] and all(u["safe"] for u in units)
                    and len({(u["lexical"], u["form"]) for u in units}) == len({u["form"] for u in units}))
            weak, min_g, min_r = lexical["cold"]["min"]
            stops = lexical["cold"]["plans"]["freq"]["stops"]
            base = [size, q, clusters[p["db"]], p["access_lex"], min(2, stops["g"][2]), int(o["author_match"]),
                    min(weak, min_r) if safe else 1, min_g, min_r]
            for cache in ("cold", "first", "hot"):
                costs = lexical[cache]
                for plan in ("first", "freq"):
                    g, r = (costs["plans"][plan]["stops"][k] for k in ("g", "r"))
                    rows.append(base + [cache, plan, costs["build"], g[0], r[0], g[3][3], g[3][1]])
    save(out, "vote", "size question cluster entry earlier author_match g_lower g_shortest r_shortest cache plan build_x g_x r_x g_same_answer g_same_text", rows)


def project_verifier(folder, out):
    paths = records(folder / "decisions.jsonl.gz")
    lexical = {(r["source"], r["db"], r["qid"]): r for r in records(folder / "lexical.jsonl.gz")}
    clusters = labels((r["source"], r["db"]) for r in paths)
    questions = {}
    rows = []
    for i, p in enumerate(paths, 1):
        key = p["source"], p["db"], p["qid"]
        questions[key] = i
        base = [key[0], i, clusters[key[:2]]]
        for cache in ("cold", "first", "all"):
            for plan in ("source", "mass"):
                g, r = (p["plans"][f"{cache}/classic/{plan}/{k}"] for k in ("G", "R"))
                rows.append(base + ["literal", cache, plan, g[1], r[1], g[2], r[2], int(g[3] == r[3])])
        for plan in ("source", "mass"):
            g, r = (lexical[key]["plans"][f"{k}/{plan}"] for k in ("G", "R"))
            rows.append(base + ["lexical", "cold", plan, g[1], r[1], g[2], r[2], ""])
    save(out, "flash", "panel question cluster key cache plan g_x r_x g_v r_v same_path", rows)

    groups = []
    tape = records(folder / "tape.jsonl.gz")
    bounds = records(folder / "subsets.jsonl.gz")
    for t, b in zip(tape, bounds, strict=True):
        key = t["source"], t["db"], t["qid"]
        assert key == (b["source"], b["db"], b["qid"])
        if b["status"] != "width-cap":
            assert b["G"] == b["R"] and b["unruled_G"] == b["unruled_R"]
        status = "width" if b["status"] == "width-cap" else "unresolved" if b["unruled_R"] else "solved"
        group_rows = [[g["slot"], len(g["slots"]), g["p_yes"]] for g in t["groups"]]
        for slot, mass, probability in group_rows or [[-1, 0, None]]:
            groups.append([key[0], questions[key], clusters[key[:2]], status, slot, mass, probability])
    save(out, "flash_groups", "panel question cluster frontier first_slot mass p_yes", groups)

    clock = []
    for p in records(folder / "clock.jsonl"):
        db = ("qwen", p["db"])
        clock.append([questions[db + (p["qid"],)], clusters[db], p["kind"], p["goal"], p["order"],
                      len(p["x"]), len(p["v"]), p["ms"]])
    save(out, "flash_clock", "question cluster kind target plan x v ms", clock)

    decisions = records(folder / "lever-decisions.jsonl.gz")
    shared = records(folder / "lever-shared.jsonl.gz")
    # Published LEVER score bootstrap traverses clusters in order of first occurrence.
    clusters = {db: i + 1 for i, db in enumerate(dict.fromkeys(r["db"] for r in decisions))}
    questions, rows = {}, []
    for i, (p, s) in enumerate(zip(decisions, shared, strict=True), 1):
        assert (p["id"], p["db"]) == (s["id"], s["db"])
        questions[p["id"]] = i
        base = [i, clusters[p["db"]], p["n"]]
        for plan, arms in p["plans"].items():
            rows.append(base + ["slot", plan, arms["G"][0], arms["R"][0]])
        for mode_plan, arms in s["plans"].items():
            mode, plan = mode_plan.split("/")
            rows.append(base + [mode, plan, len(arms["G"][1]), len(arms["R"][1])])
    save(out, "lever", "question cluster slots score_key plan g_v r_v", rows)

    clock, baseline = [], {}
    for p in records(folder / "lever-clock.jsonl"):
        i, db = questions[p["id"]], clusters[p["db"]]
        if p["type"] == "exhaustive":
            clock.append([i, db, "reference", p["distinct"], p["ms"], 1, ""])
            continue
        base = baseline.setdefault(i, p["scored_slots"])
        clock.append([i, db, p["goal"], p["V"], p["ms"], int(p["same_sql"]), int(base == p["scored_slots"])])
    save(out, "lever_clock", "question cluster service v ms same_sql same_as_first_path", clock)


def project_external(folder, out):
    measured = records(folder / "measurements.jsonl.gz")
    lexical = {(r["panel"], r["id"]): r for r in records(folder / "lex-paths.jsonl.gz")}
    strict = {r["id"]: r for r in json.loads((folder / "access-strict-paths.json").read_text())}
    source = lambda p: "TableQA" if p.startswith("TableQA") else p
    questions = labels((source(r["panel"]), r["id"]) for r in measured)
    clusters = labels((source(r["panel"]), r["family"]) for r in measured)
    # Keep the actual draw order so a reader can reconstruct original multiplicities and ties.
    draw_rows = []
    for row in records(folder / "access.jsonl.gz"):
        if row["panel"] != "TableQA-8":
            continue
        qid = questions[("TableQA", row["id"])]
        cluster = clusters[("TableQA", row["family"])]
        eligible = {i for i, (status, width) in enumerate(zip(row["status"], row["width"], strict=True))
                    if status == "ok" and width > 0}
        assert eligible == set(strict[row["id"]]["eligible_texts"])
        for pos, text in enumerate(row["slots"]):
            draw_rows.append([qid, cluster, pos, text, int(row["status"][text] == "ok"), row["width"][text]])
    save(out, "tableqa8_draws", "question cluster draw literal success width", draw_rows)

    costs, clocks = [], []
    for p in measured:
        panel, key = p["panel"], p["id"]
        base = [panel, questions[(source(panel), key)], clusters[(source(panel), p["family"])]]
        win = p["representative"]
        native_ok = int(win >= 0 and p["width"][win] > 0)
        checked = strict.get(key) if panel == "TableQA-8" else None
        strict_ok = int(checked["corrected"] >= 0) if checked else ""
        info = [int(p["first_vs_frequency"]), native_ok, strict_ok]
        for cache in ("cold", "first", "all"):
            for plan in ("source", "freq"):
                counts = p["counts"]
                gx, rx = (len(counts[f"{cache}-{t}-{plan}"][1]) for t in ("G", "R"))
                costs.append(base + info + ["literal", "native", cache, plan, gx, rx])
                if checked:
                    for mode, name in (("same-attempt", "strict_attempt"), ("free-blank", "strict_free_blanks")):
                        pair = checked["modes"][mode][f"{cache}-{plan}"]
                        costs.append(base + info + ["literal", name, cache, plan, pair["G"]["X"], pair["R"]["X"]])
                for mode, schedules in lexical[(panel, key)]["modes"].items():
                    if mode != "native" and not checked:
                        continue
                    pair = schedules[f"{cache}-{plan}"]
                    costs.append(base + info + ["lexical", mode, cache, plan, pair["G"][0], pair["R"][0]])
            for target in ("G", "R"):
                order, observations = p["clock"][f"{cache}-{target}"]
                assert len(order) == len(observations) == 10 and order[:8].count("f") == 4
                assert order[-1] == order[-2]
                for method, (_, selected, purchased) in zip(order, observations, strict=True):
                    reference = p["counts"][f"{cache}-{target}-" + ("freq" if method == "f" else "source")]
                    assert selected == reference[0] and purchased == len(reference[1])
                clocks.append(base + [cache, target, order] + [r[0] for r in observations])
    save(out, "external", "panel question cluster orders_differ native_valid strict_valid key endpoint cache plan g_x r_x", costs)
    save(out, "external_clock", "panel question cluster cache target order " + " ".join(f"ms{j}" for j in range(1,11)), clocks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("vote", "verifier_results", "external", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    project_vote(args.vote, args.output)
    project_verifier(args.verifier_results, args.output)
    project_external(args.external, args.output)
