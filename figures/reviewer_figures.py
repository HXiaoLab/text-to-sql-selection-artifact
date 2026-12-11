"""Draw the system figures from the verified A100 ledger extracts in figure-data/."""
import argparse
import json
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import transforms
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import NullLocator

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / 'figure-data' / 'reviewer-panels.json').read_text())
PURPLE = '#654065'
RUST = '#AE4C29'
GOLD = '#B38136'
INK = '#302C31'
MUTED = '#716973'
GRID = '#E5E0E2'
OTHER = '#AC9994'
PALE_G = '#D9C7D9'
PALE_R = '#F0CDBF'
BATCH = [1, 2, 4, 8, 16]
STYLE = {
    'font.family': 'DejaVu Sans', 'font.size': 8,
    'axes.labelsize': 8, 'axes.labelcolor': INK, 'axes.edgecolor': '#948891',
    'axes.linewidth': .6, 'xtick.labelsize': 7.4, 'ytick.labelsize': 7.4,
    'xtick.color': MUTED, 'ytick.color': MUTED,
    'xtick.major.size': 3, 'ytick.major.size': 2.5,
    'xtick.major.width': .6, 'ytick.major.width': .6,
    'text.color': INK, 'legend.frameon': False, 'legend.fontsize': 7.25,
    'pdf.fonttype': 42, 'ps.fonttype': 42, 'svg.fonttype': 'none',
    'savefig.facecolor': 'white',
}


def field(ax, axis='y'):
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.grid(axis=axis, color=GRID, linewidth=.55, zorder=0)
    ax.set_axisbelow(True)


def heading(fig, left, y, letter, title):
    fig.text(left, y, f'({letter})  {title}', ha='left', va='top', fontsize=9.2,
             weight='bold', color=INK)


def write(fig, basename):
    fig.savefig(output / (basename + '.pdf'), metadata={
        'Title': basename.replace('-', ' ').title(), 'CreationDate': None, 'ModDate': None})
    plt.close(fig)


def pairwise_certificates():
    """Show possible winners in a constructed three-text Copeland tournament."""
    fig, ax = plt.subplots(figsize=(3.38, 1.41))
    fig.subplots_adjust(0, 0, 1, 1)
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.axis('off')
    columns = (.426, .518, .610)
    ax.text(.018, .89, 'Match revealed', fontsize=7.8, weight='bold', color=INK)
    ax.text(.518, .89, 'Possible winners', ha='center', fontsize=7.8,
            weight='bold', color=INK)
    ax.text(.745, .89, 'First certified', fontsize=7.8, weight='bold', color=INK)
    for x, name in zip(columns, ('A', 'B', 'C')):
        ax.text(x, .759, name, ha='center', fontsize=7.6, color=INK)
    ax.plot([.018, .985], [.71, .71], color=GRID, linewidth=.7)
    rows = [
        ('None', (1, 1, 1), ''),
        ('A beats C', (1, 1, 1), ''),
        ('B beats C', (1, 1, 0), 'G  ·  rows'),
        ('A beats B', (1, 0, 0), 'R  ·  text'),
    ]
    for y, (match, possible, certificate) in zip((.604, .446, .277, .108), rows):
        if certificate:
            ax.axhspan(y - .071, y + .071, xmin=.018, xmax=.985,
                       facecolor='#f6f1f5' if certificate.startswith('G') else '#fbf1eb',
                       linewidth=0)
        ax.text(.025, y, match, va='center', fontsize=7.7, color=INK)
        for x, remains in zip(columns, possible):
            if remains:
                ax.plot(x, y, 'o', ms=4.4, color=INK)
            else:
                ax.plot([x-.012, x+.012], [y, y], color=MUTED, lw=.7)
        ax.text(.745, y, certificate, va='center', fontsize=7.7, weight='bold',
                color=PURPLE if certificate.startswith('G') else RUST)
    write(fig, 'pairwise-certificates')


def batch_axis(ax):
    ax.set_xlim(-.42, 4.42)
    ax.set_xticks(range(5), BATCH)
    ax.set_xlabel('A100 GPU batch width')


