"""Plot the LEVER timing premium for exact SQL from the 5080 question-level report."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np


def draw(report, destination):
    questions = sorted(report["questions"], key=lambda row: row["R_ms"] - row["G_ms"])
    assert len(questions) == report["usable"] == 100
    # Each arm's reported time is already the mean of its two runs on this question.
    delta = np.array([row["R_ms"] - row["G_ms"] for row in questions])
    median, p95 = np.quantile(delta, [.50, .95], method="linear")
    split = np.searchsorted(delta, p95, side="right")
    ranks = np.arange(1, split + 1)
    tail = questions[split:]
    ink, plum, rust = "#29242a", "#674b69", "#964d31"
    grid = "#e2dce0"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.1,
                         "text.color": ink, "axes.labelcolor": ink,
                         "xtick.color": ink, "ytick.color": ink, "pdf.fonttype": 42})
    fig, (body, high) = plt.subplots(1, 2, figsize=(6.9, 2.34),
                                     gridspec_kw={"width_ratios": [1.22, 1]})
    fig.subplots_adjust(left=.096, right=.986, top=.857, bottom=.268, wspace=.285)
    for ax in (body, high):
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color("#8f858e")
        ax.tick_params(axis="x", length=2.5, pad=3)
        ax.tick_params(axis="y", length=0, pad=3)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=grid, lw=.55)

    body.set_title(f"(a) Smallest {split} paired differences", loc="left", weight="bold", fontsize=8.7)
    body.set(xlim=(0, split + 2), ylim=(-23, 57), xticks=[1, 25, 50, 75, split],
             yticks=[-20, 0, 20, 40], xlabel="Question rank by paired difference",
             ylabel="Time difference, R − G (ms)")
    body.axhspan(-5, 5, facecolor="#f2eaf2", zorder=0)
    body.axhline(0, color="#948c94", lw=.65, zorder=1)
    body.scatter(ranks, delta[:split], s=8, color=plum, linewidths=0, zorder=3)
    # These guides give interpolated sample quantiles, not additional observations.
    body.axhline(p95, color=rust, lw=.85, ls=(0, (3, 2)))
    body.text(3, p95 + 1.0, f"95th percentile  {p95:.1f} ms", color=rust,
              fontsize=7.8, ha="left", va="bottom")
    body.annotate(f"Median  {median:.2f} ms", xy=((len(delta) + 1) / 2, median),
                  xytext=(63, -14), ha="left", va="center", color=rust, fontsize=7.8,
                  arrowprops={"arrowstyle": "-", "color": rust, "lw": .8,
                              "shrinkA": 1.5, "shrinkB": 2})
    body.text(split, .1, "±5 ms", va="center", ha="right", color=plum, fontsize=7.3,
              bbox={"facecolor": "#f2eaf2", "edgecolor": "none", "pad": .4})

    high.set_title(f"(b) Largest {len(tail)} differences", loc="left", weight="bold", fontsize=8.7)
    positions = np.arange(len(tail))
    high.set(xlim=(-.55, len(tail) - .45), ylim=(0, 399), yticks=[0, 100, 200, 300],
             xlabel="Question (additional verifier scores)")
    high.set_xticks(positions, [f"Q{row['id']}\n(+{row['R'] - row['G']})" for row in tail],
                    fontsize=7.4)
    high.vlines(positions, 0, delta[split:], color="#b3a1b4", lw=1.55)
    high.scatter(positions, delta[split:], s=17, color=plum, zorder=3, linewidths=0)
    for x, value in zip(positions, delta[split:]):
        high.annotate(f"{value:.1f}", (x, value), xytext=(0, 3), textcoords="offset points",
                      ha="center", va="bottom", fontsize=7.6)
    high.set_ylabel("R − G (ms)", labelpad=2)
    fig.savefig(destination, metadata={"CreationDate": datetime(2026, 12, 1, tzinfo=timezone.utc),
                                       "Title": "Paired request-time differences for exact SQL versus the result"})
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    draw(json.loads(args.report.read_bytes()), args.pdf)
