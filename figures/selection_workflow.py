"""Small diagrams.net to SVG renderer for Figure 2."""
import math
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
W, H = 480, 314
POINTS_PER_UNIT = .5
INK, MUTED = "#32292F", "#5D5056"
HAIR = "#CDBFC2"
APRICOT, OCHRE, OCHRE_LINE = "#FFF0D9", "#6C451C", "#BF8846"
ANS_BAND, PLUM = "#F8F3FA", "#634172"
SQL_BAND, RUST = "#FFF5F1", "#813D34"
WHITE = "#FFFFFF"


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
    ET.SubElement(svg, "title", id="svg-title")
    ET.SubElement(svg, "desc", id="svg-desc")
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
