"""Build Figure 2 from the GradeSQL ledger projection.

Run python3 selection_workflow.py next to main.tex, optionally with --output DIR.
The source is a native, uncompressed diagrams.net graph. The static and animated
SVGs use the same nodes, labels and connected edges. PDF export needs rsvg-convert
(from librsvg). After moving existing objects in diagrams.net, --from-drawio FILE
renders the edited graph. The original slots in the ledger are zero-based.
"""
import argparse
import json
import math
import os
import subprocess
import xml.etree.ElementTree as ET
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEM = "selection-workflow"
W, H = 480, 314
POINTS_PER_UNIT = .5
INK, MUTED = "#32292F", "#5D5056"
HAIR = "#CDBFC2"
APRICOT, OCHRE, OCHRE_LINE = "#FFF0D9", "#6C451C", "#BF8846"
ANS_BAND, PLUM = "#F8F3FA", "#634172"
SQL_BAND, RUST = "#FFF5F1", "#813D34"
WHITE = "#FFFFFF"


def verified_sequence():
    data = json.loads((HERE / "figure-data/selection-workflow.json").read_bytes())
    slots = data["slot_keys"]
    keys = list(dict.fromkeys(slots))
    scores = {int(k): v for k, v in data["scores_by_key"].items()}
    evidence = data["results_by_text"]
    assert data["q"] == 1453 and data["family"] == "real_estate_rentals"
    assert len(slots) == 8 and len(keys) == len(evidence) == 7
    assert len({e["result"] for e in evidence}) == 1
    assert all(e["rows"] == 1 and e["stable"] and e["conservative"] for e in evidence)
    # To make an unknown key win, set it to its upper bound and all other
    # unknowns to their lower bounds. Enumerating corners therefore suffices.
    trace = []
    for count in range(len(keys) + 1):
        visible = {k: scores[k] for k in keys[:count]}
        free = keys[count:]
        winners = set()
        for ends in product((0., 1.), repeat=len(free)):
            complete = {**visible, **dict(zip(free, ends))}
            winners.add(max(range(len(slots)), key=lambda i: (complete[slots[i]], -i)))
        if len(winners) == 1:
            break
        key = keys[count]
        trace.append((slots.index(key) + 1, scores[key]))
    observed = data["observed"]
    assert observed["result_paid"] == observed["strict_result_paid"] == 0
    assert observed["result_slot"] == 0 and len(trace) == observed["text_paid"] == 3
    winner = next(iter(winners))
    assert winner == observed["text_slot"] == observed["reference_slot"] == 2
    assert observed["full_v"] == len(keys)
    letters = [chr(ord("A") + keys.index(key)) for key in slots]
    return letters, trace, observed["result_slot"] + 1, winner + 1


def n(value):
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def attrs(**kw):
    return {k: str(v) for k, v in kw.items()}


class Graph:
    def __init__(self):
        self.file = ET.Element("mxfile", host="app.diagrams.net", type="device")
        diagram = ET.SubElement(self.file, "diagram", id="gradesql-trace", name="GradeSQL scoring trace")
        model = ET.SubElement(diagram, "mxGraphModel", grid="0", guides="1", tooltips="1",
                              connect="1", arrows="1", fold="0", page="1", pageScale="1",
                              pageWidth=n(W), pageHeight=n(H), background=WHITE)
        self.root = ET.SubElement(model, "root")
        ET.SubElement(self.root, "mxCell", id="0")
        ET.SubElement(self.root, "mxCell", id="1", parent="0")

    def node(self, key, x, y, w, h, shape="rectangle", fill="none", stroke="none", sw=1.5,
             radius=0, parent="1", value="", **extras):
        style = dict(shape=shape, fillColor=fill, strokeColor=stroke, strokeWidth=sw,
                     rounded=int(bool(radius)), absoluteArcSize=1, arcSize=2 * radius,
                     html=0, whiteSpace="nowrap", fontFamily="Arial", fontColor=INK,
                     spacing=0, align="center", verticalAlign="middle", collapsible=0)
        style.update(extras)
        cell = ET.SubElement(self.root, "mxCell", id=key, parent=parent, value=value, vertex="1",
                             style=";".join(f"{a}={b}" for a, b in style.items()) + ";")
        ET.SubElement(cell, "mxGeometry", {"as": "geometry", **attrs(x=x, y=y, width=w, height=h)})
        return key

    def group(self, key, x, y, w, h, parent="1"):
        return self.node(key, x, y, w, h, "group", parent=parent)

    def label(self, key, x, y, w, h, value, size=18, bold=False, color=INK, align="left", parent="1"):
        return self.node(key, x, y, w, h, "text", parent=parent, value=value, fontSize=size,
                         fontStyle=int(bold), fontColor=color, align=align)

    def edge(self, key, src, dst, a, b, *, points=(), color=MUTED, dash=False, sw=2,
             value="", dy=0, size=16.5, bg=WHITE, bold=False, head=True):
        style = f"edgeStyle=none;rounded=0;html=0;endArrow={'blockThin' if head else 'none'};endFill=1;endSize=8;"
        style += (f"strokeColor={color};strokeWidth={sw};dashed={int(dash)};dashPattern=4 3;"
                  f"exitX={n(a[0])};exitY={n(a[1])};exitPerimeter=0;"
                  f"entryX={n(b[0])};entryY={n(b[1])};entryPerimeter=0;"
                  f"fontFamily=Arial;fontSize={size};fontColor={color};fontStyle={int(bold)};"
                  f"labelBackgroundColor={bg};align=center;verticalAlign=middle;")
        edge = ET.SubElement(self.root, "mxCell", id=key, source=src, target=dst, value=value,
                             parent="1", edge="1", style=style)
        geom = ET.SubElement(edge, "mxGeometry", {"as": "geometry", "relative": "1"})
        if points:
            arr = ET.SubElement(geom, "Array", {"as": "points"})
            for x, y in points:
                ET.SubElement(arr, "mxPoint", attrs(x=x, y=y))
        if dy:
            ET.SubElement(geom, "mxPoint", {"as": "offset", **attrs(x=0, y=dy)})


