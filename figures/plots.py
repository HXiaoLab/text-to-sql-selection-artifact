"""Rebuild Figures 3–7 with Python 3, Matplotlib and NumPy.

Keep plot-data.json and full-14b.json beside this file. The latter contains
the eight Full means from a100/judges.json, live.blocks, for the 14B judge
with one prompt order. The archived plot-data.json is unchanged.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter
import numpy as np

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / 'plot-data.json').read_text())
FULL = json.loads((HERE / 'full-14b.json').read_text())
PLUM, RUST, SLATE = "#713B62", "#AF4C23", "#32606C"
INK, MID, HAIR, TINT = "#2C2530", "#615762", "#DED7DB", "#F5F1F3"
plt.rcParams.update({
    'font.family': 'DejaVu Sans', 'font.size': 8, 'pdf.fonttype': 42,
    'axes.edgecolor': HAIR, 'axes.labelcolor': INK, 'text.color': INK,
    'xtick.color': MID, 'ytick.color': INK, 'axes.linewidth': .6,
    'xtick.major.size': 0, 'ytick.major.size': 0, 'xtick.labelsize': 7.6,
    'ytick.labelsize': 7.8, 'legend.frameon': False, 'axes.spines.top': False,
    'axes.spines.left': False, 'axes.spines.right': False,
})


def make(w, h):
    return plt.figure(figsize=(w/72, h/72), dpi=144)


def save(fig, name):
    fig.savefig(HERE / (name+'.pdf'),
                metadata={'Creator': 'Matplotlib', 'CreationDate': None, 'ModDate': None})
    plt.close(fig)


def grid(ax, axis='x'):
    ax.set_axisbelow(True)
    ax.grid(axis=axis, color=HAIR, lw=.52, alpha=.85)


def heading(fig, x, label):
    fig.text(x, .956, label, fontsize=9.2, weight='bold', va='top')


def points(ax, x, y, color):
    # A small vertical offset keeps the eight observations visible.
    assert len(x) == 8
    yy = y + np.array([-.07, .07, -.16, .16, -.21, .21, -.12, .12])
    ax.scatter(x, yy, facecolor=color, alpha=.46, s=14, edgecolors='none', zorder=3)
    ax.scatter([np.median(x)], [y], marker='D', facecolor=color, s=25,
               edgecolors='white', linewidths=.55, zorder=4)


def signs(n, _=None):
    return str(int(n)).replace('-', '−') if n <= 0 else '+'+str(int(n))


def credit():
    fig = make(240, 146)
    ax = fig.add_axes([.359, .048, .366, .80])
    ax.set(xlim=(0, 1), ylim=(8.2, -.6), xticks=[])
    ax.spines['bottom'].set_visible(False)
    rows = DATA['credit']
    y = [0, 1, 2, 3, 4, 5.45, 6.45, 7.45]
    assert len(y) == len(rows)
    ax.set_yticks(y, ['LEVER · Spider', 'GradeSQL · BIRD', 'BIRD guarded',
                      'Spider balanced', 'Spider competitive', 'Copeland · 7B',
                      'Copeland · 14B', 'Copeland · 32B'], fontsize=7.35)
    for yy, row in zip(y, rows):
        share = row['entry'] / row['total']
        ax.barh(yy, 1, height=.62, color='#D9CBD5')
        ax.barh(yy, share, height=.62, color=PLUM)
        ax.text(1.705, yy, f"{row['entry']:,} / {row['total']:,}",
                ha='right', va='center', fontsize=7.75, clip_on=False)
        ax.text(.035 if share > .25 else share+.035, yy, f"{share:.0%}",
                color='white' if share > .25 else INK,
                fontsize=6.9, weight='bold', va='center')
    fig.legend(handles=[Patch(facecolor=PLUM, label='G stops at entry'),
                        Patch(facecolor='#D9CBD5', label='G continues')],
               ncol=2, loc='upper left', bbox_to_anchor=(.005, 1.01),
               columnspacing=1.3, handlelength=1.1, handletextpad=.4)
    fig.text(.983, .935, 'Entry / total', ha='right', va='center',
             size=7.5, weight='bold')
    save(fig, 'credit')


def schedule():
    fig = make(500, 154)
    a = fig.add_axes([.092, .193, .353, .592])
    b = fig.add_axes([.554, .193, .354, .592])
    heading(fig, .01, '(a)   Judge calls with fixed judgments')
    heading(fig, .5, '(b)   Mean latency by round')
    for ax, lim, ticks in [(a, 170, [-150, -75, 0, 75, 150]),
                           (b, 36, [-30, -15, 0, 15, 30])]:
        ax.set(xlim=(-lim, lim), ylim=(5.65, -.65), xticks=ticks)
        ax.xaxis.set_major_formatter(FuncFormatter(signs))
        grid(ax)
        ax.axvline(0, color=MID, lw=.8)
        ax.axhspan(1.5, 3.5, fc=TINT, zorder=-2)
        ax.set_yticks([.5, 2.5, 4.5], ['7B    ', '14B    ', '32B    '])
    for i, row in enumerate(DATA['scheduling']):
        g = row['contract'] == 'G'
        color = PLUM if g else RUST
        val = row['calls']
        a.barh(i, val, height=.63, color=color, zorder=3)
        a.text(val+(-4 if g else 4), i, signs(val), va='center',
               ha='right' if g else 'left', color=color, weight='bold', fontsize=7.6)
        points(b, row['round_pct'], i, color)
        med = np.median(row['round_pct'])
        b.text(51, i, f'{med:+.1f}%'.replace('-', '−'), va='center',
               ha='right', weight='bold', fontsize=7.5, color=color)
    a.set_xlabel('Cross-group first − source order (calls)', labelpad=3.5)
    b.set_xlabel('Cross-group first relative to source order (%)', labelpad=3.5)
    fig.text(.98, .821, "Median", weight="bold", fontsize=7.2, ha="right", color=MID)
    for x in [.012, .50]:
        fig.legend(handles=[Patch(facecolor=PLUM, label='Same rows (G)'),
                            Patch(facecolor=RUST, label='Exact SQL (R)')],
                   ncol=2, loc='upper left', bbox_to_anchor=(x, .89),
                   columnspacing=1.6, handlelength=1.1, handletextpad=.45, fontsize=7.8)
    save(fig, 'order')


def latency():
    fig = make(500, 155)
    a = fig.add_axes([.153, .21, .337, .557])
    b = fig.add_axes([.597, .21, .37, .557])
    heading(fig, .008, '(a)   Latency reduction from R to G')
    heading(fig, .532, '(b)   14B, one prompt order, source order')
    a.set(xlim=(0, 100), ylim=(5.75, -.75), xticks=range(0, 101, 20))
    grid(a)
    a.axhspan(2.5, 5.75, color=TINT, zorder=-2)
    assert [d['mode'] for d in DATA['latency']] == ['single']*3 + ['dual']*3
    a.set_yticks(range(6), [row['size']+'B' for row in DATA['latency']])
    for y, s in [(1, 'One prompt\norder'), (4, 'Both prompt\norders')]:
        a.text(-.42, y, s, va='center', ha='left', color=MID, fontsize=7.6,
               transform=a.get_yaxis_transform(), linespacing=1.2)
    for i, row in enumerate(DATA['latency']):
        points(a, row['round_pct'], i, PLUM)
        a.scatter(row['pooled'], i, s=24, marker='o', facecolors='none',
                  edgecolors=RUST, lw=1.05, zorder=5)
    a.set_xlabel('Reduction relative to R (%)', labelpad=4)
    fig.legend(handles=[Line2D([], [], ls='', color=PLUM, marker='D',
                               ms=4, label='Median across rounds'),
                        Line2D([], [], ls='', mec=RUST, mfc='none', marker='o',
                               ms=5, label='All rounds combined')],
               ncol=2, loc='upper left', bbox_to_anchor=(.008, .883),
               columnspacing=1.3, handletextpad=.2, fontsize=7.8)
    assert FULL['selector'] == {'model': '14', 'mode': 'single', 'arm': 'full'}
    for arm, color, marker, label in [('source-G', PLUM, 'o', 'Same rows (G)'),
                                      ('source-R', RUST, 's', 'Exact SQL (R)'),
                                      ('full', SLATE, '^', 'Full (exhaustive)')]:
        rows = (FULL['rounds'] if arm == 'full' else
                [d for d in DATA['fourteen'] if d['arm'] == arm])
        rows = sorted(rows, key=lambda d: d['rep'])
        assert [d['rep'] for d in rows] == list(range(1, 9))
        b.plot(range(1, 9), [d['mean'] for d in rows], lw=1.25, color=color,
               marker=marker, ms=3.7, label=label, ls='--' if arm == 'full' else '-')
        if arm == 'source-R':
            last = rows[-1]['mean']
            b.text(7.65, last, f'{last:,.0f} ms', color=RUST, weight='bold',
                   va='center', ha='right', size=7.7)
    b.set(yscale='log', ylim=(165, 6100), xlim=(.75, 8.35), xticks=range(1, 9))
    b.set_yticks([200, 400, 1000, 2000, 4000], ['200', '400', '1,000', '2,000', '4,000'])
    b.minorticks_off()
    grid(b, 'y')
    b.set_xlabel('Paired round', labelpad=4)
    b.set_ylabel('Mean ms (log scale)', labelpad=2)
    fig.legend(*b.get_legend_handles_labels(), ncol=3, loc='upper left',
               bbox_to_anchor=(.521, .883), columnspacing=.74, handletextpad=.35,
               handlelength=1.35, fontsize=7.6)
    save(fig, 'latency')


def local():
    fig = make(244, 134)
    ax = fig.add_axes([.33, .238, .523, .623])
    ax.set(xlim=(-43, 95), ylim=(4.58, -.64), xticks=[-40, -20, 0, 20, 40, 60, 80])
    ax.axhspan(2.5, 4.58, color=TINT, zorder=-2)
    ax.xaxis.set_major_formatter(FuncFormatter(signs))
    grid(ax)
    ax.axvline(0, color=MID, lw=.92)
    ax.set_yticks(range(5), ['Spider · SQLite', 'Spider · PostgreSQL', 'Spider · DuckDB',
                             'BIRD · PostgreSQL', 'BIRD · DuckDB'], fontsize=7.5)
    col_x = (.986-ax.get_position().x0)/ax.get_position().width
    for i, name in enumerate(['spider_sqlite', 'spider_pg', 'spider_duck', 'bird_pg', 'bird_duck']):
        v, lo, hi = DATA['engines'][name]['U_minus_S_ms_95']
        assert lo <= v <= hi
        ax.errorbar(v, i, xerr=[[v-lo], [hi-v]], fmt='o', ms=4.7,
                    mfc=PLUM if lo*hi > 0 else 'white', mec=PLUM, ecolor=PLUM, capsize=2, lw=1.15)
        ax.text(col_x, i, f'{v:+.1f}'.replace('-', '−'), transform=ax.get_yaxis_transform(),
                va='center', ha='right', color=PLUM, weight='bold', size=7.6, clip_on=False)
    ax.set_xlabel('Eager − Capped (ms per request)', labelpad=4)
    fig.text(.256, .927, '← Eager faster', va='center', ha='left', color=MID, size=7.6)
    fig.text(.666, .927, 'Capped faster →', va='center', ha='center', color=MID, size=7.6)
    fig.text(.986, .927, 'Δ (ms)', va='center', ha='right', color=MID, size=7.3, weight='bold')
    save(fig, 'local')


def chronology():
    """The final 20 recorded 14B blocks in execution order."""
    data = DATA['chronology']
    assert [b['block'] for b in data] == list(range(141, 161))
    fig = make(494, 119)
    ax = fig.add_axes([.096, .148, .9, .67])
    ax.set_yscale('log')
    ax.set_xlim(-.5, 19.5)
    ax.set_ylim(180, 42000)
    labels = {'full': 'Full', 'source-R': 'S-R', 'cross-R': 'X-R',
              'source-G': 'S-G', 'cross-G': 'X-G'}
    ticks = [250, 1000, 4000, 16000]
    ax.set_yticks(ticks, ['250', '1,000', '4,000', '16,000'])
    ax.minorticks_off()
    ax.set_ylabel('Mean (ms)', fontsize=8, labelpad=2)
    ax.set_xticks(range(20), [labels[r['arm']] for r in data])
    ax.tick_params(axis='x', pad=4, labelsize=7.6)
    grid(ax, 'y')
    for block in range(4):
        start = block * 5
        segment = data[start:start+5]
        assert {r['arm'] for r in segment} == set(labels)
        rep, mode = segment[0]['rep'], segment[0]['mode']
        assert all((r['rep'], r['mode']) == (rep, mode) for r in segment)
        label = 'One order' if mode == 'single' else 'Both orders'
        if block in (1,2):
            ax.axvspan(start-.5, start+4.5, color=TINT, zorder=-2, ec='none')
        if block:
            ax.axvline(start-.5, lw=.75, color='#b9afb6')
        ax.text(start+2, 1.075, f'{label} · round {rep}', transform=ax.get_xaxis_transform(),
                fontsize=8.25, ha='center', va='bottom', weight='bold')
    for i, row in enumerate(data):
        color = {'G': PLUM, 'R': RUST, 'l': SLATE}[row['arm'][-1]]
        value = row['mean_ms']
        ax.vlines(i, 180, value, lw=1.35, color=color, alpha=.52)
        ax.plot(i, value, marker='o', ms=4.8, color=color, mec='white', mew=.45)
        ax.annotate(f'{value:,.0f}', (i, value), xytext=(0,10.8 if i in (7,10,12) else 4.2), textcoords='offset points',
                    ha='center', va='bottom', size=6.75, color=color, weight='bold')
    save(fig, 'chronology')



if __name__ == '__main__':
    credit()
    schedule()
    latency()
    chronology()
    local()
