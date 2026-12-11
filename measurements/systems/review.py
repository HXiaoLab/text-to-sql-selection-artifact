"""Verify the WAN service, voting schedules and approximate-stopping records."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ARTIFACT = HERE.parent.parent


def run(script, *args):
    subprocess.run([sys.executable, "-B", str(HERE / script), *map(str, args)], check=True)


def extract(path, dest):
    with ZipFile(path) as archive:
        archive.extractall(dest)


def rebuild(output, scratch):
    wan = output / "wan"
    schedules = output / "schedules"
    for path in (wan, schedules):
        path.mkdir()
    visits = HERE / "wan/visits.zip"
    extract(visits, scratch / "wan")
    extract(HERE / "wan/instrumented.zip", scratch / "instrumented")
    run("wan/rounds.py", scratch / "wan/records", scratch / "wan/reference", wan / "pooled.json")
    run("wan/database_intervals.py", visits, wan / "cluster")
    run("wan/decompose.py", visits, scratch / "instrumented/records", wan / "component")
    scoring = HERE / "schedules"
    run("schedules/vote_replay.py", ARTIFACT, schedules)
    run("schedules/approximate.py", ARTIFACT, scoring / "bird-transfer.jsonl.gz",
        scoring / "spider-gold.jsonl.gz", schedules)
    run("schedules/independent.py", ARTIFACT, schedules, scoring)
    digests = {}
    for name in ("vote-questions.csv.gz", "approx-questions.csv.gz"):
        with gzip.open(schedules / name, "rb") as record:
            digests[name] = hashlib.sha256(record.read()).hexdigest()
    (schedules / "decision-digests.json").write_text(json.dumps(digests, indent=2, sort_keys=True) + "\n")


def compare(observed, expected, location):
    if isinstance(expected, dict):
        if observed.keys() != expected.keys():
            raise ValueError(f"Different fields in {location}")
        for k in expected:
            compare(observed[k], expected[k], f"{location}/{k}")
    elif isinstance(expected, list):
        if len(observed) != len(expected):
            raise ValueError(f"Different length in {location}")
        for i, (left, right) in enumerate(zip(observed, expected)):
            compare(left, right, f"{location}/{i}")
    elif observed != expected:
        try:
            if math.isclose(float(observed), float(expected), rel_tol=1e-12, abs_tol=1e-9):
                return
        except (TypeError, ValueError):
            pass
        raise ValueError(f"{location}: observed {observed!r}, archived {expected!r}")


def verify(output):
    checked = []
    with ZipFile(HERE / "expected.zip") as baseline:
        for name in sorted(baseline.namelist()):
            path = output / name
            if name.endswith(".csv"):
                with path.open(newline="") as data:
                    observed = list(csv.DictReader(data))
                expected = list(csv.DictReader(io.StringIO(baseline.read(name).decode())))
            else:
                observed = json.loads(path.read_bytes())
                expected = json.loads(baseline.read(name))
                if name == "wan/pooled.json":
                    # This identifier hashes the public, field-projected version record.
                    reference = observed.pop("reference")
                    assert reference["panel_requests"] == 100 and reference["databases"] == 19
                    assert reference["remote_version_overrides"] == 2
            compare(observed, expected, name)
            checked.append(name)
    (output / "verification.json").write_text(json.dumps({"matched_outputs": checked}, indent=2) + "\n")
    print(f"Verified {len(checked)} derived tables and reports. Output: {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new or empty directory")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Use the standard Python interpreter with assertions enabled.")
    output = args.output.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error("--output must be a new or empty directory")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        rebuild(output, Path(temporary))
    verify(output)


if __name__ == "__main__":
    main()