def graphic():
    letters, trace, answer_slot, sql_slot = verified_sequence()
    g = Graph()

    # Each SQL cell and message is an editable, independently selectable
    # native object. Message endpoints are anchored to the actor lifelines.
    sample = g.node("case-evidence", 1, 1, 478, 55, fill="#FFFAF2", stroke=OCHRE_LINE, sw=1.3, radius=5)
    g.label("case-counts", 10, 2, 282, 22, f"{len(letters)} slots · {len(set(letters))} distinct SQL texts",
            size=16.5, bold=True, parent=sample)
    g.label("case-id", 300, 2, 167, 22, "Spider rental Q1453", size=15, color=MUTED,
            align="right", parent=sample)
    strip = g.group("ordered-texts", 11, 26, 224, 22, sample)
    for i, letter in enumerate(letters):
        repeated = letters.count(letter) > 1
        g.node(f"slot-{i+1}", 28*i, 0, 28, 22, parent=strip, value=letter, fontStyle=1,
               fontSize=16, fontColor=OCHRE if repeated else MUTED, fill=APRICOT if repeated else WHITE,
               stroke=OCHRE_LINE if repeated else HAIR, sw=1)
    row = g.label("row-count", 286, 25, 175, 24, "1 shared result row", size=16, bold=True,
                  color=OCHRE, align="center", parent=sample)
    g.edge("shared-row", strip, row, (1, .5), (0, .5), color=OCHRE, sw=1.5)

    # Both colored bands start from the common cache and fixed slot priority.
    g.node("answer-band", 1, 91, 478, 52, fill=ANS_BAND, radius=5)
    g.node("sql-band", 1, 149, 478, 136, fill=SQL_BAND, radius=5)
    actor_y, actor_height = 64, 215
    for who, cx, w, name in (("client", 52, 86, "Client"), ("selector", 225, 95, "Selector"),
                             ("verifier", 432, 85, "Verifier")):
        actor = g.group(who, cx-w/2, actor_y, w, actor_height)
        g.node(who+"-lifeline", w/2-.01, 21, .02, actor_height-21, "line",
               stroke=HAIR, sw=1.4, parent=actor, direction="south", dashed=1, dashPattern="3 3")
        g.node(who+"-head", 0, 0, w, 22, fill=WHITE, stroke=HAIR, sw=1, radius=4, parent=actor,
               value=name, fontSize=16.5, fontStyle=1)

    def message(key, source, target, y, label, fill, color, *, reply=False):
        at = (.5, (y-actor_y)/actor_height)
        g.edge(key, source, target, at, at, color=color, dash=reply, sw=1.6, value=label,
               size=15.5, bg=fill, bold=reply)

    g.label("answer-mode", 54, 96, 169, 23, "Same answer", 18, True, PLUM, "center")
    g.label("answer-score-count", 231, 96, 196, 23, "0 paid scores", 17, True, PLUM, "center")
    message("answer-delivery", "selector", "client", 129, f"Return slot {answer_slot}", ANS_BAND, PLUM)

    g.label("sql-mode", 54, 156, 169, 23, "Same SQL text", 18, True, RUST, "center")
    g.label("sql-score-count", 54, 178, 169, 22, f"{len(trace)} paid scores", 16.5, False, RUST, "center")
    for i, (slot, score) in enumerate(trace):
        y = 161 + 40*i
        message(f"request-{i+1}", "selector", "verifier", y, f"Score slot {slot}", SQL_BAND, RUST)
        message(f"reply-{i+1}", "verifier", "selector", y+17, f"{score:g}", SQL_BAND, RUST, reply=True)
    message("sql-delivery", "selector", "client", 273, f"Return slot {sql_slot}", SQL_BAND, RUST)
    g.label("tie-rule", 2, 291, 475, 21, "The first slot to score 1 wins even if later slots tie.",
            size=15.5, color=MUTED)
    return g.file


