# Academic Figure Skill Asset Confirmation (verified against assets/figures/)
# (a) Ordered comparisons → cross-type inherit (BarAblation annotations) → param inherit
# (b) Paired changes in judge calls → cross-type inherit (BarAblation, GroupedBarChart) → param inherit
# (c) Paired changes in mean and p99 → cross-type inherit (BarComparison, GroupedBarChart) → param inherit
# (d) Observed pair durations → cross-type inherit (BarAblation annotations, GroupedBarChart) → param inherit
# (e) Entry group contrast → cross-type inherit (BarComparison, GroupedBarChart) → param inherit
# The quantitative panels need signed paired changes for each setting.
# Source: TingxiYu/academic-figure-skill at 1df9940dd01ac939f072b12fe28d6353b79b90f9.
# Baselines below are Apache-2.0. Original transformations and paired layouts by He Xiao.

# Academic Figure Skill Typography Baseline — COPY VERBATIM, place at TOP of script
import matplotlib as mpl
mpl.rcParams.update({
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
})

# Academic Figure Skill Nature/Cell/Science Color Palette -- COPY VERBATIM
CATEGORICAL = ["#2166AC", "#B2182B", "#1B7837", "#F1A340", "#762A83", "#666666"]
CATEGORICAL_EXTENDED = [
    "#2166AC", "#B2182B", "#1B7837", "#F1A340", "#762A83", "#666666",
    "#4393C3", "#D6604D", "#5AAE61", "#B35806", "#9970AB", "#999999",
]
DIVERGING   = ["#2166AC", "#F7F7F7", "#B2182B"]
SEQUENTIAL  = ["#F7FBFF", "#6BAED6", "#08306B"]
ACCENT_RED  = "#B2182B"
GREY        = "#999999"
BLACK       = "#222222"

# Academic Figure Skill Export Baseline — COPY VERBATIM
mpl.rcParams.update({
    "pdf.fonttype": 42,         # TrueType font embedding
    "svg.fonttype": "none",     # editable text in SVG
    "savefig.bbox": "tight",    # trim whitespace
    "savefig.dpi": 300,
})

def save_cns_figure(fig, filename):
    """Standard Academic Figure Skill export: vector PDF + 300dpi PNG preview."""
    fig.savefig(f"{filename}.pdf", bbox_inches="tight", dpi=300)
    fig.savefig(f"{filename}.png", bbox_inches="tight", dpi=300)

import argparse
import csv
import os
from pathlib import Path
import math

mpl.use("Agg")
from matplotlib.pyplot import figure, close

os.environ["SOURCE_DATE_EPOCH"] = "1796083200"
# Portable fallbacks preserve the order of the three preferred fonts.
mpl.rcParams["font.sans-serif"] += list(mpl.rcParamsDefault["font.sans-serif"])
mpl.rcParams["savefig.pad_inches"] = 0.005
mpl.rcParams["svg.hashsalt"] = "selection-orders-v1"

# Layout risks at column size: long negative values, rate labels and overlapping
# marks near zero. Reserve outside gutters and print numbers away from the segment.
# DIVERGING = [blue, neutral, red] defines the endpoints. Direct labels and
# distinct shapes identify each series without relying on color.
BLUE, _, RED = DIVERGING
MM_PER_INCH = 25.4
fig_width_mm = 89
POINTS = fig_width_mm * 72 / MM_PER_INCH
# The three explicit figsize widths are exactly 89 mm in inches for static figure QA.


def inputs(path, mode):
    with path.open(encoding="utf-8",newline="") as f:
        rows=list(csv.DictReader(f))
    x,y = ("order_pct","contract_pct") if mode=="mixed" else ("mean_pct","p99_pct")
    if mode=="bygroups":
        x,y="two_change_pct","three_plus_change_pct"
    assert len(rows)==8
    assert len({(r["judge"], r["k"], r.get("rate")) for r in rows})==8
    for r in rows:
        a,b = float(r[x]),float(r[y])
        assert math.isfinite(a) and math.isfinite(b) and a<b
        if mode=="mixed":
            assert int(r["lists"])==751 and -41<a<b<0
            pairs=[("source_R","loss_R"),("source_R","source_G")]
        elif mode=="bygroups":
            assert (int(r["two_questions"]),int(r["three_plus_questions"]))==(22,45)
            assert (int(r["two_requests"]),int(r["three_plus_requests"]))==(198,405)
            assert -41<a<-29 and -10<b<10
            pairs=[(name+"_loss_ms",name+"_priority_ms") for name in ("two","three_plus")]
        else:
            assert int(r["deliveries"])==1188 and -11<a<0<b<9
            pairs=[(k+"_loss_ms",k+"_cross_loss_ms") for k in ("mean","p99")]
        for pct,(base,alt) in zip([a,b],pairs):
            u,v=float(r[base]),float(r[alt])
            assert min(u,v)>0 and abs(100*(v-u)/u-pct)<1e-6
        r["a"],r["b"]=a,b
    return rows


