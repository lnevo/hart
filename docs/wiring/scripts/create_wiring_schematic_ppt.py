#!/usr/bin/env hart-python
"""Write the wiring schematic deck, docs/wiring/Wiring_Schematic.pptx, from write_inventory.workbook()'s sheets.

- Slide 1: every client node (C{radio address}) with its board and block counts.
- Slide 2: the turnouts, one row per JMRI turnout, in two tables.
- Then one slide per client node: its output boards on the left, its input boards and blocks on the right.

    python3 docs/wiring/scripts/create_wiring_schematic_ppt.py [--out PATH]    # needs python-pptx
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

import write_inventory  # docs/wiring/scripts/, the script's own folder

OUT = write_inventory.ROOT / "docs" / "wiring" / "Wiring_Schematic.pptx"
BLANK = 6  # the default template's blank slide layout
HEADER_FILL = RGBColor(68, 114, 196)  # blue: table headers and output boards
INPUT_FILL = RGBColor(112, 173, 71)  # green: input boards
BLOCK_FILL = RGBColor(237, 125, 49)  # orange: the blocks table
STRIPE_FILL = RGBColor(242, 242, 242)  # every second data row
WHITE = RGBColor(255, 255, 255)
SUMMARY_HEADERS = ("Node ID", "Location", "Radio Address", "12V Boards", "5V Boards", "Input Boards", "Num Blocks")
TURNOUT_HEADERS = ("Turnout", "Node", "Button", "Feedback", "Signals")
TURNOUT_WIDTHS = (0.7, 0.5, 0.9, 1.4, 1.0)  # inches; they add up to the table's 4.5
SECTION_W, SECTION_H = 4.5, 1.7  # a node slide's tables: three down the left, three down the right
LEFT_X, RIGHT_X = 0.5, 0.5 + SECTION_W + 0.2
ROWS_Y = (1.0, 3.09, 5.27)


def records(wb, sheet: str) -> list[dict]:
    rows = list(wb[sheet].iter_rows(values_only=True))
    return [dict(zip(rows[0], row)) for row in rows[1:]]


def collect_nodes(wb) -> tuple[list[dict], dict[str, dict]]:
    """The client nodes in node-number order, and each one's output boards, input boards and blocks."""
    nodes = sorted(
        (r for r in records(wb, "Nodes") if r["Node ID"].startswith("C")), key=lambda r: int(r["Node ID"][1:])
    )
    boards = {r["Node ID"]: {"outputs": {}, "inputs": {}, "blocks": []} for r in nodes}
    for sheet, port_col, kind in (("DNOU8", "Output Port ID", "outputs"), ("DNIN8", "Input Port ID", "inputs")):
        for row in records(wb, sheet):
            if row["Parent Node ID"] in boards:
                node, board, pin = row[port_col].split("-")
                device = row["Connected Device"]
                boards[node][kind].setdefault(f"{node}-{board}", {})[int(pin)] = str(device).strip() if device else ""
    for row in records(wb, "BlockSensors"):
        if row["Node ID"] in boards:
            boards[row["Node ID"]]["blocks"].append((row["Port ID"], row["Block Section Name"].strip()))
    return nodes, boards


def collect_turnouts(wb) -> list[list]:
    """One row per JMRI turnout, by node number then turnout; a crossover's two half rows are one with both halves'
    signals."""
    by_turnout: dict[str, list] = {}
    for row in records(wb, "TurnoutSummary"):
        signals = [row[c] for c in ("Entry Signal", "Normal Exit Signal", "Reverse Exit Signal") if row[c]]
        held = by_turnout.get(row["JMRI Turnout"])
        if held:
            held[4] += [s for s in signals if s not in held[4]]
            continue
        feedback = ", ".join(f"{side}:{row[f'Feedback {side}']}" for side in "NR" if row[f"Feedback {side}"])
        by_turnout[row["JMRI Turnout"]] = [
            row["JMRI Turnout"],
            row["Parent Node"],
            row["Button"] or "",
            feedback,
            signals,
        ]
    key = lambda t: (int(t[1][1:]) if t[1].startswith("C") else 999, t[0])  # noqa: E731
    return sorted(by_turnout.values(), key=key)


def title(slide, text: str, top: float, height: float, size: int) -> None:
    frame = slide.shapes.add_textbox(Inches(0.5), Inches(top), Inches(9), Inches(height)).text_frame
    frame.text = text
    frame.paragraphs[0].font.size = Pt(size)
    frame.paragraphs[0].font.bold = True


