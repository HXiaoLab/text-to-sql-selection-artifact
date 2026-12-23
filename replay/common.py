"""Common readers, output writers and comparison to the manuscript."""

import csv
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PAPER = ROOT / "paper"
OMNI = ("q7", "lora", "original", "q14", "p14", "g9", "s33817", "s79343")
DPC = ("q7", "q14", "q32", "phi")


def records(path):
    with gzip.open(DATA / path, "rt", encoding="utf-8") as f:
        yield from map(json.loads, f)


def read(path):
    src = DATA / path
    with (gzip.open if src.suffix == ".gz" else open)(src, "rt", newline="", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def write(path, rows):
    rows = list(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=tuple(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def figure(out, name, rows):
    dest = out / "paper" / f"{name}.csv"
    write(dest, rows)
    expected = (PAPER / dest.name).read_text().splitlines()
    actual = dest.read_text().splitlines()
    assert len(actual) == len(expected), (name, len(actual), len(expected))
    for i, (a, b) in enumerate(zip(actual, expected, strict=True)):
        assert a == b, (name, i, a, b)


def table(out, name, rows):
    # Row headings and method names are text. Every numeric cell comes from the replay.
    source = (PAPER / "reported.tex").read_text()
    expected = source.split("% BEGIN " + name + "\n")[1].split("% END " + name)[0].splitlines()
    output = []
    numbers = iter(rows)
    for reference in expected:
        if r"\multicolumn" in reference:
            output.append(reference)
            continue
        cols = reference.split(" & ")
        data = next(numbers)
        head = 3 if name == "preserve" else 1
        assert len(data) == len(cols) - head
        line = " & ".join(cols[:head] + list(map(str, data))) + r" \\"
        assert line == reference, (name, reference, line)
        output.append(line)
    assert next(numbers, None) is None
    dest = out / "paper" / (name + ".tex")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(output) + "\n")