def paired(path, mode, out):
    rows=inputs(path,mode)
    mixed = mode=="mixed"
    fig=figure(figsize=(3.5039370078740157, 2.03))
    ax=fig.add_axes((0,0,1,1))
    ax.set(xlim=(0,POINTS),ylim=(0,146))
    ax.set_axis_off()
    header=140
    rate_x=65
    left,right=(67,234) if mixed else (82,238)
    low,high=(-41,0) if mixed else (-11,10)
    ticks=range(-40,1,10) if mixed else range(-10,11,5)
    if mode=="bygroups":
        left,right,low,high=97,229,-41,10
        ticks=range(-40,11,10)
    def pos(x):
        return left+(x-low)/(high-low)*(right-left)
    def label(x,y,text,align="center",color=BLACK,bold=False,size=8.3):
        return ax.text(x,y,text,ha=align,va="center",color=color,
                       weight="bold" if bold else "normal",fontsize=size,
                       bbox=dict(facecolor="white",edgecolor="none",pad=0.3))
    def point(x,y,idx):
        color=(BLUE,RED)[idx]
        ax.scatter([x],[y],marker=("o","D")[idx],s=(4.2**2,4.0**2)[idx],
                   linewidths=(0.6,1.05)[idx],edgecolors=color,
                   facecolors=(BLUE,"white")[idx],zorder=4)
    label(1,header,"Judge","left",bold=True)
    label(34,header,"k",bold=True)
    if not mixed:
        label(rate_x,header,"Rate","right",bold=True)
    legend={"mixed":[(67,"Change order"),(160,"Change output")],
            "bygroups":[(90,"2 groups"),(177,"3+ groups")]}
    for idx,(x,title) in enumerate(legend[mode]):
        point(x,header,idx)
        label(x+6,header,title,"left",(BLUE,RED)[idx],bold=True)
    ax.plot([1,POINTS-1],[133,133],lw=0.6,color=GREY)
    for tick in ticks:
        x=pos(tick)
        ax.plot([x,x],[26,132],color=GREY,alpha=0.8 if tick==0 else 0.3,
                linewidth=0.7 if tick==0 else 0.5,linestyle="-" if tick==0 else (0,(2,2)))
        label(x,17.5,str(tick).replace("-","−"),size=7.8)
    for i,row in enumerate(rows):
        y=125.5-i*13.25
        focus=row["judge"]=="14B" and row["k"]=="2" and (mixed or float(row["rate"])>3)
        label(1,y,row["judge"],"left",bold=focus)
        label(34,y,row["k"],bold=focus)
        if not mixed:
            label(rate_x,y,f"{float(row['rate']):.2f}","right",bold=focus)
        a,b=row["a"],row["b"]
        ax.plot([pos(a),pos(b)],[y,y],color="#B4BCC4",lw=1.0,solid_capstyle="butt")
        for idx,(v,dx,align) in enumerate([(a,-5,"right"),(b,5,"left")]):
            point(pos(v),y,idx)
            if not focus:
                continue
            txt=f"{v:+.1f}".replace("-","−")
            label(pos(v)+dx,y,txt,align,(BLUE,RED)[idx],size=8.2)
    metric={"mixed":"judge calls","bygroups":"mean latency"}[mode]
    label((left+right)/2,5.5,"Change in "+metric+" (%)",size=8.4)
    fig.canvas.draw()
    renderer=fig.canvas.get_renderer()
    boxes=[t.get_window_extent(renderer) for t in ax.texts]
    assert abs(fig.get_figwidth()*MM_PER_INCH-fig_width_mm)<1e-8
    assert all(fig.bbox.contains(*pt) for box in boxes for pt in box.get_points())
    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes[:i]):
            assert not a.overlaps(b), (ax.texts[i].get_text(),ax.texts[j].get_text(),a.bounds,b.bounds)
    save_cns_figure(fig,out/mode)
    close(fig)