def gpu_batching():
    fig, ax = plt.subplots(figsize=(3.36, 1.95))
    fig.subplots_adjust(left=.146, bottom=.22, right=.805, top=.84)
    twin = ax.twinx()
    twin.set_zorder(0)
    ax.set_zorder(1)
    ax.patch.set_alpha(0)
    field(ax)
    twin.spines[['top', 'left', 'bottom']].set_visible(False)
    ax.set_ylabel('Mean latency (ms)')
    twin.set_ylabel('Excess scores / 100 requests', labelpad=4)
    ax.set_ylim(0, 104)
    ax.set_yticks([0, 25, 50, 75, 100])
    twin.set_ylim(0, 1040)
    twin.set_yticks([0, 250, 500, 750, 1000])
    batch_axis(ax)
    for arm, offset, col, pale, marker in [('PG', -.115, PURPLE, PALE_G, 'o'),
                                           ('PR', .115, RUST, PALE_R, 's')]:
        rows = sorted((r for r in DATA['batch'] if r['policy'] == arm),
                      key=lambda r: r['batch'])
        twin.bar([i + offset for i in range(5)],
                 [r['terminal_overshoot_per_100'] for r in rows],
                 width=.205, color=pale, linewidth=.6, edgecolor=col,
                 hatch='///' if arm == 'PR' else None)
        ax.plot(range(5), [r['mean_latency_ms'] for r in rows], marker=marker,
                color=col, lw=1.5, ms=4.3, mfc='white' if arm == 'PR' else col)
    fig.legend(handles=[
        Line2D([], [], marker='o', color=PURPLE, lw=1.5, ms=4, label='G latency'),
        Line2D([], [], marker='s', color=RUST, lw=1.5, ms=4, mfc='white', label='R latency'),
        Patch(facecolor=PALE_G, edgecolor=PURPLE, linewidth=.6, label='G excess'),
        Patch(facecolor=PALE_R, edgecolor=RUST, hatch='///', linewidth=.6, label='R excess')],
        loc='upper center', bbox_to_anchor=(.495, .99), ncol=4, handlelength=1.15,
        handletextpad=.3, columnspacing=.76, borderaxespad=0)
    write(fig, 'gpu-batching')


