"""Convert the eight native OmniSQL CSV files to the points field used in Table 1."""

import argparse
import csv
import gzip
import json
import math
import os
from itertools import combinations
from pathlib import Path

from prepare import BIRD


def convert(folder, lists):
    choices = {}
    with (folder / "predictions.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            q, i, j = map(int, (r["qid"], r["i"], r["j"]))
            x = float(r["delta"])
            assert math.isfinite(x) and r["pick"] == ("A" if x >= 0 else "B")
            assert (q, i, j) not in choices
            choices[q, i, j] = i if x >= 0 else j
    assert len(choices) == 42014
    out = {}
    for q, r in lists.items():
        valid = [i for i, g in enumerate(r["groups"]) if g is not None]
        if not valid:
            continue
        out[q] = "".join(
            str(int(choices.pop((q, i, j)) == i) + int(choices.pop((q, j, i)) == i))
            for i, j in combinations(valid, 2)
        )
    assert not choices and len(out) == 1528
    return out


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions.")
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("outputs", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    with gzip.open(BIRD, "rt") as f:
        lists = {r["qid"]: r for r in map(json.loads, f) if r["panel"] == "OmniSQL"}
    args.dest.mkdir(parents=True, exist_ok=True)
    for key in ("g9", "q14", "original", "p14", "q7", "lora", "s33817", "s79343"):
        results = convert(args.outputs / key, lists)
        changed = sum(v != lists[q]["points"][key] for q, v in results.items())
        print(key, len(results), "lists,", changed, "with different points from the archived run")
        with (args.dest / (key + ".json")).open("x") as f:
            json.dump(results, f)