def grid(slide, headers, rows, layout, widths=()) -> None:
    """A table with a blue header row and striped data rows; layout is (x, y, w, h, header_pt, body_pt)."""
    x, y, w, h, header_pt, body_pt = layout
    table = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(x), Inches(y), Inches(w), Inches(h)).table
    for col, text in enumerate(headers):
        cell = table.cell(0, col)
        cell.text = text
        cell.fill.solid()
        cell.fill.fore_color.rgb = HEADER_FILL
        para = cell.text_frame.paragraphs[0]
        para.font.color.rgb = WHITE
        para.font.bold = True
        para.font.size = Pt(header_pt)
    for col, inches in enumerate(widths):
        table.columns[col].width = Inches(inches)
    for idx, values in enumerate(rows, 1):
        for col, text in enumerate(values):
            cell = table.cell(idx, col)
            cell.text = text
            cell.text_frame.paragraphs[0].font.size = Pt(body_pt)
            if idx % 2 == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = STRIPE_FILL


def port_table(slide, place: tuple[float, float], heading: str, fill: RGBColor, rows) -> None:
    """A two-column table under a merged coloured heading row."""
    table = slide.shapes.add_table(
        len(rows) + 1, 2, Inches(place[0]), Inches(place[1]), Inches(SECTION_W), Inches(SECTION_H)
    ).table
    head = table.cell(0, 0)
    head.text = heading
    head.merge(table.cell(0, 1))
    para = head.text_frame.paragraphs[0]
    para.font.bold = True
    para.font.size = Pt(10)
    para.alignment = PP_ALIGN.CENTER
    head.fill.solid()
    head.fill.fore_color.rgb = fill
    para.font.color.rgb = WHITE
    for idx, pair in enumerate(rows, 1):
        for col, text in enumerate(pair):
            cell = table.cell(idx, col)
            cell.text = text
            para = cell.text_frame.paragraphs[0]
            para.font.size = Pt(8)
            cell.vertical_anchor = 1  # MSO_ANCHOR.MIDDLE
            para.space_after = Pt(0)
            para.space_before = Pt(0)
            para.line_spacing = 0.9


def node_slide(prs, node: dict, boards: dict, continued: bool) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[BLANK])
    title(slide, f"Node {node['Node ID']} - {node['Location']}" + (" (cont'd)" if continued else ""), 0.2, 0.6, 28)
    right = [(RIGHT_X, y) for y in ROWS_Y]
    tables = [((LEFT_X, y), b, HEADER_FILL, boards["outputs"][b]) for y, b in zip(ROWS_Y, sorted(boards["outputs"]))]
    tables += [(at, b, INPUT_FILL, boards["inputs"][b]) for at, b in zip(right, sorted(boards["inputs"]))]
    for at, board, fill, ports in tables:
        port_table(slide, at, board, fill, [(f"{board}-{p}", ports.get(p, "")) for p in range(1, 9)])
    if boards["blocks"] and len(boards["inputs"]) < len(right):
        blocks = sorted(boards["blocks"])[:8]
        port_table(slide, right[len(boards["inputs"])], f"{node['Node ID']} Blocks", BLOCK_FILL, blocks)


def build_deck(wb):
    nodes, boards = collect_nodes(wb)
    prs = Presentation()
    prs.slide_width = Inches(10)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[BLANK])
    title(slide, "Wiring Schematic - Node Summary", 0.3, 0.8, 32)
    cols = ("Node ID", "Location", "Address", "12V Boards", "5V Boards")
    rows = [[str(n[c]) for c in cols] + [str(len(boards[n["Node ID"]]["inputs"])), str(n["Num Blocks"])] for n in nodes]
    grid(slide, SUMMARY_HEADERS, rows, (0.5, 1.5, 9, 5.5, 12, 10))
    slide = prs.slides.add_slide(prs.slide_layouts[BLANK])
    title(slide, "Turnout Summary", 0.3, 0.8, 32)
    rows = [(*t[:4], ", ".join(t[4])) for t in collect_turnouts(wb)]
    half = (len(rows) + 1) // 2
    for x, part in ((0.32, rows[:half]), (5.18, rows[half:])):
        grid(slide, TURNOUT_HEADERS, part, (x, 1.41, 4.5, 5.5, 9, 8), TURNOUT_WIDTHS)
    for i, node in enumerate(nodes):
        node_slide(prs, node, boards[node["Node ID"]], i > 0 and node["Location"] == nodes[i - 1]["Location"])
    prs.core_properties.author = ""  # the repo is public: no personal names in the file's metadata
    prs.core_properties.last_modified_by = ""
    return prs


def main() -> int:
    ap = argparse.ArgumentParser(description="Write Wiring_Schematic.pptx from the wiring model.")
    ap.add_argument("--out", type=Path, default=OUT, help="where the deck goes")
    args = ap.parse_args()
    prs = build_deck(write_inventory.workbook())
    prs.save(args.out)
    print(f"Saved {args.out}: {len(prs.slides)} slides")
    return 0


if __name__ == "__main__":
    sys.exit(main())
