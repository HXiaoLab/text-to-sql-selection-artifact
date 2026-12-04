"""Rebuild the Appendix B LEVER controls and Appendix C Table A6 from published tapes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
from shape.table import table_a6

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def rebuild_shape(out):
    stages = [("vote.py", "vote"), ("check_vote.py", "vote"),
              ("scored.py", "scored"), ("support.py", "scored")]
    for script, folder in stages:
        command = [sys.executable, "-B", str(HERE / "shape" / script), "--out", str(out / folder)]
        if script != "support.py":
            command.extend(["--artifact", str(ROOT)])
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    table_a6(out)
    reference = json.loads((HERE / "shape/reference.json").read_text())
    actual = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    if actual != set(reference):
        raise ValueError(f"Result-shape output inventory differs: {actual ^ set(reference)}")
    for name, expected in reference.items():
        if hashlib.sha256((out / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Result-shape audit differs from the archived output: {name}")
    print(f"Table A6: verified {len(reference)} result-shape outputs against the original supplement.", flush=True)


def run(out):
    out.mkdir(exist_ok=True, parents=True)
    if any(out.iterdir()):
        raise ValueError("Choose an empty output directory.")
    print("Rebuilding Appendix C result shapes from the vote and score tapes.", flush=True)
    shape_out = out / "result-shape"
    rebuild_shape(shape_out)
    print("Refitting Appendix B LEVER policies on 19 databases per fold and checking 20 held-out folds.", flush=True)
    env = {**os.environ, "SQL_IDENTITY_OUTPUT": str(out), "SQL_IDENTITY_ARTIFACT": str(ROOT)}
    subprocess.run([sys.executable, "-B", str(HERE / "lever/rebuild.py")], check=True, env=env)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New or empty destination")
    args = parser.parse_args()
    if not __debug__ or sys.version_info < (3, 10):
        parser.error("Use Python 3.10 or newer with assertions enabled.")
    run(args.output.resolve())
