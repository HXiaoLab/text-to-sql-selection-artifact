"""Recompute the paper from portable judgments, score prefixes and timing traces."""

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "engine"))
import checks
import fixed
import grade
import live
import mechanisms
import orders
import rules
import exchanges
import paired
import paper
import replay
import scoring
import summaries
from files import lists


def build(destination):
    if not __debug__:
        raise RuntimeError("Assertions required. Omit -O and PYTHONOPTIMIZE.")
    if destination.exists() and any(destination.iterdir()):
        raise SystemExit("Choose a new or empty output folder.")
    root = destination / "ledgers"
    root.mkdir(parents=True)
    panels = lists()
    panel = [q for q in panels["dpc"].values() if q.old]
    replay.audit(panels, root)
    fixed.audit(panel, root / "repeat")
    grade.audit(panels["ops"], root / "grade")
    print("  fixed-order and GradeSQL prefixes verified", flush=True)
    retries = live.audit(panel, root)
    summaries.summarize(root, destination / "tables", retries)
    mechanisms.build(destination, panels)
    print("  service and mechanism diagnostics verified", flush=True)
    orders.build(destination, panels)
    rules.build(destination, panels)
    exchanges.build(destination, panels)
    scoring.build(destination, panels)
    paired.build(destination)
    paper.build(destination)
    checks.facts(destination)


def run(destination):
    start = time.monotonic()
    build(destination)
    checks.compare_to_reference(destination)
    print(f"Recomputed in {time.monotonic() - start:.1f} s at {destination.resolve()}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()
    run(args.output)
