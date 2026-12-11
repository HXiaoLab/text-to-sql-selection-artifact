"""Draw the two single-column examples with Python 3 and Matplotlib.

Run `python examples.py` from any directory. No database or font downloads
are needed. Each PDF is 240 PostScript points wide with TrueType subsets.
The driver witness is OmniSQL-7B Spider test 1607 (car_racing); the second
example is a constructed, one-direction-per-pair Copeland tournament.
"""
from pathlib import Path
from itertools import product
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

HERE = Path(__file__).resolve().parent
W = 240
PLUM, RUST = "#713B62", "#AF4C23"
INK, MID, HAIR = "#2C2530", "#615762", "#D8CFD4"
LILAC, PEACH = "#F3ECF2", "#FBEFE7"
plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42,
                     "pdf.use14corefonts": False, "text.usetex": False})


def page(h):
    fig = plt.figure(figsize=(W / 72, h / 72))
    ax = fig.add_axes((0, 0, 1, 1), xlim=(0, W), ylim=(h, 0))
    ax.axis("off")
    return ax


def label(ax, x, y, value, size=8.2, color=INK, bold=False, align="left", mono=False):
    ax.text(x, y, value, size=size, color=color, ha=align, va="center",
            fontweight="bold" if bold else "normal",
            family="DejaVu Sans Mono" if mono else "DejaVu Sans", zorder=5)


def line(ax, x1, y1, x2, y2, c=HAIR, lw=.6):
    ax.plot([x1, x2], [y1, y2], lw=lw, color=c, solid_capstyle="round", zorder=1)


def rect(ax, x, y, w, h, c, radius=0):
    if radius:
        p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={radius}",
                           facecolor=c, linewidth=0)
    else:
        p = Rectangle((x, y), w, h, facecolor=c, linewidth=0)
    ax.add_patch(p)


def dot(ax, x, y, text, c, square=False, r=6.55):
    if square:
        rect(ax, x-r, y-r, 2*r, 2*r, c, 1.7)
    else:
        ax.add_patch(Circle((x, y), r, facecolor=c, edgecolor="none", zorder=3))
    label(ax, x, y-.15, text, 8.1, "white", True, "center")


def save(ax, name, title):
    # Catch labels that have drifted outside the canvas after an edit.
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for t in ax.texts:
        bbox = t.get_window_extent(renderer)
        assert bbox.xmin >= -.5 and bbox.xmax <= fig.bbox.width+.5, t.get_text()
        assert bbox.ymin >= -.5 and bbox.ymax <= fig.bbox.height+.5, t.get_text()
    fig.savefig(HERE / (name+".pdf"), metadata={"Title": title, "CreationDate": None})
    plt.close(fig)


def driver():
    ax = page(119)
    label(ax, 2, 7, "How many drivers have fewer than 150 points?", 8.55, INK, True)
    for x, v, a in [(2, "Predicate on a text column", "left"),
                    (186, "Draws", "center"), (222, "Count", "center")]:
        label(ax, x, 23, v, 7.95, MID, True, a)
    line(ax, 2, 30, 238, 30)
    for y, key, query, draws in [(40.5, "A", "Points < 150", 2),
                                 (57, "B", "CAST(Points AS INTEGER) < 150", 6)]:
        dot(ax, 9, y, key, INK, r=6.2)
        label(ax, 21, y, query, 8.1, mono=True)
        label(ax, 186, y, str(draws), 8.6, INK, False, "center")
        label(ax, 222, y, "4", 8.6, INK, True, "center")
    for x, c, bg, k, header, reason in [
            (2, PLUM, LILAC, "G", "1 read  ·  return B", "Six votes settle the count."),
            (125, RUST, PEACH, "R", "2 reads  ·  return A", "A is first in source order.")]:
        rect(ax, x, 69, 113, 32, bg, 3)
        dot(ax, x+11, 79, k, c, r=6.2)
        label(ax, x+22, 79, header, 8.1, c, True)
        label(ax, x+5, 93, reason, 7.85)
    label(ax, 2, 111.5, "After the edit", 8.0, MID)
    label(ax, 67, 111.5, "146 → 99", 8.0, INK, True)
    label(ax, 129, 111.5, "A counts 3", 8.0, RUST, True)
    label(ax, 189, 111.5, "B counts 4", 8.0, PLUM, True)
    save(ax, "driver", "Spider driver count with two delivery contracts")


def copeland():
    # C is earliest in source order, so a three-way tie leaves C as champion.
    matches = [("A", "C"), ("B", "C"), ("A", "B")]
    for n, expected in enumerate(["ABC", "ABC", "AB", "A"]):
        possible = set()
        for rest in product(*matches[n:]):
            wins = [m[0] for m in matches[:n]] + list(rest)
            possible.add(max("CAB", key=wins.count))
        assert possible == set(expected)
    ax = page(112)
    for x, t, a in [(3, "Match", "left"), (117, "Possible winners", "center"),
                    (202, "First stop", "center")]:
        label(ax, x, 7, t, 8.35, INK, True, a)
    line(ax, 2, 15, 238, 15)
    centers = [26.5, 46.5, 66.5, 86.5]
    for y, color, back, title in [(66.5, PLUM, LILAC, "G   Same rows"),
                                  (86.5, RUST, PEACH, "R   Exact SQL")]:
        rect(ax, 2, y-9, 236, 18, back, 2)
        label(ax, 169, y, title, 8.0, color, True)
    for y, t in zip(centers, ["Start", "A beats C", "B beats C", "A beats B"]):
        label(ax, 4, y, t, 8.25)
    for x, k, last, c in [(93, "A", 3, PLUM), (117, "B", 2, PLUM), (141, "C", 1, MID)]:
        line(ax, x, centers[0], x, centers[last], c, 1)
        for i, y in enumerate(centers):
            if i <= last:
                dot(ax, x, y, k, c, k=="C", 6.25)
            else:
                line(ax, x-3, y, x+3, y, "#A2969F", .8)
    label(ax, 120, 105, "A and B return the same rows. C wins a three-way tie.",
          8.05, MID, False, "center")
    save(ax, "copeland", "Possible champions after each Copeland comparison")


if __name__ == "__main__":
    driver()
    copeland()
