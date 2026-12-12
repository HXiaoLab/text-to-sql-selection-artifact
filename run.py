"""Rebuild the manuscript tables and figure inputs from recorded observations."""
import argparse
import csv
import hashlib
from pathlib import Path
import subprocess
import sys
from time import monotonic

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent


def verify():
    paths = set()
    for line in (ROOT/"SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ",1)
        p = ROOT/name
        if (p.resolve() != p or not p.is_relative_to(ROOT) or name in paths
                or hashlib.sha256(p.read_bytes()).hexdigest() != digest):
            raise ValueError(f"Invalid member or digest for {name}")
        paths.add(name)
    print(f"Verified {len(paths)} input files.", flush=True)


def run(script, *args):
    print(f"Running {script} ...", flush=True)
    subprocess.run([sys.executable, "-B", str(ROOT/script), *map(str,args)], check=True, cwd=ROOT)


def check_tables(out):
    reference = sorted((ROOT/"expected").glob("table-*.csv"))
    assert len(reference) == 12
    for source in reference:
        def read(p):
            with p.open(newline="",encoding="utf-8") as f:
                return list(csv.reader(f))
        expected = read(source)
        observed = read(out/"paper"/source.name)
        if expected[0] != observed[0]:
            raise ValueError(f"Unexpected columns in {source.name}")
        for i,(row,actual) in enumerate(zip(expected, observed, strict=True)):
            for left, right in zip(row, actual, strict=True):
                if left == right:
                    continue
                try:
                    if abs(float(left)-float(right)) < 1e-7:
                        continue
                except ValueError:
                    pass
                raise ValueError(f"Mismatch in {source.name} row {i}: {left!r} vs {right!r}")
    print("Verified all twelve tables against the reference CSV files.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new or empty directory")
    parser.add_argument("--a100-only", action="store_true", help="only replay the A100 records and figure checks")
    args = parser.parse_args()
    if not __debug__ or sys.version_info < (3,11):
        parser.error("Use Python 3.11 or newer with assertions enabled.")
    started = monotonic()
    out = args.output.resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        parser.error("Choose a new or empty output directory.")
    verify()
    (out/"a100").mkdir(parents=True)
    for stage in ("pointwise", "engines", "judges", "quality", "pairwise"):
        run(f"a100/{stage}/replay.py", "--output", out/"a100"/(stage+".json"))
    run("a100/judges/check_paired.py")
    run("a100/judges/paired_replay.py", "--output", out/"a100")
    run("figures/check_data.py", out/"a100")
    if not args.a100_only:
        schedules = out/"schedules"
        run("schedules/vote_replay.py", ROOT, schedules)
        run("schedules/approximate.py", ROOT, ROOT/"schedules/bird-transfer.jsonl.gz",
            ROOT/"schedules/spider-gold.jsonl.gz", schedules)
        run("schedules/independent.py", ROOT, schedules, ROOT/"schedules")
        run("snapshot/review.py","--output",out/"snapshot")
        run("source/flash/inference/check.py")
        run("changes/replay.py", "--output", out/"changes")
        run("paper_tables.py",out)
        for module in ("grade", "copeland", "latency"):
            run(f"workloads/{module}.py", "--results", out, "--output", out/"workloads")
        run("source/omni/check_order.py")
        bounds = out/"boundaries"
        run("source/snapshots/check.py", "--output", bounds)
        run("workloads/orders.py", "--output", bounds)
        for module in ("endpoints", "chronology"):
            run(f"workloads/{module}.py", "--results", out, "--output", bounds)
        evidence = out / "evidence"
        run("workloads/evidence.py", "--results", out, "--output", evidence)
        run("workloads/check_evidence.py", evidence)
        run("workloads/exposure.py", "--output", evidence)
        run("workloads/export.py", out)
        check_tables(out)
    print(f"Completed in {monotonic()-started:.1f} s. Results in {out}.")


if __name__ == "__main__":
    main()
