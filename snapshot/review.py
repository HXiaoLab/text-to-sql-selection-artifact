"""Independently summarize and verify the frozen 12-pair result-extension records."""
import argparse
import json
from pathlib import Path

from check import quantify
from freeze import save


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).resolve().parent
    observed = quantify(source)
    saved = json.loads((source / "summary.json").read_bytes())
    if observed != saved:
        raise ValueError("Independent reconstruction differs from the archived snapshot summary")
    save(out / "summary.json", observed)
