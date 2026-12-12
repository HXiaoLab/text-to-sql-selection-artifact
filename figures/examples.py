"""Draw the two single-column examples with Python 3 and Matplotlib.

Run `python examples.py` from any directory. No database or font downloads
are needed. Each PDF is 240 PostScript points wide with TrueType subsets.
The driver witness is OmniSQL-7B Spider test 1607 (car_racing); the second
example is BIRD question 769 with both prompt orders at 7B.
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
    for x, v, a in [(2, "SQL predicate", "left"),
                    (186, "Draws", "center"), (222, "Count", "center")]:
        label(ax, x, 23, v, 7.95, MID, True, a)
    line(ax, 2, 30, 238, 30)
    for y, candidate, predicate, draws in [(40.5, "A", "Points < 150", 2),
                                 (57, "B", "CAST(Points AS INTEGER) < 150", 6)]:
        dot(ax, 9, y, candidate, INK, r=6.2)
        label(ax, 21, y, predicate, 8.1, mono=True)
        label(ax, 186, y, str(draws), 8.6, INK, False, "center")
        label(ax, 222, y, "4", 8.6, INK, True, "center")
    for x, c, bg, k, header, reason in [
            (2, PLUM, LILAC, "G", "1 execution → B", "Six votes settle the count."),
            (125, RUST, PEACH, "R", "2 executions → A", "A is in position 1.")]:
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
    import json
    from itertools import combinations
    example = json.loads((HERE / 'plot-data.json').read_text())['witness']
    assert example['question'] == 769 and example['groups'] == [0, 0, 0, 3]
    pairs = [''.join(pair) for pair in combinations("ABCD", 2)]
    votes = [''.join('ABCD'[i] for i in pair) for pair in example['votes']]
    assert votes == ['BA', 'AC', 'AA', 'BC', 'BB', 'CC']
    winners = {}
    for mask in range(64):
        allowed = [[v] if (mask >> i) & 1 else [a+a, a+b, b+b]
                   for i, ((a, b), v) in enumerate(zip(pairs, votes))]
        winners[mask] = {max('ABCD', key=''.join(x).count) for x in product(*allowed)}
    def smallest(group):
        good = [k for k, w in winners.items() if w <= set(group)]
        return [k for k in good if k.bit_count() == min(t.bit_count() for t in good)]
    assert smallest('A') == [15] and smallest('ABC') == [20, 36, 48]
    assert all(winners[k] == set('ABC') for k in smallest('ABC'))
    ax = page(111)
    xs = [70+26*i for i in range(6)]
    label(ax, 2, 7, 'Pair', 8.2, INK, True)
    label(ax, 2, 21, 'Points', 8.0, MID)
    for x, pair, v in zip(xs, pairs, votes):
        label(ax, x, 7, pair, 8.2, INK, True, 'center')
        label(ax, x, 21, '2–0' if v[0] == v[1] else '1–1', 7.95, MID, False, 'center')
    line(ax, 2, 29, 238, 29)
    label(ax, 226, 7, 'Calls', 7.6, INK, True, 'center')
    for y, title, k, c, bg in [(41, 'Exact SQL', 15, RUST, PEACH),
                               (62, 'Same rows', 20, PLUM, LILAC),
                               (81, '', 36, PLUM, LILAC),
                               (100, '', 48, PLUM, LILAC)]:
        rect(ax, 2, y-8.4, 236, 16.8, bg, 2)
        label(ax, 5, y, title, 7.7, c, True)
        for i, x in enumerate(xs):
            if k & (1 << i):
                rect(ax, x-8.7, y-6.25, 17.4, 12.5, c, 2)
                label(ax, x, y, pairs[i], 7.9, 'white', True, 'center')
            else:
                line(ax, x-2.5, y, x+2.5, y, '#ab9eaa', .75)
        label(ax, 226, y, str(2*k.bit_count()), 8.6, c, True, 'center')
    save(ax, 'copeland', 'Minimum certificates on BIRD question 769')



if __name__ == "__main__":
    driver()
    copeland()