def styles(cell):
    return dict(item.split("=", 1) for item in cell.get("style", "").split(";") if "=" in item)


def export_svg(mxfile, animate=False):
    model = mxfile.find(".//mxGraphModel")
    cells = {c.get("id"): c for c in model.find("root").findall("mxCell")}
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", version="1.1",
                     width=f"{n(float(model.get('pageWidth'))*POINTS_PER_UNIT)}pt",
                     height=f"{n(float(model.get('pageHeight'))*POINTS_PER_UNIT)}pt",
                     viewBox=f"0 0 {model.get('pageWidth')} {model.get('pageHeight')}",
                     role="img", attrib={"aria-labelledby": "svg-title svg-desc"})
    ET.SubElement(svg, "title", id="svg-title").text = "GradeSQL scoring trace for Spider rental question 1453"
    ET.SubElement(svg, "desc", id="svg-desc").text = (
        "Eight ordered candidate slots contain seven distinct SQL texts. All return the same "
        "single row. Answer preservation returns slot 1 "
        "without scoring. Text preservation returns slot 3 after verifier scores of 0, 0 and 1 for slots 1 through 3.")
    ET.SubElement(svg, "rect", width="100%", height="100%", fill=WHITE)
    children = {}
    for cell in cells.values():
        children.setdefault(cell.get("parent"), []).append(cell)
    tracks = {}

    def coord(cell):
        geo = cell.find("mxGeometry")
        x, y, w, h = [float(geo.get(c, "0")) for c in ("x", "y", "width", "height")]
        parent = cells.get(cell.get("parent"))
        if parent is not None and parent.get("vertex") == "1":
            px, py, _, _ = coord(parent)
            x, y = x+px, y+py
        return x, y, w, h

    def point(cell, s, prefix):
        x, y, w, h = coord(cell)
        return x+w*float(s[prefix+"X"]), y+h*float(s[prefix+"Y"])

    def txt(p, x, y, msg, size, bold, color, align="center", bg=None):
        anchor = {"left": "start", "center": "middle", "right": "end"}[align]
        options = {"text-anchor": anchor, "font-family": "Arial, Helvetica, sans-serif",
                   "font-weight": "bold" if bold else "normal", "font-size": str(size)}
        # A backing rectangle for in-line edge labels reproduces mxGraph's label
        # fill in PDF as well. It does not depend on a viewer's paint-order support.
        if bg:
            factors = {"1": .57, "0": .57, "Score slot 1": 4.86, "Score slot 2": 4.86,
                       "Score slot 3": 4.86, "Return slot 1": 5.38, "Return slot 3": 5.38}
            tw = (factors.get(msg, .49*len(msg))*float(size))+11
            ET.SubElement(p, "rect", attrs(x=n(x-tw/2), y=n(y-float(size)*.51), width=n(tw),
                                         height=n(float(size)*1.04), fill=bg))
        ET.SubElement(p, "text", x=n(x), y=n(y+float(size)*.34), fill=color, **options).text = msg

    def render(cell, group):
        s = styles(cell)
        ident = cell.get("id")
        item = ET.SubElement(group, "g", id=ident)
        if cell.get("vertex") == "1":
            x, y, w, h = coord(cell)
            sh = s["shape"]
            fill, stroke = s["fillColor"], s["strokeColor"]
            paint = {"fill": fill, "stroke": stroke, "stroke-width": s["strokeWidth"]}
            if sh == "rectangle":
                ET.SubElement(item, "rect", x=n(x), y=n(y), width=n(w), height=n(h),
                              rx=n(float(s["arcSize"])/2) if s.get("rounded") == "1" else "0", **paint)
            elif sh == "ellipse":
                ET.SubElement(item, "ellipse", cx=n(x+w/2), cy=n(y+h/2), rx=n(w/2), ry=n(h/2), **paint)
            elif sh == "line":
                ET.SubElement(item, "line", x1=n(x+w/2), x2=n(x+w/2), y1=n(y), y2=n(y+h),
                              attrib={"stroke-dasharray": "4 4"}, **paint)
            elif sh == "cylinder3":
                ry = float(s["size"])
                path = (f"M {x} {y+ry} a {w/2} {ry} 0 0 1 {w} 0 v {h-2*ry} "
                        f"a {w/2} {ry} 0 0 1 {-w} 0 z M {x} {y+ry} a {w/2} {ry} 0 0 0 {w} 0")
                ET.SubElement(item, "path", d=path, **paint)
            elif sh not in ("text", "group"):
                raise ValueError(f"Unsupported native shape {sh} in {ident}; use diagrams.net's PDF export.")
            if cell.get("value"):
                align = s["align"]
                px = x + {"left": 0, "center": w/2, "right": w}[align]
                txt(item, px, y+h/2, cell.get("value"), s["fontSize"], s["fontStyle"]=="1", s["fontColor"], align)
            for child in children.get(ident, []):
                render(child, item)
        elif cell.get("edge") == "1":
            src = point(cells[cell.get("source")], s, "exit")
            dst = point(cells[cell.get("target")], s, "entry")
            geo = cell.find("mxGeometry")
            way = [(float(pt.get("x")), float(pt.get("y"))) for pt in geo.findall("Array/mxPoint")]
            pts = [src, *way, dst]
            color = s["strokeColor"]
            track = "M " + " L ".join(f"{n(x)} {n(y)}" for x, y in pts)
            tracks[ident] = track
            paint = {"fill": "none", "stroke": color, "stroke-width": s["strokeWidth"],
                     "stroke-linejoin": "round"}
            if s["dashed"] == "1":
                paint["stroke-dasharray"] = "6 5"
            if s["endArrow"] != "none":
                x, y = dst
                dx, dy = x-pts[-2][0], y-pts[-2][1]
                length = math.hypot(dx, dy)
                dx, dy = dx/length, dy/length
                base = x-8*dx, y-8*dy
                a = base[0]-3.6*dy, base[1]+3.6*dx
                b = base[0]+3.6*dy, base[1]-3.6*dx
                ET.SubElement(item, "polygon", points=" ".join(f"{n(u)},{n(v)}" for u,v in (a,dst,b)), fill=color)
                pts[-1] = base
            ET.SubElement(item, "polyline", points=" ".join(f"{n(u)},{n(v)}" for u,v in pts), **paint)
            if cell.get("value"):
                offset = geo.find("mxPoint[@as='offset']")
                dy = float(offset.get("y")) if offset is not None else 0
                midx, midy = (src[0]+dst[0])/2, (src[1]+dst[1])/2 + dy
                txt(item, midx, midy, cell.get("value"), s["fontSize"], s["fontStyle"]=="1", color,
                    bg=s["labelBackgroundColor"] if dy == 0 else None)

    for cell in children["1"]:
        render(cell, svg)
    if animate:
        # The static labels remain visible. Only one travelling dot is shown
        # during each event. A pause separates the two independent contracts.
        style = ET.SubElement(svg, "style")
        style.text = "@media (prefers-reduced-motion: reduce) { #message-playback { display: none } }"
        overlay = ET.SubElement(svg, "g", id="message-playback", attrib={"pointer-events": "none"})
        events = ["answer-delivery", "request-1", "reply-1", "request-2", "reply-2",
                  "request-3", "reply-3", "sql-delivery"]
        times = [0.4, 2.3, 3.35, 4.4, 5.45, 6.5, 7.55, 8.65]
        period = 11.0
        for i, (key, start) in enumerate(zip(events, times)):
            start_t, end_t = start/period, (start+.84)/period
            t = f"0;{n(start_t)};{n(end_t)};1"
            dot = ET.SubElement(overlay, "circle", r="4.5", fill=PLUM if i==0 else RUST, opacity="0",
                                stroke=WHITE, attrib={"stroke-width": "1.5"})
            ET.SubElement(dot, "animateMotion", path=tracks[key], keyTimes=t, keyPoints="0;0;1;1",
                          calcMode="linear", dur=f"{period}s", repeatCount="indefinite")
            ET.SubElement(dot, "animate", attributeName="opacity", values="0;1;0;0", keyTimes=t,
                          calcMode="discrete", dur=f"{period}s", repeatCount="indefinite")
    return svg


def write_xml(root, path):
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def draw(directory, existing=None):
    directory.mkdir(parents=True, exist_ok=True)
    if existing:
        graph = ET.parse(existing).getroot()
    else:
        graph = graphic()
        write_xml(graph, directory / f"{STEM}.drawio")
    for suffix, animated in [("", False), ("-animated", True)]:
        write_xml(export_svg(graph, animated), directory / f"{STEM}{suffix}.svg")
    subprocess.run(["rsvg-convert", "--format=pdf", "-o", str(directory / f"{STEM}.pdf"),
                    str(directory / f"{STEM}.svg")], check=True,
                   env={**os.environ, "SOURCE_DATE_EPOCH": "946684800"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE)
    parser.add_argument("--from-drawio", type=Path, help="Render an edited, uncompressed native diagram.")
    opts = parser.parse_args()
    draw(opts.output, opts.from_drawio)
