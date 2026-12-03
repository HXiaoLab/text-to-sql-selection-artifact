"""Rebuild the scheduling comparisons directly from public execution and score ledgers."""
import argparse
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ARTIFACT = HERE.parents[1]


def read(path):
    return json.loads(path.read_bytes())


def run_script(script, *args, output=None, env=None):
    command = [sys.executable, str(script), *map(str, args)]
    if output is None:
        subprocess.run(command, env=env, check=True)
    else:
        with output.open("w", encoding="utf-8") as stream:
            subprocess.run(command, env=env, stdout=stream, check=True)


def csv_table(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def check_reference_outputs(root):
    references = read(HERE / "reference-digests.json")
    for name, expected in references.items():
        path = root / name
        data = gzip.decompress(path.read_bytes()) if name.endswith(".gz") else path.read_bytes()
        if name.endswith(".json"):
            # Compare numerical content independently of JSON key insertion order.
            data = json.dumps(json.loads(data), sort_keys=True, separators=(",", ":")).encode()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Rebuilt result differs from the public reference: {name}")


def write_tables(out):
    votes = read(out / "voting" / "summary.json")
    table6 = []
    for panel in ("Spider", "BIRD"):
        data = votes[panel]
        bills = data["expanded"]["leave_db_out"]
        table6.append(dict(panel=panel, unit="SQL executions", requests=2*data["n"],
                           baseline=sum(data["costs"]["frequency"].values()),
                           shared=bills["shared_pair"], separate=bills["separate_pair"]))
    lever = read(out / "lever" / "results.json")
    bills = lever["fold_totals"]["equal_mix_calls"]
    table6.append(dict(panel="LEVER", unit="verifier scores", requests=2*lever["arrivals"],
                       baseline=bills["prior"], shared=bills["common"], separate=bills["specialists"]))
    csv_table(out / "table6.csv", table6)
    # Price a caller mix from its two realized endpoint bills per policy.
    prior = lever["totals"]["prior"]
    challenger = lever["totals"]["G-challenger"]
    saved_g = prior["G"] - challenger["G"]
    extra_r = challenger["R"] - prior["R"]
    if saved_g > 0 and extra_r > 0:
        fraction = extra_r / (saved_g + extra_r)
        (out / "lever-caller-mix.json").write_text(json.dumps(dict(
            questions=lever["arrivals"], prior=prior, challenger=challenger,
            fewer_G_scores=saved_g, extra_R_scores=extra_r,
            equal_cost_fraction_of_G_requests=fraction), indent=2) + "\n")

    primary = {row["endpoint"]: row for row in read(out / "adaptive" / "summary.json")
               if row["panel"] == "bird"}
    calibrated = read(out / "adaptive" / "calibration.json")["sensitivity"]
    table7 = []
    for prior, rows in [("Spider", primary), ("BIRD", calibrated)]:
        for endpoint in ("materialized", "guarded", "text"):
            bills = rows[endpoint]["calls"]
            table7.append(dict(prior=prior, delivery=endpoint,
                               scored=primary[endpoint]["scored"], fixed=bills["static"],
                               adaptive=bills["adaptive"], singleton_first=bills["singleton"]))
    dependence = read(out / "dependence" / "summary.json")
    for endpoint in ("materialized", "guarded", "text"):
        bills = dependence["endpoints"][endpoint]["calls"]
        previous = calibrated[endpoint]["calls"]
        assert (bills["independent_fixed"], bills["independent_adaptive"], bills["singleton"]) == (
            previous["static"], previous["adaptive"], previous["singleton"])
        table7.append(dict(prior="BIRD joint, matched marginals", delivery=endpoint,
                           scored=primary[endpoint]["scored"], fixed=bills["dependent_fixed"],
                           adaptive=bills["dependent_adaptive"], singleton_first=bills["singleton"]))
    csv_table(out / "table7.csv", table7)
    singleton = read(out / "singleton" / "summary.json")
    keys = ("arrivals", "triggers", "source_calls_on_triggers", "new_calls_on_triggers",
            "gross_saved", "gross_added", "net_calls", "net_per_100")
    csv_table(out / "bird-singleton.csv", [dict(delivery=key, **{k: vals[k] for k in keys})
              for key, vals in singleton["endpoints"].items()])


def run(out):
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "SQL_IDENTITY_ARTIFACT": str(ARTIFACT)}
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Choose an empty output directory")

    for name in ("voting", "lever", "adaptive", "singleton"):
        (out / name).mkdir()
    v = out / "voting"
    print("Scheduling: replay voting purchases and independently check held-database folds", flush=True)
    run_script(HERE / "voting/replay.py", "--out", v, env=env)
    run_script(HERE / "voting/check.py", "--out", v, output=v/"independent-check.txt", env=env)
    lv = out / "lever"
    print("Scheduling: rebuild LEVER scores for six rules and check each delivered slot", flush=True)
    lever_env = {**env, "SQL_IDENTITY_OUTPUT": str(lv)}
    for script in ("replay", "check", "resample"):
        run_script(HERE / f"lever/{script}.py", output=lv/f"{script}-log.txt", env=lever_env)
    a = out / "adaptive"
    new = ARTIFACT / "new"
    print("Scheduling: compare actual within-request score paths and replay BIRD singleton-first", flush=True)
    run_script(HERE / "adaptive/replay.py", new, a, env=env)
    run_script(HERE / "adaptive/summarize.py", a, env=env)
    run_script(HERE / "adaptive/export_priors.py", new, a / "fitted-probabilities.csv", env=env)
    run_script(HERE / "adaptive/calibration.py", new, a, env=env)
    run_script(HERE / "adaptive/exhaustive_check.py", "--planner", HERE / "adaptive/planner.py",
               output=a/"verified.json", env=env)
    for script, target in (("check_replay", "replay_verified"), ("check_calibration", "calibration_verified")):
        run_script(HERE / f"adaptive/{script}.py", new, a, output=a/f"{target}.json", env=env)
    run_script(new / "bird-purchase-order/review.py", "--output", out / "singleton", env=env)
    print("Scheduling: fit the matched-marginal joint prior and check its empirical score paths", flush=True)
    for script in ("replay", "verify"):
        run_script(HERE / f"dependence/{script}.py", "--artifact", ARTIFACT, "--output", out / "dependence", env=env)
    write_tables(out)
    check_reference_outputs(out)
    print(f"Verified both scheduling tables and BIRD singleton-first. See {out}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output.resolve())
