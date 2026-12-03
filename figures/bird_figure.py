"""Render Figure 4 from the sealed BIRD purchase-order ledger."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt


HERE = Path(__file__).resolve().parent
WIDTH = 238  # PostScript points, or about 3.31 inches.
INK = "#29242a"
GRAY = "#5d5056"
PLUM = "#674b69"
RUST = "#964d31"


def save(fig, directory, stem, title):
    fig.savefig(directory / f"{stem}.svg", metadata={"Title": title, "Date": None})
    fig.savefig(directory / f"{stem}.pdf", metadata={
        "Title": title, "CreationDate": datetime(2026, 12, 2, tzinfo=timezone.utc)})
    plt.close(fig)


def bird_histograms():
    archived = HERE.parent / "new/bird-purchase-order/evidence/paired.json.gz"
    with gzip.open(archived, "rt") as stream:
        rows = json.load(stream)
    assert len(rows) == len({row["q"] for row in rows}) == 1534
    histograms = {}
    for key in ("materialized", "guarded"):
        counts = Counter()
        for row in rows:
            outcome = row["endpoints"][key]
            if outcome["trigger"]:
                delta = outcome["source_calls"] - outcome["new_calls"]
                assert delta == outcome["delta"] and outcome["exact_delivery_checked"]
                counts[delta] += 1
            else:
                assert outcome["delta"] == 0
        assert min(counts) == -1 and max(counts) == 7
        histograms[key] = counts
    return histograms, len(rows)


def bird_chart(directory):
    histograms, arrivals = bird_histograms()
    fig, ax = plt.subplots(figsize=(WIDTH / 72, 1.68))
    fig.subplots_adjust(left=.085, right=.985, top=.82, bottom=.205)
    positions = range(-1, 8)
    # The fill pattern and left-to-right order distinguish the two series in print.
    series = [
        ("materialized", "Observed", -.20, PLUM, PLUM, None),
        ("guarded", "Guarded", .20, "#fff2ec", RUST, "///"),
    ]
    for key, name, offset, fill, stroke, hatch in series:
        counts = histograms[key]
        xs = [x + offset for x in positions]
        ys = [counts[x] for x in positions]
        ax.bar(xs, ys, width=.33, facecolor=fill, edgecolor=stroke,
               linewidth=.65, hatch=hatch, label=f"{name} ({sum(ys):,}/{arrivals:,})", zorder=2)
        for x, y in zip(xs, ys):
            ax.annotate(str(y), (x, y), xytext=(0, 2), textcoords="offset points",
                        ha="center", va="bottom", fontsize=7.0, color=INK, zorder=3)
    ax.set(xlim=(-1.6, 7.6), ylim=(0, 82))
    ax.set_xticks(positions, ["−1", "0"] + [f"+{x}" for x in range(1, 8)])
    ax.set_yticks([0, 20, 40, 60])
    ax.tick_params(axis="both", length=0, pad=2.8, labelsize=7.5)
    ax.set_xlabel("Verifier calls saved per triggered question", fontsize=8.4, labelpad=4)
    ax.grid(axis="y", color="#e2dce0", lw=.55, zorder=0)
    ax.spines[["left", "top", "right"]].set_visible(False)
    ax.spines["bottom"].set_color(GRAY)
    ax.spines["bottom"].set_linewidth(.7)
    ax.text(0, 1.015, "Questions", fontsize=7.8, transform=ax.transAxes,
            ha="left", va="bottom", color=GRAY)
    fig.legend(loc="upper center", ncol=2, frameon=False, columnspacing=1.0,
               handlelength=1.1, handletextpad=.4, fontsize=7.7, borderaxespad=.15)
    save(fig, directory, "bird-score-order", "Verifier calls saved on triggered BIRD questions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK,
                         "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": GRAY,
                         "pdf.fonttype": 42, "svg.fonttype": "none",
                         "svg.hashsalt": "sql-answer-identity", "hatch.linewidth": .45})
    bird_chart(args.output)