def engine_wan():
    fig = plt.figure(figsize=(7.12, 3.04))
    heading(fig, .018, .985, 'a', 'Co-located A100 fetch crossover')
    heading(fig, .527, .985, 'b', 'Remote-DB WAN service time by policy')
    ax = fig.add_axes([.083, .18, .382, .606])
    field(ax, 'both')
    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xlim(0.11, 22.0)
    ax.set_ylim(4.2, 165.0)
    ax.set_xticks([.2, .5, 1, 2, 5, 10], ['0.2', '0.5', '1', '2', '5', '10'])
    ax.set_yticks([5, 10, 27, 50, 100], ['5', '10', '27', '50', '100'])
    ax.xaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_minor_locator(NullLocator())
    ax.set_xlabel('SQL execution cost $c_X$ (ms / read, log scale)')
    ax.set_ylabel('Added read cost / saved score (ms)')
    # A100 verifier price band (25.3 - 30.7 ms/score)
    ax.axhspan(25.3, 30.7, facecolor='#f5eef4', edgecolor='none', zorder=1)
    ax.axhline(27.0, color=RUST, lw=.9, ls='--', zorder=2)
    ax.text(0.125, 22.8, 'A100 verifier $c_V$ (~27 ms)', fontsize=6.9, color=RUST, va='top')
    marks = {'U': ('o', PURPLE), 'S': ('s', GOLD)}
    key = [
        Line2D([], [], ls='none', marker='o', mfc=PURPLE, mec=PURPLE, ms=5.2, label='Full fetch (U) fastest'),
        Line2D([], [], ls='none', marker='s', mfc=GOLD, mec=GOLD, ms=5.2, label='Two-read cap (S) fastest'),
    ]
    fig.legend(handles=key, ncol=2, bbox_to_anchor=(.024, .903), loc='upper left',
               handlelength=.85, handletextpad=.35, columnspacing=.9, borderaxespad=0)
    offsets = {
        'Spider SQLite': (6, 2, 'left', False),
        'Spider PG':     (-5, 6, 'right', False),
        'Spider DuckDB': (6, 4, 'left', False),
        'BIRD DuckDB':   (6, -3, 'left', True),
        'BIRD PG':       (-6, -2, 'right', True),
    }
    for pt in DATA['engines_a100']:
        lbl = pt['label']
        x, y = pt['cx_ms'], pt['acq_per_saved_score_ms']
        marker, col = marks[pt['winner']]
        dx, dy, ha, is_bird = offsets[lbl]
        ax.scatter([x], [y], s=44 if is_bird else 39, marker=marker, c=col,
                   edgecolor=INK if is_bird else 'white', linewidth=.8 if is_bird else .55, zorder=5)
        ax.annotate(lbl, (x, y), xytext=(dx, dy), textcoords='offset points', ha=ha, va='center',
                    fontsize=7.1, fontweight='bold' if is_bird else 'normal', color=INK, zorder=6)

    # Broken axis for WAN transport policies.
    lo = fig.add_axes([.629, .18, .236, .604])
    hi = fig.add_axes([.879, .18, .113, .604], sharey=lo)
    lo.set_xlim(0, 720)
    hi.set_xlim(1450, 4010)
    lo.set_xticks([0, 200, 400, 600])
    hi.set_xticks([1600, 3000], ['1,600', '3,000'])
    for axis in (lo, hi):
        field(axis, 'x')
        axis.set_ylim(-.68, 10.48)
        axis.set_yticks([])
        axis.spines['left'].set_visible(False)
    lo.tick_params(axis='x', labelsize=6.8)
    hi.tick_params(axis='x', labelsize=6.6)
    positions = {1: [9.45, 8.52, 7.59, 6.66, 5.73], 8: [3.53, 2.60, 1.67, .74, -.19]}
    ordering = ('R', 'S', 'U', 'SB', 'UB')
    labels = ('Zero-read', 'Serial S', 'Serial U', 'Bundled SB', 'Bundled UB')
    lookup = {(int(r['clients']), r['policy']): r for r in DATA['wan']}
    for clients, yy in positions.items():
        lo.text(-.019, yy[0] + .68, f'{clients} client' + ('s' if clients == 8 else ''),
                transform=transforms.blended_transform_factory(lo.transAxes, lo.transData),
                ha='right', fontsize=7.2, weight='bold')
        for y, arm, label in zip(yy, ordering, labels):
            r = lookup[clients, arm]
            cursor = 0
            for amount, col in [(r['scorer_and_queue_ms'], PURPLE),
                                (r['acquisition_ms'], GOLD), (r['other_selection_ms'], OTHER)]:
                for axis in (lo, hi):
                    axis.barh(y, amount, left=cursor, color=col, height=.56, linewidth=0)
                cursor += amount
            axtext = lo if cursor < 720 else hi
            axtext.annotate(f'{cursor:,.0f}', (cursor, y), xytext=(2.4, 0), textcoords='offset points',
                            ha='left', va='center', fontsize=6.8, color=INK)
            lo.text(-.028, y, label, va='center', ha='right', fontsize=7,
                    transform=transforms.blended_transform_factory(lo.transAxes, lo.transData))
    for axis in (lo, hi):
        axis.axhline(4.44, color=GRID, linewidth=.55)
    for axis, xx in ((lo, 1), (hi, 0)):
        axis.plot([xx-.012, xx+.012], [-.014, .014], transform=axis.transAxes,
                  color=MUTED, lw=.75, clip_on=False)
    fig.text(.811, .058, 'Mean latency (ms)', ha='center', fontsize=8)
    fig.legend(handles=[Patch(facecolor=PURPLE, label='Verifier + wait'),
                        Patch(facecolor=GOLD, label='Acquisition'),
                        Patch(facecolor=OTHER, label='Other')],
               ncol=3, bbox_to_anchor=(.529, .905), loc='upper left', borderaxespad=0,
               handlelength=.8, handletextpad=.4, columnspacing=.86)
    write(fig, 'engine-wan-regimes')


