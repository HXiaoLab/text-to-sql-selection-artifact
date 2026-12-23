# Typography, colors and export settings adapted from TingxiYu/academic-figure-skill
# at 1df9940dd01ac939f072b12fe28d6353b79b90f9 (Apache-2.0).
# Original transformations and paired layouts by He Xiao.

import matplotlib as mpl

mpl.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans"],
        "font.size": 8,
        "axes.titlesize": 8,
        "axes.labelsize": 8,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 8,
        "figure.titlesize": 9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 0.6,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "legend.frameon": False,
    }
)

# Color palette
CATEGORICAL = ["#2166AC", "#B2182B", "#1B7837", "#F1A340", "#762A83", "#666666"]
CATEGORICAL_EXTENDED = [
    "#2166AC",
    "#B2182B",
    "#1B7837",
    "#F1A340",
    "#762A83",
    "#666666",
    "#4393C3",
    "#D6604D",
    "#5AAE61",
    "#B35806",
    "#9970AB",
    "#999999",
]
DIVERGING = ["#2166AC", "#F7F7F7", "#B2182B"]
SEQUENTIAL = ["#F7FBFF", "#6BAED6", "#08306B"]
ACCENT_RED = "#B2182B"
GREY = "#999999"
BLACK = "#222222"

# Export settings
mpl.rcParams.update(
    {
        "pdf.fonttype": 42,  # TrueType font embedding
        "svg.fonttype": "none",  # editable text in SVG
        "savefig.bbox": "tight",  # trim whitespace
        "savefig.dpi": 300,
    }
)


def save_cns_figure(fig, filename):
    """Save a vector PDF and a 300 dpi PNG preview."""
    fig.savefig(f"{filename}.pdf", bbox_inches="tight", dpi=300)
    fig.savefig(f"{filename}.png", bbox_inches="tight", dpi=300)


import argparse
import csv
import os
from pathlib import Path

mpl.use("Agg")
from matplotlib.pyplot import close, figure

os.environ["SOURCE_DATE_EPOCH"] = "1796083200"
# Portable fallbacks preserve the order of the three preferred fonts.
mpl.rcParams["font.sans-serif"] += list(mpl.rcParamsDefault["font.sans-serif"])
mpl.rcParams["savefig.pad_inches"] = 0.005
mpl.rcParams["svg.hashsalt"] = "selection-orders-v1"

# Use the same type, color and weight in every panel.
BLUE, _, RED = DIVERGING
MM_PER_INCH = 25.4
fig_width_mm = 183

from matplotlib.patches import (
    FancyArrowPatch,
    FancyBboxPatch,
    Rectangle,
)

WIDE = 183 / MM_PER_INCH * 72
# Printed widths of one column and of the full text block.
COLUMN, PAGE = 240, 506
INK, EDGE, PALE = "#222A33", "#A0ACB8", "#EDF2F7"
LIGHT, PINK, MID = "#E6F0FA", "#FBEAEB", "#4B5968"

# Blue and red denote the two stops. A separate palette identifies requests.
# “Open” includes all-distinct lists and simultaneous stops. “Later” contributes
# only the nonzero gap on mixed lists after at least one comparison.
CLASSES = {
    "unanimous": ("Unanimous", "#DCE1E6", "#74818F"),
    "initial": ("Mixed at start", "#08776B", "#075F56"),
    "open": ("Still open", "#D6C5E9", "#714C91"),
    "later": ("Mixed later", "#F2AD49", "#965209"),
}
assert len({BLUE, RED, *(c[1] for c in CLASSES.values())}) == len(CLASSES) + 2
MONO = ["Menlo", "DejaVu Sans Mono", "monospace"]
RATIO_TICKS = (0.75, 1, 1.5, 2, 3, 3.5)
mpl.rcParams["hatch.linewidth"] = 0.42


