"""Rebuild the eight-candidate driver example in Figure 1."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle


HERE = Path(__file__).resolve().parent
WIDTH = 238  # PostScript points, or about 3.31 inches.
INK = "#29242a"
GRAY = "#5d5056"
RULE = "#cdbfc2"
PLUM = "#674b69"
LIGHT_PLUM = "#f2eaf2"
RUST = "#964d31"


def save(fig, directory, stem, title):
    fig.savefig(directory / f"{stem}.svg", metadata={"Title": title, "Date": None})
    fig.savefig(directory / f"{stem}.pdf", metadata={
        "Title": title, "CreationDate": datetime(2026, 12, 2, tzinfo=timezone.utc)})
    plt.close(fig)


def contract_example(directory):
    example = json.loads((HERE / "figure-data/driver-points.json").read_text())
    obs = example["observations"]
    released, edited = (obs[key] for key in ("original", "memory_copy"))
    text, numeric = example["sql_predicates"]
    early_votes, majority_votes = obs["weights"]
    assert obs["prefix_sql"] == 1 and majority_votes > early_votes
    assert released["raw_scalar_values"][1] == edited["raw_scalar_values"][1]
    assert obs["foreign_key_violations"] == [0, 0] and obs["integrity"] == ["ok", "ok"]

    height = 150
    fig = plt.figure(figsize=(WIDTH / 72, height / 72))
    ax = fig.add_axes((0, 0, 1, 1), xlim=(0, WIDTH), ylim=(height, 0))
    ax.axis("off")

    def label(x, y, words, size=8.0, **kwargs):
        ax.text(x, y, words, va="center", fontsize=size, **kwargs)

    label(1, 8, "How many drivers have under 150 points?", 9.1, weight="bold")
    label(1, 20, "SQLite stores this points column as text.", color=GRAY)
    for y, alias, predicate, votes in [
        (35, "A", text, f"{early_votes} draws, earliest"),
        (49, "B", numeric, f"{majority_votes} draws"),
    ]:
        label(2, y, alias, weight="bold")
        label(16, y, predicate, 7.9, family="DejaVu Sans Mono")
        label(WIDTH - 2, y, votes, ha="right", color=GRAY)

    ax.add_patch(Rectangle((0, 59), WIDTH, 28, facecolor=LIGHT_PLUM, edgecolor="none"))
    ax.plot([1.2, 1.2], [59, 87], color=PLUM, lw=2)
    count = released["raw_scalar_values"][1]
    label(7, 67.5, "Same answer", weight="bold", color=PLUM)
    label(7, 79.5, f"Return B after one run. At least {majority_votes} of 8 votes support {count}.", size=8.0)
    label(1, 101, "Same SQL", weight="bold", color=RUST)
    label(50, 101, "Also run A to identify the earliest winning text.", size=8.0)
    ax.plot([0, WIDTH], [109, 109], color=RULE, lw=.65)
    ax.plot([WIDTH / 2, WIDTH / 2], [113, 147], color=RULE, lw=.55)
    old_value, new_value = example["copied_value_change"]
    cases = [
        (1, "Released database", released),
        (WIDTH / 2 + 7, f"Copy with ‘{old_value}’ → ‘{new_value}’", edited),
    ]
    for x, heading, case in cases:
        a, b = case["raw_scalar_values"]
        winner = ("A", "B")[case["native_winner"]]
        winning_votes = early_votes + majority_votes if a == b else majority_votes
        label(x, 118, heading, size=8.0, weight="bold")
        label(x, 130.5, f"A returns {a}   ·   {winning_votes} votes for {b}", size=7.7)
        label(x, 143.5, f"Return {winner}", size=8.5, color=RUST, weight="bold")
    save(fig, directory, "result-and-text", "Two delivery contracts on a Spider driver count")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK,
                         "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": GRAY,
                         "pdf.fonttype": 42, "svg.fonttype": "none",
                         "svg.hashsalt": "sql-answer-identity", "hatch.linewidth": .45})
    contract_example(args.output)
