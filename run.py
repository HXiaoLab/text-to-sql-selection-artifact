"""Replay the measurements for Same Rows, Different SQL: Execution Agreement in LLM-Based Text-to-SQL Selection."""

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def verify():
    files = 0
    for row in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = row.split("  ", 1)
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Missing or changed file: {name}")
        files += 1
    if not files:
        raise SystemExit("Empty checksum manifest")
    print(f"Checked {files} release files.", flush=True)


def main():
    if not __debug__:
        raise SystemExit("Replay needs assertions. Run Python without -O or PYTHONOPTIMIZE.")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--output",
        type=Path,
        default=Path("results"),
        help="New or empty directory for rebuilt tables and data",
    )
    p.add_argument(
        "--check-only",
        action="store_true",
        help="Check the distribution without running the replay",
    )
    args = p.parse_args()
    verify()
    if args.check_only:
        return
    for key in (
        "OPENBLAS_NUM_THREADS",
        "OMP_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "MKL_NUM_THREADS",
    ):
        os.environ[key] = "1"
    from replay import enumerate_stops, reuse, selection, timing

    out = args.output
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        p.error(f"Choose an empty directory with --output. Existing files in {out} will be kept.")
    out.mkdir(exist_ok=True, parents=True)
    print("1/5 Checking database copies and the stopping conditions...", flush=True)
    subprocess.run([sys.executable, "-B", str(ROOT / "replay/test_copies.py")], check=True)
    n = enumerate_stops.check()
    assert n == 238746
    print(f"Checked {n:,} small states against exhaustive completion.", flush=True)
    print("2/5 Replaying candidate selection, scores and call counts...", flush=True)
    state = selection.replay(out)
    print("3/5 Reconstructing paired times from the recorded requests...", flush=True)
    timing.replay(out)
    print("4/5 Comparing the selected statements on the database copies...", flush=True)
    reuse.replay(out, state)
    print("5/5 Checking the 102 questions with one result in Section 6.3...", flush=True)
    report = subprocess.run(
        [sys.executable, "-B", str(ROOT / "baselines.py"), str(ROOT)],
        check=True,
        stdout=subprocess.PIPE,
    )
    (out / "baselines.txt").write_bytes(report.stdout)
    print(f"Section 6.3 counts agree. See {out / 'baselines.txt'}.")
    print(f"PASS. Both tables and the reported figure data agree. Results in {out}.")


if __name__ == "__main__":
    main()