def service_exactness():
    fig = plt.figure(figsize=(7.12, 2.98))
    heading(fig, .016, .986, 'a', 'A100 vLLM generation vs. online judging')
    heading(fig, .513, .986, 'b', 'Approximate stopping for result delivery')
    gen = DATA['generation']
    width = gen['total_ms']
    fig.text(.072, .855, f"Live 5-draw vLLM + LEVER  ·  {width:.0f} ms per request", fontsize=7.5, weight='bold')
    share = fig.add_axes([.073, .782, .372, .054])
    share.set_xlim(0, 100)
    share.set_ylim(0, 1)
    share.axis('off')
    stages = [('Generation', 'generation_ms', PURPLE, .074, .736, 1),
              ('LEVER', 'verification_ms', RUST, .276, .736, 1),
              ('SQL', 'sql_ms', GOLD, .074, .690, 2),
              ('Other', 'other_ms', OTHER, .276, .690, 1)]
    offset = 0
    for label, key, color, left, y, digits in stages:
        pct = 100 * gen[key] / width
        share.barh(.5, pct, left=offset, height=.8, color=color, linewidth=0)
        offset += pct
        fig.add_artist(Line2D([left], [y+.009], marker='s', markersize=4.0,
                              markeredgewidth=0, color=color, transform=fig.transFigure))
        fig.text(left+.009, y, f'{label}  {pct:.{digits}f}%', fontsize=7.0)

    # Bottom-left: Online vLLM Copeland judge latency across 7B/14B/32B under APC near-saturation
    j_ax = fig.add_axes([.083, .166, .362, .385])
    field(j_ax)
    pw = DATA['pairwise_online']
    xs = list(range(len(pw)))
    j_ax.set_xlim(-.48, 2.48)
    j_ax.set_xticks(xs, [f"Qwen {r['model']}" for r in pw])
    j_ax.set_ylim(0, 1920)
    j_ax.set_yticks([0, 500, 1000, 1500], ['0', '500', '1,000', '1,500'])
    j_ax.set_ylabel('Mean latency (ms)')
    fig.text(.073, .615, 'Online vLLM Copeland judge (APC, near-sat.)', fontsize=7.4, weight='bold')
    w = .23
    bars_cfg = [
        ('full_ms', -w, OTHER, None, 'Exhaustive'),
        ('source_R_ms', 0.0, PALE_R, '///', 'Source R'),
        ('cross_G_ms', w, PURPLE, None, 'Cross G'),
    ]
    for key, off, col, hatch, lbl in bars_cfg:
        vals = [r[key] for r in pw]
        edge = RUST if key == 'source_R_ms' else (PURPLE if key == 'cross_G_ms' else MUTED)
        j_ax.bar([x + off for x in xs], vals, width=.21, facecolor=col, edgecolor=edge,
                 linewidth=.65, hatch=hatch, label=lbl, zorder=3)
        for x, v in zip(xs, vals):
            j_ax.text(x + off, v + 32, f'{v:.0f}', ha='center', va='bottom', fontsize=6.3, color=INK)
    j_ax.legend(loc='upper left', bbox_to_anchor=(-.02, 1.15), ncol=3, handlelength=1.0,
                handletextpad=.3, columnspacing=.68, fontsize=6.85)

    # Right panel: Approximate stopping savings vs. two-sided gold flips
    ax = fig.add_axes([.592, .166, .19, .62])
    flips = fig.add_axes([.822, .166, .151, .62], sharey=ax)
    for axis in (ax, flips):
        field(axis, 'x')
        axis.spines['left'].set_visible(False)
        axis.set_ylim(-.5, 7.75)
        axis.set_yticks([])
    ax.set_xlim(0, 49)
    ax.set_xticks([0, 20, 40])
    ax.set_xlabel('Scores saved (%)')
    flips.set_xlim(-21.7, 13.7)
    flips.set_xticks([-20, -10, 0, 10], ['20', '10', '0', '10'])
    flips.axvline(0, color=MUTED, lw=.7)
    flips.set_xlabel('Gold EX flips (count)')
    fig.text(.593, .865, 'Nominal 5% disagreement on other databases', fontsize=7.2)
    flips.text(.2, 1.015, 'Harmed', ha='center', transform=flips.transAxes, color=RUST, fontsize=7)
    flips.text(.86, 1.015, 'Rescued', ha='center', transform=flips.transAxes, color=PURPLE, fontsize=7)
    lookup = {(r['panel'], r['family']): r for r in DATA['approx']}
    groups = [('Spider', 6.94, [6, 5, 4]), ('BIRD', 2.78, [1.95, .95, -.05])]
    for ds, top, ys in groups:
        row = lookup[ds, 'exact']
        ax.text(-.37, top, f"{ds}  ·  {int(row['gold_n']):,} gold", fontsize=7.2, weight='bold',
                transform=transforms.blended_transform_factory(ax.transAxes, ax.transData))
        for y, code, title in zip(ys, ('exact', 'topk', 'margin'), ('Exact', 'Top-k', 'Margin')):
            r = lookup[ds, code]
            ax.text(-.04, y, title, ha='right', va='center', fontsize=7,
                    transform=transforms.blended_transform_factory(ax.transAxes, ax.transData))
            value = r['pct_saved']
            ax.barh(y, value, height=.49, color='#BD9FB8', linewidth=0)
            ax.annotate('0' if value == 0 else f'{value:.1f}', (value, y), xytext=(2, 0),
                        textcoords='offset points', ha='left', va='center', fontsize=6.9)
            harms, repairs = int(r['harm']), int(r['rescue'])
            flips.barh(y, -harms, height=.48, color=RUST)
            flips.barh(y, repairs, height=.48, color=PURPLE)
            if harms or repairs:
                flips.text(-harms+.5, y, str(harms), color='white', ha='left', va='center', fontsize=6.7)
                flips.text(repairs-.5, y, str(repairs), color='white', ha='right', va='center', fontsize=6.7)
            else:
                flips.plot(0, y, marker='o', ms=3.8, mfc='white', mec=MUTED, mew=.8)
    write(fig, 'service-exactness')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context(STYLE):
        pairwise_certificates()
        gpu_batching()
        engine_wan()
        service_exactness()