def tail_intervals(path, out):
    rows = inputs(path, "tail")
    fig = figure(figsize=(3.5039370078740157, 2.03))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set(xlim=(0, POINTS), ylim=(0, 146))
    ax.set_axis_off()

    def label(x, y, title, align="right", color=BLACK, bold=False, size=8.3):
        ax.text(x, y, title, ha=align, va="center", color=color, fontsize=size,
                weight="bold" if bold else "normal")

    def pos(ms):
        return 131 + (ms + 180) / 530 * 116

    label(1, 140, "Judge", "left", bold=True)
    label(34, 140, "k", "center", bold=True)
    label(64, 140, "Rate", bold=True)
    label(94, 140, "Mean", color=BLUE, bold=True)
    label(123, 140, "p99", color=RED, bold=True)
    label(189, 140, "p99 and 95% interval", "center", bold=True)
    ax.plot([1, POINTS-1], [133, 133], lw=0.6, color=GREY)
    for tick in (-150, 0, 150, 300):
        x = pos(tick)
        ax.plot([x, x], [26, 132], color=GREY, alpha=0.8 if tick == 0 else 0.3,
                linewidth=0.7 if tick == 0 else 0.5, linestyle="-" if tick == 0 else (0, (2, 2)))
        label(x, 17.5, str(tick).replace("-", "−"), "center", size=7.8)
    for i, r in enumerate(rows):
        y = 125.5 - i * 13.25
        focus = r["judge"] == "14B" and r["k"] == "2" and float(r["rate"]) > 3
        lo, d, hi = [float(r[f]) for f in ("question_low", "difference_ms", "question_high")]
        mean = float(r["mean_cross_loss_ms"]) - float(r["mean_loss_ms"])
        assert -180 < lo < d < hi < 350 and mean < 0
        assert abs(float(r["p99_cross_loss_ms"]) - float(r["p99_loss_ms"]) - d) < 1e-5
        label(1, y, r["judge"], "left", bold=focus)
        label(34, y, r["k"], "center", bold=focus)
        label(64, y, f"{float(r['rate']):.2f}", bold=focus)
        label(94, y, f"{mean:+.1f}".replace("-", "−"), color=BLUE, size=8.0)
        label(123, y, f"{d:+.1f}", color=RED, size=8.0)
        ax.plot([pos(lo), pos(hi)], [y, y], color=RED, lw=0.95, marker="|", markersize=4.1)
        ax.scatter([pos(d)], [y], marker="D", s=4.0**2, linewidths=1.05, edgecolors=RED,
                   facecolors="white", zorder=4)
    label(POINTS / 2, 5.5, "Change in latency (ms)", "center", size=8.4)
    fig.canvas.draw()
    boxes = [t.get_window_extent(fig.canvas.get_renderer()) for t in ax.texts]
    assert abs(fig.get_figwidth() * MM_PER_INCH - fig_width_mm) < 1e-8
    assert all(fig.bbox.contains(*pt) for box in boxes for pt in box.get_points())
    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes[:i]):
            assert not a.overlaps(b), (ax.texts[i].get_text(), ax.texts[j].get_text())
    save_cns_figure(fig, out / "tail")
    close(fig)


def example(path,out):
    """The two direct labels mark the earliest safe call for each output."""
    with path.open(encoding="utf-8",newline="") as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==6 and all(r["qid"]=="837" and r["k"]=="1" for r in rows)
    assert [i for i,r in enumerate(rows) if r["stop_R"]=="1"]==[1,5]
    assert [i for i,r in enumerate(rows) if r["stop_G"]=="1"]==[1,3]
    assert [i for i,r in enumerate(rows) if r["skip"]=="1"]==[2]
    assert [(r["wins"],r["loses"]) for r in rows]==[("A","B"),("A","C"),("B","C"),
                                                      ("A","C"),("B","C"),("A","B")]
    fig=figure(figsize=(3.5039370078740157, 1.13))
    ax=fig.add_axes((0,0,1,1))
    ax.set(xlim=(0,POINTS),ylim=(0,81))
    ax.set_axis_off()
    def text(x,y,s,color=BLACK,align="center",bold=False):
        ax.text(x,y,s,ha=align,va="center",fontsize=8.3,color=color,weight="bold" if bold else "normal")
    centers=[69,142,215]
    text(1,75,"Order",align="left",bold=True)
    for i,x in enumerate(centers,1):
        text(x,75,"Call "+str(i),bold=True)
    ax.plot([1,POINTS-1],[68,68],lw=0.6,color=GREY)
    ax.plot([1,POINTS-1],[34.5,34.5],lw=0.45,color="#C8CED3")
    for i,r in enumerate(rows):
        x=centers[i%3]
        y=58-(i//3)*33.5
        if i%3==0:
            text(1,y,r["order"],align="left")
        if r["skip"]=="1":
            text(x,y,"Skipped","#666666")
            continue
        text(x,y,r["wins"]+" beats "+r["loses"])
        for contract,mark,color,name in [("G","D",RED,"Rows"),("R","o",BLUE,"SQL")]:
            if int(r["stop_"+contract]):
                both=int(r["stop_R"]) and int(r["stop_G"])
                dx=(-19 if contract=="G" else 19) if both else 0
                ax.scatter([x+dx-10],[y-13],marker=mark,s=16,edgecolors=color,
                           facecolors="white" if mark=="D" else color,linewidths=1)
                text(x+dx-4.8,y-13,name,color,align="left",bold=True)
    fig.canvas.draw()
    renderer=fig.canvas.get_renderer()
    boxes=[t.get_window_extent(renderer) for t in ax.texts]
    assert abs(fig.get_figwidth()*MM_PER_INCH-fig_width_mm)<1e-8
    assert all(fig.bbox.contains(*pt) for box in boxes for pt in box.get_points())
    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes[:i]):
            assert not a.overlaps(b), (ax.texts[i].get_text(),ax.texts[j].get_text(),a.bounds,b.bounds)
    save_cns_figure(fig,out/"example")
    close(fig)