class Diagram:
    """A drawing with coordinates and type in points."""

    def __init__(self, height, width=WIDE):
        self.width = width
        self.fig = figure(figsize=(width / 72, height / 72), dpi=300)
        self.ax = self.fig.add_axes((0, 0, 1, 1))
        self.ax.set(xlim=(0, width), ylim=(height, 0))
        self.ax.set_axis_off()

    def text(self, x, y, s, size=8.5, bold=False, color=INK, align="center"):
        return self.ax.text(
            x,
            y,
            s,
            fontsize=size,
            ha=align,
            va="center",
            weight="bold" if bold else "normal",
            color=color,
            zorder=6,
        )

    def rect(self, x, y, w, h, fc="white", ec="none", radius=0, lw=0.65, z=1):
        args = {"facecolor": fc, "edgecolor": ec, "linewidth": lw, "zorder": z}
        if radius:
            box = FancyBboxPatch(
                (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={radius}", **args
            )
        else:
            box = Rectangle((x, y), w, h, **args)
        self.ax.add_patch(box)
        return box

    def path(self, points, color=MID, width=0.85, style="-"):
        self.ax.plot(
            *zip(*points),
            color=color,
            lw=width,
            linestyle=style,
            solid_capstyle="round",
            solid_joinstyle="round",
            zorder=5,
        )

    def class_bar(self, key, x, y, w, h):
        """Draw a legend key or a bar with identical styling in every panel."""
        _, fill, edge = CLASSES[key]
        patch = self.rect(x, y, w, h, fill, edge, lw=0.6, z=6)
        if key == "open":
            patch.set_hatch("///")

    def arrow(self, x1, y1, x2, y2, color=MID, scale=7.5):
        self.ax.add_patch(
            FancyArrowPatch(
                (x1, y1),
                (x2, y2),
                shrinkA=0,
                shrinkB=0,
                arrowstyle="-|>",
                mutation_scale=scale,
                color=color,
                lw=0.95,
                zorder=4,
            )
        )

    def header(self, x, w, h, title, index=None, subtitle=None):
        """A plain panel heading in place of a filled title bar."""
        label = f"({index}) {title}" if index is not None else title
        self.text(x + 5, 10.1, label, 8.8, True, INK, "left")
        if subtitle:
            self.text(x + w - 5, 10.1, subtitle, 8.2, False, MID, "right")
        self.path([(x + 5, 18.5), (x + w - 5, 18.5)], EDGE, 0.6)

    def save(self, out, stem):
        self.fig.canvas.draw()
        assert abs(self.fig.get_figwidth() * 72 - self.width) < 0.01
        boxes = []
        for t in self.ax.texts:
            label = t.get_text()
            b = t.get_window_extent(self.fig.canvas.get_renderer())
            assert t.get_fontsize() >= 6 and all(
                self.fig.bbox.contains(*p) for p in b.get_points()
            ), label
            for old, name in boxes:
                assert not b.overlaps(old), (label, name)
            boxes.append((b, label))
        save_cns_figure(self.fig, out / stem)
        self.fig.savefig(out / (stem + ".svg"), bbox_inches="tight", metadata={"Date": None})
        close(self.fig)


def data(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def symbol(f, x, y, code, size=13):
    mk, edge, fill = {
        "G": ("o", BLUE, BLUE),
        "R": ("D", RED, "white"),
        "initial": ("^", MID, MID),
        "settled": ("s", CLASSES["initial"][2], CLASSES["initial"][1]),
        "open": ("o", CLASSES["open"][2], "white"),
    }[code]
    f.ax.scatter(
        [x],
        [y],
        s=size,
        marker=mk,
        edgecolor=edge,
        facecolor=fill,
        linewidth=0.95,
        zorder=8,
    )


def sql_line(f, x, y, parts, accent, size=6.6):
    """Set one line of SQL. Each part is (text, style)."""
    width = size * 0.6021
    for text, style in parts:
        f.ax.text(
            x,
            y,
            text,
            fontsize=size,
            family=MONO,
            va="center",
            ha="left",
            color={"k": MID, "h": accent}.get(style, INK),
            weight="bold" if style == "h" else "normal",
            zorder=6,
        )
        x += width * len(text)


def example(path, out):
    """Spider question 990. The statements agree until a type has two charges."""
    rows = data(path)
    assert [r["image"] for r in rows] == ["original", "0_0", "0_1", "0_2", "0_3", "0_4", "0_20"]
    assert all(r["final_rows"] == r["reference_rows"] for r in rows)
    assert [r["preview_rows"] == r["reference_rows"] for r in rows] == [True] + [False] * 6
    f = Diagram(145, COLUMN)
    f.text(3, 7, "Question", 7, True, align="left")
    f.text(44, 7, "How much does each charge type cost?", 7, align="left")
    f.text(44, 16, "List both charge type and amount.", 7, align="left")
    cards = [
        (
            25,
            BLUE,
            "First candidate",
            [
                [("SELECT ", "k"), ("charge_type, ", ""), ("SUM(charge_amount)", "h")],
                [("FROM ", "k"), ("Charges ", ""), ("GROUP BY charge_type", "h")],
            ],
        ),
        (
            55,
            RED,
            "Selected by LEVER",
            [
                [("SELECT ", "k"), ("charge_type, ", ""), ("charge_amount", "h")],
                [("FROM ", "k"), ("Charges", "")],
            ],
        ),
    ]
    for y, color, title, lines in cards:
        f.rect(2, y, COLUMN - 4, 26, "#FAFBFC", EDGE, 2, 0.6)
        f.text(COLUMN - 7, y + 18, title, 6.8, True, color, "right")
        for i, line in enumerate(lines):
            sql_line(f, 8, y + 8 + 10 * i, line, color)
    xs = [92] + [131 + 19.4 * i for i in range(6)]
    f.text(3, 98, "Rows returned", 6.8, True, MID, "left")
    f.text(xs[0], 90, "Original", 6.8, True, MID)
    f.text((xs[1] + xs[-1]) / 2, 90, "Six test databases", 6.8, True, MID)
    for x, name in zip(xs[1:], "123456"):
        f.text(x, 99, name, 6.6, color=MID)
    f.path([(3, 105), (COLUMN - 3, 105)], EDGE, 0.6)
    for k, (name, key, color) in enumerate(
        (
            ("First candidate", "preview_rows", BLUE),
            ("Selected", "final_rows", RED),
            ("Reference", "reference_rows", INK),
        )
    ):
        y = 113 + 12 * k
        f.text(3, y, name, 6.8, color != INK, color, "left")
        for x, r in zip(xs, rows):
            off = r[key] != r["reference_rows"]
            if off:
                f.rect(x - 7.5, y - 5.2, 15, 10.4, "#F8E3BD", radius=1.5)
            f.text(x, y, r[key], 7.2, off)
    f.save(out, "example")


def architecture(out):
    """Generation, execution and one selection with two exits."""
    f = Diagram(124, PAGE)

    def box(x, y, w, h, title, lines=(), fc="white", ec=MID, size=6.8, color=INK):
        f.rect(x, y, w, h, fc, ec, 2.5, 0.75)
        top = y + h / 2 - 4.5 * len(lines)
        f.text(x + w / 2, top, title, 7.6, True, color)
        for i, s in enumerate(lines):
            f.text(x + w / 2, top + 9.2 * (i + 1), s, size, color=MID)

    def card(x, y, name, fill="white"):
        f.rect(x, y, 15, 12, fill, MID, 1.5, 0.6, z=3)
        f.text(x + 7.5, y + 6.1, name, 7, True)

    # Stage 1. Question and database.
    f.text(35, 7, "Request", 8, True)
    box(3, 17, 64, 28, "Question", fc=PALE)
    box(3, 61, 64, 34, "Database", ("schema and rows",), fc=PALE, size=6.6)
    # Stage 2. Candidates.
    f.text(117, 7, "Generate", 8, True)
    box(86, 17, 62, 28, "Text-to-SQL", ("model",))
    f.rect(86, 61, 62, 34, "white", MID, 2.5, 0.75)
    for i, s in enumerate("ABC"):
        card(91 + 18.5 * i, 66, s)
    f.text(117, 87, "SQL candidates", 6.6, color=MID)
    f.arrow(67, 27, 86, 27)
    f.path([(67, 71), (76, 71), (76, 36)], MID, 0.95)
    f.arrow(76, 36, 86, 36)
    f.arrow(117, 45, 117, 61)
    # Stage 3. Result groups.
    f.text(199, 7, "Execute and group", 8, True)
    f.rect(167, 17, 64, 78, "white", MID, 2.5, 0.75)
    f.rect(172, 22, 54, 31, LIGHT, BLUE, 2.5, 0.6)
    card(180, 26, "A")
    card(203, 26, "B")
    f.text(199, 46, "same rows", 6.4, color=MID)
    f.rect(172, 59, 54, 31, PALE, EDGE, 2.5, 0.6)
    card(191.5, 63, "C")
    f.text(199, 83, "other rows", 6.4, color=MID)
    f.arrow(148, 78, 167, 78)
    # Stage 4. The selector is the rule and the program that executes it. It
    # checks the scores before the first judgment and after each one.
    f.rect(249, 14, 160, 84, "#FBFCFD", INK, 4, 0.9)
    f.text(329, 7, "Selector", 8, True)
    box(256, 21, 66, 28, "Scores", ("under the rule",), size=6.6)
    box(336, 21, 66, 28, "Can still win", ("possible winners",), size=6.6)
    box(256, 64, 146, 28, "Next judgment", ("a pair of statements, or one statement",), size=6.6)
    f.arrow(322, 35, 336, 35)
    f.arrow(369, 49, 369, 64)
    f.arrow(289, 64, 289, 49)
    f.text(364, 56.5, "output still open", 6.4, color=MID, align="right")
    f.arrow(231, 35, 249, 35)
    # Stage 5. Two exits from the same judgments.
    f.text(464.5, 7, "Deliver", 8, True)
    box(
        426,
        17,
        77,
        33,
        "Row stop",
        ("one result group left", "display the rows"),
        LIGHT,
        BLUE,
        6.6,
        BLUE,
    )
    box(426, 62, 77, 33, "SQL stop", ("one statement left", "save the SQL"), PINK, RED, 6.6, RED)
    f.path([(402, 35), (417, 35)], MID, 0.95)
    f.path([(417, 33), (417, 78)], MID, 0.95)
    f.arrow(417, 33.5, 426, 33.5, BLUE)
    f.arrow(417, 78, 426, 78, RED)
    f.arrow(464.5, 50, 464.5, 62)
    f.text(468.5, 56.2, "continue", 6.4, color=MID, align="left")
    # The part of the study that covers each stage.
    for x0, x1, s in (
        (3, 231, "Generation and execution time: Section 5"),
        (249, 409, "Rules: Section 3.  Selection time: Section 4"),
        (426, 503, "Reuse: Section 6"),
    ):
        f.path([(x0, 105), (x0, 108), (x1, 108), (x1, 105)], EDGE, 0.7)
        f.text((x0 + x1) / 2, 116, s, 6.8, color=MID)
    f.save(out, "architecture")


def trace(path, out):
    """Two calls per pair, in opposite prompt positions."""
    rows = data(path)
    assert len(rows) == 6 and {r["k"] for r in rows} == {"2"}
    f = Diagram(76, COLUMN)
    w = (COLUMN - 10) / 2
    for col, order in enumerate(("Source", "Cross")):
        r = [a for a in rows if a["order"] == order]
        assert [a["step"] for a in r] == list("123")
        x = (w + 10) * col
        f.text(
            x + 2,
            6,
            ("(a) Source order", "(b) Different results first")[col],
            7.4,
            True,
            align="left",
        )
        for center, label in ((20, "Pair"), (57, "Can win"), (95, "Settled")):
            f.text(x + center, 18, label, 6.8, color=MID)
        f.path([(x + 1, 24), (x + w - 1, 24)], EDGE, 0.6)
        for i, z in enumerate(r):
            y = 33 + i * 15
            if int(z["skip"]):
                f.text(x + w / 2, y, "not needed", 6.8, color=MID)
                continue
            sql, g = (int(z[k]) for k in ("stop_R", "stop_G"))
            if sql or g:
                f.rect(
                    x + 1,
                    y - 6.5,
                    w - 2,
                    13,
                    PINK if sql and not g else LIGHT if g and not sql else PALE,
                )
            a, b = z["pair"]
            f.text(x + 20, y, f"{a} {z['first_points']}–{z['second_points']} {b}", 7.2)
            f.text(x + 57, y, ", ".join(z["possible"]), 7.2, True)
            if g and sql:
                f.text(x + 86, y, "rows,", 7, True, BLUE)
                f.text(x + 105, y, "SQL", 7, True, RED)
            elif g or sql:
                f.text(x + 95, y, "rows" if g else "SQL", 7, True, BLUE if g else RED)
            else:
                f.text(x + 95, y, "–", 7, color=MID)
    f.save(out, "trace")


def weights(path, out):
    """Split with one set of judgments and four weights. A dot is a judge setting."""
    rows = data(path)
    names = (
        ("split", ("No weight",), MID),
        ("split_copies", ("SQL frequency",), RED),
        ("split_distinct", ("Distinct SQL", "per result"), BLUE),
        ("split_draws", ("Draws per result",), BLUE),
    )
    assert len(rows) == 32 and [r["weight"] for r in rows[::8]] == [n[0] for n in names]
    f = Diagram(123, COLUMN)
    panels = (
        (66, 72, 0, 60, (0, 20, 40, 60), "saved_pct", "(a) Calls saved", "Share saved at row stop"),
        (
            160,
            60,
            -20,
            5,
            (-20, -10, 0),
            "sql_change_pct",
            "(b) Calls to SQL",
            "Change from no weight",
        ),
    )
    ys = [29, 50, 71, 92]
    minus = lambda t: t.replace("-", "\u2212")
    for x, w, lo, hi, ticks, key, title, unit in panels:
        pos = lambda v, x=x, w=w, lo=lo, hi=hi: x + w * (v - lo) / (hi - lo)
        f.text(x + w / 2, 6, title, 7.2, True)
        for v in ticks:
            f.path(
                [(pos(v), 15), (pos(v), 101)], MID if v == 0 else "#DDE3E9", 0.7 if v == 0 else 0.5
            )
            f.text(pos(v), 107.5, minus(f"{v}%"), 6.6, color=MID)
        f.path([(x, 101), (x + w, 101)], MID, 0.6)
        f.text(x + w / 2, 117.5, unit, 6.8, color=MID)
        for y, (code, _, color) in zip(ys, names):
            v = [float(r[key]) for r in rows if r["weight"] == code]
            assert len(v) == 8 and lo <= min(v) <= max(v) <= hi
            if key == "sql_change_pct" and code == "split":
                assert not any(v)
                f.ax.scatter(
                    [pos(0)],
                    [y],
                    s=11,
                    marker="o",
                    facecolor=color,
                    edgecolor="white",
                    lw=0.3,
                    zorder=8,
                )
                continue
            for i, a in enumerate(v):
                # A small vertical offset separates judges with similar values.
                f.ax.scatter(
                    [pos(a)],
                    [y + (i % 4 - 1.5) * 2.2],
                    s=11,
                    marker="o",
                    facecolor=color,
                    edgecolor="white",
                    lw=0.3,
                    zorder=8,
                )
            a, b = min(v), max(v)
            if key == "saved_pct":
                left = b < 30
                f.text(
                    pos(b) + 5 if left else pos(a) - 5,
                    y,
                    f"{a:.1f}\u2013{b:.1f}",
                    6.6,
                    color=MID,
                    align="left" if left else "right",
                )
            else:
                near = b > 0
                label = minus(f"{a:.1f} to {b:.1f}" if not near else f"{a:.1f} to +{b:.1f}")
                t = f.text(
                    pos(a) - 4 if near else pos(lo),
                    y if near else y - 10,
                    label,
                    6.6,
                    color=MID,
                    align="right" if near else "left",
                )
                t.set_bbox(dict(facecolor="white", edgecolor="none", pad=0.6))
    for y, (_, label, color) in zip(ys, names):
        for i, line in enumerate(label):
            f.text(2, y + 8.6 * (i - (len(label) - 1) / 2), line, 7, align="left", color=color)
    f.save(out, "weights")


def bounds(out):
    """Scores before the first call for four matching statements and one other."""
    f = Diagram(92, COLUMN)
    group, other = 4, 1
    w = (COLUMN - 12) / 2
    for col, (title, weights, top, ticks) in enumerate(
        (
            ("(a) Split", (1, 1), 10, (0, 4, 8)),
            ("(b) Weighted Split", (group, other), 22, (0, 10, 20)),
        )
    ):
        x = (w + 12) * col
        left, span = x + 20, w - 26
        f.text(x + 2, 6, title, 7.4, True, align="left")
        pos = lambda v, left=left, span=span, top=top: left + span * v / top
        # A matching statement starts with one win per matching opponent. The
        # judge has two calls for each pair from different groups.
        near = (weights[0] * (group - 1), weights[0] * (group - 1 + 2 * other))
        far = (0, weights[1] * 2 * group)
        assert (near, far) == (((3, 5), (0, 8)), ((12, 20), (0, 8)))[col]
        for v in ticks:
            f.path([(pos(v), 14), (pos(v), 71)], "#DDE3E9", 0.5)
            f.text(pos(v), 77.5, str(v), 6.6, color=MID)
        f.path([(left, 71), (left + span, 71)], MID, 0.6)
        f.text(left + span / 2, 87, "Score", 6.8, color=MID)
        for i in range(group + other):
            y = 20 + 11 * i
            lo, hi = near if i < group else far
            color = BLUE if i < group else MID
            f.text(x + 11, y, "ABCDE"[i], 7.2, True)
            f.rect(
                pos(lo),
                y - 3,
                pos(hi) - pos(lo),
                6,
                LIGHT if i < group else PALE,
                color,
                lw=0.7,
                z=3,
            )
            f.ax.scatter([pos(lo)], [y], s=11, marker="o", color=color, zorder=8)
        if near[0] > far[1]:
            f.path([(pos(far[1]), 14), (pos(far[1]), 71)], INK, 0.8, (0, (3, 2)))
    f.save(out, "bounds")


NAMES = {
    "q7": "DPC 7B",
    "q14": "DPC 14B",
    "q32": "DPC 32B",
    "phi": "DPC Phi-4",
    "g9": "OmniSQL 9B",
    "bird": "BIRD",
    "spider": "Spider",
}


def setting(r):
    return NAMES[r["setting"]] + (" " + r["theta"] if r["theta"] else "")


def ranking(path, out):
    """Selection times relative to Representative, and the two classes behind the rows."""
    import math

    rows = data(path)
    assert len(rows) == 9
    f = Diagram(162, PAGE)
    f.text(68, 6, "(a) Mean selection time", 7.4, True, align="left")
    f.text(308, 6, "(b) Difference in time to rows", 7.4, True, align="left")
    pos = lambda a: 70 + 222 * math.log(a / 0.74) / math.log(3.6 / 0.74)
    bar = lambda a: 310 + 187 * (a + 40) / 120
    for x, label, code in (
        (72, "Rows", "G"),
        (108, "Rows, one check at the start", "initial"),
        (220, "SQL", "R"),
    ):
        symbol(f, x, 17, code, 12)
        f.text(x + 6, 17, label, 7, align="left")
    for x, key in ((312, "initial"), (386, "open")):
        f.class_bar(key, x, 14.5, 8, 5)
        f.text(x + 11, 17, CLASSES[key][0], 7, align="left")
    f.ax.scatter([452], [17], s=12, marker="o", facecolor=BLUE, edgecolor=BLUE, lw=0.8, zorder=9)
    f.text(458, 17, "Total", 7, align="left")
    ys = [31 + 11.5 * i + 3 * sum(i >= j for j in (4, 5, 7)) for i in range(9)]
    foot = ys[-1] + 7
    for v in RATIO_TICKS:
        f.path([(pos(v), 24), (pos(v), foot)], MID if v == 1 else "#DDE3E9", 0.8 if v == 1 else 0.5)
        f.text(pos(v), foot + 6.5, f"{v:g}", 6.8, color=MID)
    for v in range(-40, 81, 20):
        f.path([(bar(v), 24), (bar(v), foot)], MID if v == 0 else "#DDE3E9", 0.8 if v == 0 else 0.5)
        f.text(bar(v), foot + 6.5, f"{v:+d}".replace("-", "\u2212") if v else "0", 6.8, color=MID)
    f.text((pos(0.75) + pos(3.5)) / 2, foot + 16.5, "Ratio to Representative", 7, color=MID)
    f.text(bar(20), foot + 16.5, "% of Representative", 7, color=MID)
    f.path([(pos(0.75), foot), (pos(3.5), foot)], MID, 0.6)
    f.path([(bar(-40), foot), (bar(80), foot)], MID, 0.6)
    for k in (4, 5, 7):
        for a, b in ((2, pos(3.55)), (bar(-40), bar(80))):
            f.path([(a, ys[k] - 7.2), (b, ys[k] - 7.2)], EDGE, 0.5)
    for y, r in zip(ys, rows):
        f.text(2, y, setting(r), 7.2, align="left")
        for z, v, col in (("G", -3.4, BLUE), ("initial", 0, MID), ("R", 3.4, RED)):
            l, m, h = (pos(float(r[z + "_" + k])) for k in ("lo", "value", "hi"))
            assert pos(RATIO_TICKS[0]) <= l <= m <= h <= pos(RATIO_TICKS[-1])
            f.path([(l, y + v), (h, y + v)], col, 0.85)
            symbol(f, m, y + v, z, 9)
        a, b = (float(r[z + "_pct"]) for z in ("initial", "open"))
        assert -40 < a < 0 < b < 80
        assert abs(float(r["unanimous_pct"])) < 0.05  # omitted from this figure only
        f.class_bar("initial", bar(a), y - 3.2, bar(0) - bar(a), 6.4)
        f.class_bar("open", bar(0), y - 3.2, bar(b) - bar(0), 6.4)
        # Express the paired ratio from panel (a) as a signed percent change.
        total = a + b + float(r["unanimous_pct"])
        assert abs(total - 100 * (float(r["G_value"]) - 1)) < 0.01
        f.ax.scatter(
            [bar(total)], [y], s=12, marker="o", facecolor=BLUE, edgecolor="white", lw=0.6, zorder=9
        )
    f.save(out, "ranking")


def reuse(path, out):
    """Disagreement on other data, with paired intervals."""
    rows = data(path)
    blocks = (
        (
            "replaced",
            "Preview and the SQL that replaced it",
            (
                "BIRD, weighted Split at start",
                "BIRD, Copeland",
                "BIRD, GradeSQL",
                "Spider (0.3), Copeland",
                "Spider (0.9), Copeland",
                "Spider (Codex), LEVER",
            ),
        ),
        (
            "change",
            "BIRD replacements under Copeland",
            (
                "Rows withheld",
                "Rows repeated",
                "New records",
                "Tied records",
                "Values updated",
                "Values missing",
                "Any added or changed",
            ),
        ),
        (
            "every",
            "Any two statements, by question",
            ("BIRD, rows withheld", "BIRD, any added or changed", "Spider, LEVER lists"),
        ),
    )
    assert [r["group"] for r in rows] == [k for k, _, names in blocks for _ in names]
    assert rows[0]["selector"] == "Weighted Split at start"
    top = max(float(r["hi"]) for r in rows)
    limit = 5 * int(top // 5 + 1)
    f = Diagram(22 + 11 * len(rows) + 17 * len(blocks), COLUMN)
    pos = lambda v: 132 + 98 * v / limit
    y, marks = 7, iter(rows)
    foot = 11 * len(rows) + 17 * len(blocks)
    for v in range(0, limit + 1, 10):
        f.path([(pos(v), 13), (pos(v), foot)], MID if v == 0 else "#DDE3E9", 0.7 if v == 0 else 0.5)
        f.text(pos(v), foot + 6.5, f"{v}%", 6.6, color=MID)
    f.path([(pos(0), foot), (pos(limit), foot)], MID, 0.6)
    for i, (group, title, names) in enumerate(blocks):
        if i:
            f.path([(2, y - 8), (COLUMN - 2, y - 8)], EDGE, 0.5)
        t = f.text(2, y, title, 7.2, True, align="left")
        t.set_bbox(dict(facecolor="white", edgecolor="none", pad=0.4))
        y += 12.5
        for name in names:
            r = next(marks)
            a, m, b = (float(r[k]) for k in ("lo", "value", "hi"))
            assert (
                0 <= a <= m <= b <= limit
                and abs(m - 100 * int(r["disagree"]) / int(r["tested"])) < 1e-3
            )
            f.text(2, y, name, 7, align="left")
            f.text(126, y, f"{r['disagree']}/{int(r['tested']):,}", 6.8, color=MID, align="right")
            color = MID if group == "every" else INK
            f.path([(pos(a), y), (pos(b), y)], color, 0.95)
            for u in (a, b):
                f.path([(pos(u), y - 1.8), (pos(u), y + 1.8)], color, 0.85)
            f.ax.scatter(
                [pos(m)], [y], s=10, marker="s" if group == "every" else "o", color=color, zorder=8
            )
            y += 11
        y += 4.5
    f.text(
        (pos(0) + pos(limit)) / 2,
        foot + 15.8,
        "Different rows on at least one test",
        6.8,
        color=MID,
    )
    f.save(out, "reuse")


def pipeline(path, out):
    """The two savings percentages use identical numerators in milliseconds."""
    src = data(path)
    assert len(src) == 8
    f = Diagram(126, COLUMN)
    stages = ("unanimous", "initial", "later")
    assert [(r["setting"], r["theta"], r["arm"]) for r in src] == [
        (s, t, a) for s in ("bird", "spider") for t in ("0.3", "0.9") for a in ("upper", "cop")
    ]
    assert all(a["n"] == b["n"] for a, b in zip(src[::2], src[1::2]))
    for x, key in zip((36, 98, 170), stages):
        f.class_bar(key, x, 3.5, 8, 5)
        f.text(x + 11, 6, CLASSES[key][0], 7, align="left")
    ys = [32 + 19.5 * (j // 2) + 8.5 * (j % 2) for j in range(8)]
    for i, (title, den, lim, x0, w) in enumerate(
        (("(a) Selection time", "R_ms", 80, 96, 49), ("(b) Full wait", "total_R_ms", 20, 168, 52))
    ):
        loc = lambda v, x0=x0, w=w, lim=lim: x0 + w * v / lim
        f.text(x0 + w / 2, 18.5, title, 7.3, True)
        for v in (0, lim / 2, lim):
            f.path([(loc(v), 25), (loc(v), 105)], "#DDE3E9" if v else MID, 0.5)
            f.text(loc(v), 111, f"{v:g}%", 6.6, color=MID)
        for y, r in zip(ys, src):
            v = 0
            for k in stages:
                a = float(r[k]) * 100 / float(r[den])
                assert a >= 0
                if a > 0:
                    f.class_bar(k, loc(v), y - 3, loc(v + a) - loc(v), 6)
                v += a
            assert 0 < v < lim
            f.text(loc(v) + 2.5, y, f"{v:.1f}", 6.6, align="left")
    f.path([(96, 105), (145, 105)], MID, 0.6)
    f.path([(168, 105), (220, 105)], MID, 0.6)
    f.text(153, 120.5, "Reduction in the mean", 6.8, color=MID)
    for j in range(0, 8, 2):
        r = src[j]
        if j:
            f.path([(2, ys[j] - 5.5), (COLUMN - 2, ys[j] - 5.5)], EDGE, 0.5)
        f.text(
            2,
            ys[j],
            ("BIRD " if r["setting"] == "bird" else "Spider ") + r["theta"],
            7,
            True,
            align="left",
        )
        f.text(2, ys[j] + 8.5, f"n={int(r['n']):,}", 6.4, color=MID, align="left")
        f.text(92, ys[j], "Weighted Split", 6.4, align="right")
        f.text(92, ys[j + 1], "Copeland", 6.4, align="right")
    f.save(out, "pipeline")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Draw Figures 1 to 8 from the replay.")
    parser.add_argument("paper", type=Path, nargs="?", default=Path("results/paper"))
    parser.add_argument("--output", type=Path, default=Path("plots"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for chart in (example, trace, weights, pipeline, reuse):
        chart(args.paper / (chart.__name__ + ".csv"), args.output)
    for chart in (architecture, bounds):
        chart(args.output)
    ranking(args.paper / "contrasts.csv", args.output)
