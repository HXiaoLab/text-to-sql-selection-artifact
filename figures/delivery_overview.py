"""Build the editable delivery overview and its static vector exports.

Run python3 delivery_overview.py alongside selection_workflow.py. An edited,
uncompressed diagram can be rendered with --from-drawio FILE. PDF export
requires rsvg-convert.
"""
import argparse
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from selection_workflow import (
    ANS_BAND, HERE, OCHRE, OCHRE_LINE, PLUM, RUST,
    SQL_BAND, WHITE, Graph, export_svg, write_xml,
)


STEM = "delivery-overview"
WIDTH, HEIGHT = 480, 206


def overview():
    graph = Graph()
    page = graph.file.find("diagram")
    page.attrib.update(id="delivery-overview", name="Delivery guarantees")
    page.find("mxGraphModel").attrib.update(pageWidth=str(WIDTH), pageHeight=str(HEIGHT))

    # Each column represents one candidate that can win in a completion of the
    # unread scores. The one-cell tables show complete results in this example.
    evidence = graph.node("evidence", 1, 1, 478, 82, fill="#FFFAF2",
                          stroke=OCHRE_LINE, sw=1.3, radius=5)
    graph.label("feasible", 12, 5, 202, 30, "Possible winners", size=19.5,
                bold=True, color=OCHRE, parent=evidence)
    graph.label("cache", 12, 44, 212, 31, "Cached full result", size=18,
                parent=evidence)
    graph.node("row-divider", 12, 39, 454, 1, fill="#E2CFB7", parent=evidence)
    for column, (x, text) in enumerate(((225, "SQL A"), (347, "SQL B"))):
        graph.label(f"winner-{column}", x, 5, 113, 30, text, size=19.5,
                    bold=True, align="center", parent=evidence)
        graph.node(f"result-{column}", x+31, 46, 51, 27, fill=WHITE, stroke="#DACBB6",
                   sw=1.1, value="7", fontSize=18, fontStyle=0, parent=evidence)

    contracts = (
        ("result", 1, ANS_BAND, PLUM, "#C3AEC9", "G", "Result",
         "Return either SQL", ("Both produce the same", "eligible complete result.")),
        ("text", 247, SQL_BAND, RUST, "#D8B4AB", "R", "Exact SQL",
         "Read another score", ("Stop when only one", "SQL text can still win.")),
    )
    for key, x, fill, accent, border, letter, title, action, lines in contracts:
        box = graph.node(key, x, 101, 232, 104, fill=fill, stroke=border, sw=1.2,
                         radius=5)
        graph.node(key+"-symbol", 11, 7, 24, 24, shape="ellipse", fill=accent,
                   value=letter, fontSize=16, fontStyle=1, fontColor=WHITE, parent=box)
        graph.label(key+"-title", 42, 6, 179, 26, title, size=19.5, bold=True,
                    color=accent, parent=box)
        graph.label(key+"-action", 12, 36, 211, 24, action, size=18.5, bold=True,
                    parent=box)
        for j, line in enumerate(lines):
            graph.label(f"{key}-line-{j+1}", 12, 61+19*j, 209, 21, line, size=17,
                        parent=box)
        anchor = (x+116-1)/478
        graph.edge(key+"-branch", evidence, box, (anchor, 1), (.5, 0), sw=1.4)
    return graph.file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE)
    parser.add_argument("--from-drawio", type=Path, help="Render an edited native diagram.")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    model = ET.parse(args.from_drawio).getroot() if args.from_drawio else overview()
    if not args.from_drawio:
        write_xml(model, args.output / f"{STEM}.drawio")
    svg = export_svg(model)
    svg.find("title").text = "Two possible SQL winners with the same cached complete result"
    svg.find("desc").text = (
        "Two distinct queries, SQL A and SQL B, can each still win under the unread scores. "
        "In this example both cached complete results are a single cell containing 7. "
        "The result service may return either SQL. The exact-SQL service keeps scoring "
        "until all possible winners share one SQL text. A shared SQL text also certifies the result."
    )
    svg_path = args.output / f"{STEM}.svg"
    write_xml(svg, svg_path)
    subprocess.run(["rsvg-convert", "--format=pdf", "-o", str(args.output / f"{STEM}.pdf"),
                    str(svg_path)], check=True, env={**os.environ, "SOURCE_DATE_EPOCH": "946684800"})


if __name__ == "__main__":
    main()