def delayed(path, out):
    """Measured two-prompt intervals. Equal scales retain variation in service durations."""
    with path.open(encoding="utf-8",newline="") as f:
        data = list(csv.DictReader(f))
    assert len(data)==14
    fig=figure(figsize=(3.5039370078740157,1.39))
    ax=fig.add_axes((0,0,1,1))
    ax.set(xlim=(0,POINTS),ylim=(0,100))
    ax.set_axis_off()
    def time_x(ms):
        return 5 + (POINTS-11)*float(ms)/1375
    text_boxes=[]
    def label(x,y,s,ha="center",color=BLACK,bold=False,sz=8):
        return ax.text(x,y,s,ha=ha,va="center",fontsize=sz,color=color,
                       weight="bold" if bold else "normal")
    for order,y in (("Losses",77),("Cross+Losses",44)):
        rows=[r for r in data if r["order"]==order]
        assert [i+1 for i,r in enumerate(rows) if r["within"]=="1"] == ([2] if y==77 else [10])
        finish=float(rows[-1]["delivery_ms"])
        label(time_x(0),y+14,order,"left",bold=True,sz=8.3)
        label(time_x(finish),y+14,f"{finish:,.0f} ms","right",color=RED,bold=True,sz=8.3)
        prior = 0
        for i,r in enumerate(rows,1):
            lo,hi = float(r["start_ms"]),float(r["end_ms"])
            assert prior<=lo<hi<finish and float(r["delivery_ms"])==finish
            assert int(r["position"])==i
            first,last=time_x(lo),time_x(hi)
            inside=r["within"]=="1"
            assert inside==(r["pair"]=="BC")
            ax.barh(y,last-first,left=first,height=14,color=RED if inside else "#DCEAF6",
                    linewidth=0.65,edgecolor="white")
            t=label((first+last)/2,y,r["pair"],color="white" if inside else BLACK,
                    bold=inside,sz=7.1)
            text_boxes.append((t,first,last))
            prior=hi
    ax.plot([time_x(0),time_x(1360)],[31,31],color=GREY,lw=0.6)
    for mark in (0,300,600,900,1200):
        x=time_x(mark)
        ax.plot([x,x],[31,28],color=GREY,lw=0.6)
        label(x,21,f"{mark:,}",sz=7.4)
    label(POINTS/2,6,"Time since scheduled arrival (ms)",sz=8)
    fig.canvas.draw()
    renderer=fig.canvas.get_renderer()
    boxes=[t.get_window_extent(renderer) for t in ax.texts]
    assert abs(fig.get_figwidth()*MM_PER_INCH-fig_width_mm)<1e-8
    assert all(fig.bbox.contains(*pt) for box in boxes for pt in box.get_points())
    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes[:i]):
            assert not a.overlaps(b), (ax.texts[i].get_text(),ax.texts[j].get_text(),a.bounds,b.bounds)
    for txt,lo,hi in text_boxes:
        box=txt.get_window_extent(renderer)
        assert box.width < ax.transData.transform((hi-lo,0))[0],txt.get_text()
    save_cns_figure(fig,out/"delayed")
    close(fig)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Draw all five paper figures from run.py output.")
    parser.add_argument("paper",type=Path,help="results/paper")
    parser.add_argument("--output",type=Path,default=Path("plots"))
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    example(args.paper/"example.csv",args.output)
    delayed(args.paper/"delayed.csv",args.output)
    tail_intervals(args.paper/"tail.csv",args.output)
    for mode in ("mixed","bygroups"):
        paired(args.paper/(mode+".csv"),mode,args.output)
