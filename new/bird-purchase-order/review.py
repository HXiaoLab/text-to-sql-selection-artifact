"""Replay both frozen purchase orders and check each arrival with a two-group interval test."""
import argparse
import contextlib
import gzip
import json
from pathlib import Path

import assemble
import judge

HERE = Path(__file__).resolve().parent


def review(output):
    evidence = HERE / "evidence"
    assemble.replay(evidence, output)
    if (output / "summary.json").read_bytes() != (evidence / "summary.json").read_bytes():
        raise ValueError("Regenerated BIRD summary differs from the sealed experiment.")

    if (output / "paired.json").read_bytes() != gzip.decompress((evidence / "paired.json.gz").read_bytes()):
        raise ValueError("Regenerated paired decisions differ from the sealed experiment.")

    ledger = judge.load_ledger(evidence)
    pairs = {row["q"]: row for row in json.loads((output / "paired.json").read_bytes())}
    with (output / "independent.jsonl").open("w", encoding="utf-8") as stream:
        with contextlib.redirect_stdout(stream):
            judge.review(ledger, pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    review(parser.parse_args().output)
