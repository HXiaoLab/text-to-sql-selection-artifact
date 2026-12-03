"""Replay every promotion against the two original BIRD scoring endpoints."""
import argparse
from pathlib import Path

import replay


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    replay.run(output)
    reference = Path(__file__).resolve().parent / "numbers"
    for name in ("arrivals.jsonl", "summary.json"):
        if (output / name).read_bytes() != (reference / name).read_bytes():
            raise ValueError(f"Position-control reconstruction differs in {name}")
    print("Both BIRD outputs match the sealed numerical records.")
