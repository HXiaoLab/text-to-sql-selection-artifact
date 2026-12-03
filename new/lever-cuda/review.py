"""Verify and replay all registered CUDA service measurements using only the bundled numeric receipts."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from audit import analyze
from scoring import shared
from tables import table

HERE = Path(__file__).resolve().parent


def verify_files():
    manifest = {}
    for line in (HERE / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ", 1)
        if name in manifest:
            raise ValueError(f"duplicate manifest entry {name}")
        manifest[name] = expected
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"file SHA-256 mismatch: {name}")
    return len(manifest)


def replay_plans(folder):
    rows = [json.loads(line) for line in (folder / "services.jsonl").read_text().splitlines()]
    checked = 0
    for pos in range(0, len(rows), 5):
        reference, *services = rows[pos:pos+5]
        slots = reference["header"]
        sql = [s["sql"] for s in slots]
        outputs = [tuple(s["output"]) for s in slots]
        priors = [s["prior"] for s in slots]
        inputs = [s["input"] for s in slots]
        for svc in services:
            slot, paid = shared(sql, outputs, priors, inputs, reference["logp"].__getitem__, svc["arm"])
            if (slot, paid) != (svc["selected"], svc["trace"]):
                raise ValueError(f"paid path or delivery differs on source ID {reference['id']}")
            checked += 1
    return checked


def verify_panel(folder):
    import gzip
    from collections import defaultdict
    old = json.loads((HERE / "source/historical/lever-clock-manifest.json").read_bytes())
    old_ids = {q["id"] for q in old}
    ranking = defaultdict(list)
    with gzip.open(HERE / "source/historical/lever-tokens.jsonl.gz", "rt") as f:
        index = [(q["db"], q["id"]) for line in f if (q := json.loads(line))["id"] not in old_ids]
    for database, qid in index:
        key = f"contract-lever-cuda-v1|{database}|{qid}"
        ranking[database].append((hashlib.sha256(key.encode()).hexdigest(), database, qid))
    anon = {database:i for i,database in enumerate(sorted(ranking))}
    ranked = sorted(item for population in ranking.values() for item in sorted(population)[:4])
    panel = [{"hash":h, "db":anon[d], "id":i} for h,d,i in ranked]
    if panel != json.loads((folder / "panel.json").read_bytes()):
        raise ValueError("panel differs from the preregistered stratified hash selection")
    if len(set(q["id"] for q in panel) & old_ids) != 0:
        raise ValueError("old timing panel overlaps")


def check(expected, actual, key):
    # Python 3.12 changed the last few bits of sum(float). Allow round-off only
    # for non-integer reported statistics, after validating every discrete record.
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            raise ValueError(f"{key}: unexpected object keys")
        for k, v in expected.items():
            check(v, actual[k], f"{key}.{k}")
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            raise ValueError(f"{key}: unexpected list length")
        for i, (a, b) in enumerate(zip(expected, actual)):
            check(a,b,f"{key}[{i}]")
    elif isinstance(expected, float):
        import math
        if not math.isclose(expected, actual, rel_tol=1e-12, abs_tol=1e-9):
            raise ValueError(f"{key}: numerical result mismatch")
    elif expected != actual:
        raise ValueError(f"{key}: exact value mismatch")


def dump(path, result):
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("use Python with assertions enabled")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        parser.error("choose a new or empty output directory")
    manifest_entries = verify_files()
    inputs = HERE / "recorded"
    verify_panel(inputs)
    n = replay_plans(inputs)
    rebuilt = analyze(inputs)
    report = table(inputs, rebuilt)
    check(json.loads((inputs / "summary.json").read_bytes()), rebuilt, "summary")
    check(json.loads((inputs / "report.json").read_bytes()), report, "report")
    dump(out / "summary.json", rebuilt)
    dump(out / "report.json", report)
    receipt = {"manifest_entries":manifest_entries,"question_count":len(rebuilt["questions"]),
               "paid_paths_and_selections_replayed":n,
               "fidelity_checks":rebuilt["counts"]["fidelity_checks"],
               "reference_and_service_score_matches":rebuilt["counts"]["timed_matching_values"],
               "paid_R_minus_G_mean_ms":rebuilt["strata"]["all"]["delta_ms"]["mean"],
               "cluster95_ms":rebuilt["strata"]["all"]["delta_ms"]["cluster95"]}
    dump(out / "review.json", receipt)
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
