"""Draw the three system figures from the compact ledger extracts in figure-data/."""
import argparse
import csv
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
OUTPUT = ROOT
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
    fig.savefig(OUTPUT / (basename + '.pdf'), metadata={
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
    ax.set_xlabel('GPU batch width')


def gpu_batching():
    fig = plt.figure(figsize=(7.12, 2.85))
    heading(fig, .019, .985, 'a', 'Certification with complete results cached')
    heading(fig, .574, .985, 'b', 'Break-even cost of a SQL read')
    ax = fig.add_axes([.080, .19, .366, .585])
    twin = ax.twinx()
    twin.set_zorder(0)
    ax.set_zorder(1)
    ax.patch.set_alpha(0)
    field(ax)
    twin.spines[['top', 'left', 'bottom']].set_visible(False)
    ax.set_ylabel('Mean latency (ms)')
    twin.set_ylabel('Excess scores / 100 requests', labelpad=4)
    ax.set_ylim(0, 112)
    ax.set_yticks([0, 25, 50, 75, 100])
    twin.set_ylim(0, 1050)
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
        loc='upper left', bbox_to_anchor=(.028,.917), ncol=4, handlelength=1.2,
        handletextpad=.32, columnspacing=.8, borderaxespad=0)
    price = fig.add_axes([.637, .19, .338, .585])
    field(price)
    batch_axis(price)
    rows = sorted(DATA['bound'], key=lambda r: r['batch'])
    mid = [r['extra_ms_per_read_at_tie'] for r in rows]
    price.axhline(0, color=MUTED, lw=.8, ls=(0, (3, 2)))
    price.errorbar(range(5), mid,
                   yerr=[[r['extra_ms_per_read_at_tie']-r['db_lo95'] for r in rows],
                         [r['db_hi95']-r['extra_ms_per_read_at_tie'] for r in rows]],
                   fmt='D-', ms=4, lw=1.35, color=PURPLE, ecolor='#B298B0', capsize=3)
    price.set_ylim(-.25, 2.02)
    price.set_yticks([0, .5, 1, 1.5, 2], ['0','0.5','1.0','1.5','2.0'])
    price.set_ylabel('Added ms per SQL')
    fig.text(.637,.879,'Full fetch vs. two-read cap  ·  95% DB intervals',size=7.2)
    for ix, align in [(0,'left'), (4,'right')]:
        price.annotate(f'{mid[ix]:.3f}', (ix,mid[ix]), xytext=(
            5 if ix == 0 else -4,7), textcoords='offset points',
            ha=align, fontsize=7.3, color=PURPLE)
    write(fig, 'gpu-batching')


def engine_wan():
    fig = plt.figure(figsize=(7.12, 3.04))
    heading(fig,.018,.985,'a','Measured acquisition and scoring prices')
    heading(fig,.527,.985,'b','WAN service time by policy')
    ax = fig.add_axes([.083,.18,.382,.606])
    field(ax, 'both')
    ax.set_xscale('log')
    with (ROOT / 'figure-data' / 'bird-3070-prices.csv').open() as stream:
        bird = list(csv.DictReader(stream))
    cx = [float(r['c_X_ms']) for r in bird]
    cv = [float(r['c_V_ms']) for r in bird]
    ax.set_xlim(min(.12,min(cx)*.7),max(29,max(cx)*1.5))
    ax.set_ylim(min(30,min(cv)-6),max(65,max(cv)+6))
    ax.set_xticks([.2,.5,1,2,5,10,20],['0.2','0.5','1','2','5','10','20'])
    ax.xaxis.set_minor_locator(NullLocator())
    lower, upper = ax.get_ylim()
    ax.set_yticks([y for y in range(0,int(upper)+1,10) if y >= lower])
    ax.set_xlabel('SQL acquisition (ms / execution, log scale)')
    ax.set_ylabel('Verifier service (ms / score)')
    marks = {'U':('o',PURPLE), 'S':('s',GOLD), 'R':('^',RUST)}
    key = [Line2D([], [], ls='none',marker=s,mfc=c,mec=c,ms=5,label=label)
           for (s,c),label in zip(marks.values(),['Full fetch','Two-read cap','Zero-read R'])]
    fig.legend(handles=key,ncol=3,bbox_to_anchor=(.024,.903),loc='upper left',
               handlelength=.85,handletextpad=.35,columnspacing=.8,borderaxespad=0)
    offsets = {'SQLite':(5,-2,'left'), 'PG 1×':(4,-9,'left'),
               'PG 10×':(5,6,'left'), 'PG 50×':(1,15,'right'),
               'Duck 1×':(-3,7,'right'), 'Duck 10×':(-5,-10,'right'),
               'Duck 50×':(5,-3,'left'), 'Duck 250×':(6,-10,'center')}
    for r in DATA['engines']:
        name = r['environment']
        if name.startswith('SQLite'):
            label = 'SQLite'
        else:
            label = ('PG ' if name == 'pg' else 'Duck ') + r['workload'].split()[-1] + '×'
        x,y = r['cx_ms_per_sql'], r['cv_ms_per_candidate']
        marker,col = marks[r['measured_batch_winner']]
        ax.scatter([x],[y],s=39,marker=marker,c=col,edgecolor='white',linewidth=.55,zorder=4)
        dx,dy,ha = offsets[label]
        ax.annotate(label,(x,y),xytext=(dx,dy),textcoords='offset points',ha=ha,
                    fontsize=7.1,color=INK,zorder=5)
    for point in bird:
        postgres = point['engine'] == 'pg'
        title = 'BIRD PG' if postgres else 'BIRD Duck'
        winner = min(('R','S','U'), key=lambda a: float(point[a+'_mean_ms']))
        marker,color = marks[winner]
        x,y = float(point['c_X_ms']),float(point['c_V_ms'])
        ax.scatter(x,y,s=42,marker=marker,color=color,edgecolor=INK,linewidth=.8,zorder=6)
        ax.annotate(title,(x,y),xytext=(0,8 if postgres else -11),textcoords='offset points',
                    ha='center',fontsize=7.1,fontweight='bold',zorder=7)
    # One broken axis for the two serial full-fetch bars; both sections are linear.
    lo = fig.add_axes([.629,.18,.236,.604])
    hi = fig.add_axes([.879,.18,.113,.604],sharey=lo)
    lo.set_xlim(0,720)
    hi.set_xlim(1450,4010)
    lo.set_xticks([0,200,400,600])
    hi.set_xticks([1600,3000],['1,600','3,000'])
    for axis in (lo,hi):
        field(axis,'x')
        axis.set_ylim(-.68,10.48)
        axis.set_yticks([])
        axis.spines['left'].set_visible(False)
    lo.tick_params(axis='x',labelsize=6.8)
    hi.tick_params(axis='x',labelsize=6.6)
    positions = {1:[9.45,8.52,7.59,6.66,5.73],8:[3.53,2.60,1.67,.74,-.19]}
    ordering = ('R','S','U','SB','UB')
    labels = ('Zero-read R','Serial S','Serial U','Batch S','Batch U')
    lookup = {(r['clients'],r['policy']):r for r in DATA['wan']}
    for clients,yy in positions.items():
        lo.text(-.019,yy[0]+.68,f'{clients} client'+('s' if clients==8 else ''),
                transform=transforms.blended_transform_factory(lo.transAxes,lo.transData),
                ha='right',fontsize=7.2,weight='bold')
        for y,arm,label in zip(yy,ordering,labels):
            r=lookup[clients,arm]
            cursor=0
            for amount,col in [(r['scorer_and_queue_ms'],PURPLE),
                               (r['acquisition_ms'],GOLD),(r['other_selection_ms'],OTHER)]:
                for axis in (lo,hi):
                    axis.barh(y,amount,left=cursor,color=col,height=.56,linewidth=0)
                cursor+=amount
            assert abs(cursor-r['latency_ms'])<1e-6
            axtext=lo if cursor<720 else hi
            axtext.annotate(f'{cursor:,.0f}',(cursor,y),xytext=(2.4,0),textcoords='offset points',
                            ha='left',va='center',fontsize=6.8,color=INK)
            lo.text(-.028,y,label,va='center',ha='right',fontsize=7,
                    transform=transforms.blended_transform_factory(lo.transAxes,lo.transData))
    for axis in (lo,hi):
        axis.axhline(4.44,color=GRID,linewidth=.55)
    for axis,xx in ((lo,1),(hi,0)):
        axis.plot([xx-.012,xx+.012],[-.014,.014],transform=axis.transAxes,
                  color=MUTED,lw=.75,clip_on=False)
    fig.text(.811,.058,'Mean latency (ms)',ha='center',fontsize=8)
    fig.legend(handles=[Patch(facecolor=PURPLE,label='Verifier + wait'),
                        Patch(facecolor=GOLD,label='Acquisition'),
                        Patch(facecolor=OTHER,label='Other')],
               ncol=3,bbox_to_anchor=(.529,.905),loc='upper left',borderaxespad=0,
               handlelength=.8,handletextpad=.4,columnspacing=.86)
    write(fig,'engine-wan-regimes')


def service_exactness():
    fig = plt.figure(figsize=(7.12,2.95))
    heading(fig,.016,.986,'a','Fresh generation and cached serving')
    heading(fig,.513,.986,'b','Approximate stopping for result delivery')
    gen = DATA['generation']
    width = gen['total_ms']
    fig.text(.072,.823, f"Five fresh draws  ·  {width:.0f} ms per request",fontsize=7.6)
    share = fig.add_axes([.073,.746,.366,.056])
    share.set_xlim(0,100)
    share.set_ylim(0,1)
    share.axis('off')
    stages = [('Generation', 'generation_ms', PURPLE, .074, .704, 2),
              ('Verification', 'verification_ms', RUST, .275, .704, 2),
              ('SQL', 'sql_ms', GOLD, .074, .654, 3),
              ('Other', 'other_ms', OTHER, .275, .654, 2)]
    offset = 0
    for label, key, color, left, y, digits in stages:
        pct = 100 * gen[key] / width
        share.barh(.5, pct, left=offset, height=.8, color=color, linewidth=0)
        offset += pct
        fig.add_artist(Line2D([left], [y+.009], marker='s', markersize=4.1,
                              markeredgewidth=0, color=color, transform=fig.transFigure))
        fig.text(left+.009, y, f'{label}  {pct:.{digits}f}%', fontsize=7.1)
    assert abs(offset-100) < 1e-8
    curve = fig.add_axes([.073,.166,.367,.375])
    field(curve)
    batch_axis(curve)
    curve.set_ylim(8.2,25.1)
    curve.set_yticks([10,15,20,25])
    curve.set_ylabel('Requests / s')
    fig.text(.073,.594,'Cached candidates  ·  8 clients',fontsize=7.6)
    loads=sorted(DATA['load'],key=lambda r:r['B'])
    for arm, color, marker in [('G',PURPLE,'o'),('R',RUST,'s')]:
        curve.plot(range(5), [r[arm] for r in loads],marker=marker,color=color,ms=4.2,
                   lw=1.5,mfc='white' if arm=='R' else color)
        curve.annotate(arm,(4,loads[4][arm]),xytext=(4,1),textcoords='offset points',
                       color=color,fontsize=7.5,weight='bold')
    # Distinct encodings keep percent savings and absolute gold-label reversals separate.
    ax = fig.add_axes([.592,.166,.19,.62])
    flips=fig.add_axes([.822,.166,.151,.62],sharey=ax)
    for axis in (ax,flips):
        field(axis,'x')
        axis.spines['left'].set_visible(False)
        axis.set_ylim(-.5,7.75)
        axis.set_yticks([])
    ax.set_xlim(0,49)
    ax.set_xticks([0,20,40])
    ax.set_xlabel('Scores saved (%)')
    flips.set_xlim(-21.7,13.7)
    flips.set_xticks([-20,-10,0,10],['20','10','0','10'])
    flips.axvline(0, color=MUTED, lw=.7)
    flips.set_xlabel('Gold EX flips (count)')
    fig.text(.593,.865,'Nominal 5% disagreement on other databases',fontsize=7.2)
    flips.text(.2,1.015,'Harmed',ha='center',transform=flips.transAxes,color=RUST,fontsize=7)
    flips.text(.86,1.015,'Rescued',ha='center',transform=flips.transAxes,color=PURPLE,fontsize=7)
    lookup={(r['panel'],r['family']):r for r in DATA['approx']}
    groups=[('Spider',6.94,[6,5,4]),('BIRD',2.78,[1.95,.95,-.05])]
    for ds,top,ys in groups:
        row=lookup[ds,'exact']
        ax.text(-.37,top,f"{ds}  ·  {int(row['gold_n']):,} gold",fontsize=7.2,weight='bold',
                transform=transforms.blended_transform_factory(ax.transAxes,ax.transData))
        for y,code,title in zip(ys,('exact','topk','margin'),('Exact','Top-k','Margin')):
            r=lookup[ds,code]
            ax.text(-.04,y,title,ha='right',va='center',fontsize=7,
                    transform=transforms.blended_transform_factory(ax.transAxes,ax.transData))
            value=r['pct_saved']
            ax.barh(y,value,height=.49,color='#BD9FB8',linewidth=0)
            ax.annotate('0' if value==0 else f'{value:.1f}',(value,y),xytext=(2,0),
                        textcoords='offset points',ha='left',va='center',fontsize=6.9)
            harms,repairs=int(r['harm']),int(r['rescue'])
            flips.barh(y, -harms,height=.48,color=RUST)
            flips.barh(y,repairs,height=.48,color=PURPLE)
            if harms or repairs:
                flips.text(-harms+.5,y,str(harms),color='white',ha='left',va='center',fontsize=6.7)
                flips.text(repairs-.5,y,str(repairs),color='white',ha='right',va='center',fontsize=6.7)
            else:
                flips.plot(0,y,marker='o',ms=3.8,mfc='white',mec=MUTED,mew=.8)
    write(fig,'service-exactness')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT)
    OUTPUT = parser.parse_args().output
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context(STYLE):
        pairwise_certificates()
        gpu_batching()
        engine_wan()
        service_exactness()
