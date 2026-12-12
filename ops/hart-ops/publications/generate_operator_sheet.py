#!/usr/bin/env python3
"""Generate an operator reference sheet for HART industries and yards.

Each industry page takes its colour from the colour of its STS locations (sts_locations.csv, through
industry_facts.locations) and prints the industry's name (industries.csv). Its spot table comes from the STS-shaped
masters through industry_facts.spots (sts_locations.csv, sts_shipments.csv, spot_assignments.csv); the page text lives
in operator_sheet_data.py.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TypedDict

from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.section import Section
from docx.shared import Inches, Pt, RGBColor
from docx.table import Table, _Cell, _Row
from docx.text.paragraph import Paragraph

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

# why: car_paths, car_repo and card_errors stay in card_pipeline; car_paths also puts publications on sys.path.
use("ops/hart-ops/card_pipeline", "ops/hart-ops/publications")

import car_paths  # noqa: E402
import car_repo  # noqa: E402
import crew_master  # noqa: E402
import industry_facts  # noqa: E402
from card_errors import CardPipelineError  # noqa: E402
from hart_ooxml import shade_cell  # noqa: E402
from operator_sheet_data import (  # noqa: E402
    INDUSTRY_LOGOS,
    INDUSTRY_SUMMARIES,
    SHEET_INDUSTRY_IDS,
    SHEET_INDUSTRY_ORDER,
    SHENANGO_TRACK_ROWS,
    YARD_PAGES,
    TrackRow,
    YardPage,
)

OUTPUT = car_repo.HART_ROOT / "docs/ops/HART_Operator_Sheet.docx"
LOGO_DIR = car_paths.HART_OPS_ROOT / "operator_logos"


class IndustryColourMissingError(CardPipelineError, KeyError):
    """An industry on the sheet has no single colour the sheet knows on its STS locations."""


class IndustryStyle(TypedDict):
    """A page banner's look: RRGGBB accent and text colours, and an optional logo in LOGO_DIR."""

    accent: str
    text: str
    logo: str | None
    logo_width: float


class SpotRow(TypedDict):
    """One row of an industry's spot table; sort is the first spot number."""

    spot: str
    usage: str
    cars: str
    inbound: str
    outbound: str
    sort: int


PAGE_W = Inches(5)
PAGE_H = Inches(8)
MARGIN = Inches(0.4)

FONT_BODY = Pt(8.5)
FONT_HEADING = Pt(13)
FONT_SECTION = Pt(7.5)
FONT_TABLE = Pt(7.5)
FONT_TABLE_HEAD = Pt(7)
FONT_BULLET = Pt(8)

COLOR_BODY = RGBColor(0x44, 0x44, 0x44)
COLOR_MUTED = RGBColor(0x66, 0x66, 0x66)
COLOR_INK = RGBColor(0x22, 0x22, 0x22)
COLOR_BORDER = "BBBBBB"
COLOR_PANEL = "FAFAFA"

TABLE_COLS_IN = (0.32, 0.88, 0.82, 0.95, 0.95)
TABLE_COLS_TRACK = (1.05, 0.55, 1.15, 1.15)  # Track, Cars, In, Out (no spots)

# The coke works has track tables, not numbered spots: its page is built from SHENANGO_TRACK_ROWS (by industry_id, so
# a new name in industries.csv keeps the page).
SHENANGO = "shenango"

# STS location colour names (sts_locations.csv color) → the accent band and the text colour. The
# accent is the crew master's fill for the colours it has (mediumblue is its blue); lightblue and lightgrey are
# STS-only. Yellow prints FFD400, richer than the master's FFFF00, because pure yellow washes out as a thin rule.
_SPUR_MASTER_ID: dict[str, str] = {
    "green": "green",
    "blue": "blue",
    "red": "red",
    "orange": "orange",
    "purple": "purple",
    "pink": "pink",
    "mediumblue": "blue",
    "black": "black",
}
_SPUR_FIXED_ACCENT: dict[str, str] = {"yellow": "FFD400", "lightblue": "ADD8E6", "lightgrey": "D3D3D3"}
_SPUR_TEXT: dict[str, str] = {
    "yellow": "000000",
    "green": "008000",
    "blue": "0000CD",
    "red": "FF0000",
    "orange": "000000",
    "purple": "800080",
    "pink": "000000",
    "lightblue": "000000",
    "mediumblue": "0000CD",
    "lightgrey": "000000",
    "black": "000000",
}


def spur_palette() -> dict[str, dict[str, str]]:
    """Spur colour name → {"accent", "text"} RRGGBB."""
    swatch = crew_master.swatches(crew_master.load())
    accent = {**{name: swatch[cid].fill for name, cid in _SPUR_MASTER_ID.items()}, **_SPUR_FIXED_ACCENT}
    return {name: {"accent": accent[name], "text": text} for name, text in _SPUR_TEXT.items()}


def industry_colours() -> dict[str, str]:
    """{sheet industry name: the colour of its STS locations}. An industry whose locations give no colour or more than
    one stops with an IndustryColourMissingError naming them."""
    out: dict[str, str] = {}
    for name, industry_id in SHEET_INDUSTRY_IDS.items():
        found = sorted({loc["color"].strip().lower() for loc in industry_facts.locations(industry_id)} - {""})
        if len(found) != 1:
            raise IndustryColourMissingError(
                f"{name}: its STS locations in sts_locations.csv give the colours {found} (the sheet needs one)"
            )
        out[name] = found[0]
    return out


def load_industry_styles(colours: dict[str, str] | None = None) -> dict[str, IndustryStyle]:
    """Each industry's colours ({name: STS colour name}, by default industry_colours()), with its logo if it has one.
    A colour the palette does not know stops with an IndustryColourMissingError."""
    styles: dict[str, IndustryStyle] = {}
    palettes = spur_palette()
    for industry, color_name in (industry_colours() if colours is None else colours).items():
        palette = palettes.get(color_name.lower())
        if not palette:
            raise IndustryColourMissingError(f"{industry}: the sheet has no palette for the colour {color_name!r}")
        logo, logo_width = INDUSTRY_LOGOS.get(industry, (None, 0.0))
        styles[industry] = {
            "accent": palette["accent"],
            "text": palette["text"],
            "logo": logo,
            "logo_width": logo_width,
        }
    return styles


def _configure_page(section: Section) -> None:
    section.page_width = PAGE_W
    section.page_height = PAGE_H
    section.left_margin = MARGIN
    section.right_margin = MARGIN
    section.top_margin = MARGIN
    section.bottom_margin = MARGIN
    section.header_distance = Inches(0)
    section.footer_distance = Inches(0)


def _configure_document(doc: DocxDocument) -> None:
    _configure_page(doc.sections[0])
    normal = doc.styles["Normal"]
    normal.font.size = FONT_BODY
    normal.font.name = "Georgia"
    normal.font.color.rgb = RGBColor(0x33, 0x33, 0x33)


def _set_cell_margins(cell: _Cell, top: int = 40, bottom: int = 40, left: int = 60, right: int = 60) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    mar = OxmlElement("w:tcMar")
    for tag, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{tag}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        mar.append(node)
    tc_pr.append(mar)


def _set_table_borders(
    table: Table,
    *,
    color: str = COLOR_BORDER,
    outer_size: int = 6,
    inner_size: int = 4,
) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), str(outer_size))
        element.set(qn("w:color"), color)
        borders.append(element)
    for edge in ("insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), str(inner_size))
        element.set(qn("w:color"), color)
        borders.append(element)
    tbl_pr.append(borders)


def _set_cell_border(cell: _Cell, *, bottom_size: int = 0, bottom_color: str = COLOR_BORDER) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "right"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "nil")
        borders.append(element)
    bottom = OxmlElement("w:bottom")
    if bottom_size:
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), str(bottom_size))
        bottom.set(qn("w:color"), bottom_color)
    else:
        bottom.set(qn("w:val"), "nil")
    borders.append(bottom)
    tc_pr.append(borders)


def _accent_rule(doc: DocxDocument, accent: str) -> None:
    rule = doc.add_table(rows=1, cols=1)
    rule.autofit = False
    cell = rule.rows[0].cells[0]
    cell.width = PAGE_W - 2 * MARGIN
    shade_cell(cell, accent, auto_color=True)
    _set_cell_margins(cell, top=0, bottom=0, left=0, right=0)
    cell.paragraphs[0].paragraph_format.space_after = Pt(0)
    rule.rows[0].height = Pt(4)
    _set_table_borders(rule, color=accent, outer_size=0, inner_size=0)


def _keep_with_next(paragraph: Paragraph) -> None:
    paragraph.paragraph_format.keep_with_next = True


def _set_row_cant_split(row: _Row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def _set_table_column_widths(table: Table, widths_in: tuple[float, ...]) -> None:
    table.autofit = False
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            if idx < len(widths_in):
                cell.width = Inches(widths_in[idx])


def _add_banner(doc: DocxDocument, title: str, style: IndustryStyle) -> None:
    logo_name = style["logo"]
    logo_path = LOGO_DIR / logo_name if logo_name else None
    has_logo = bool(logo_path and logo_path.exists())
    banner = doc.add_table(rows=1, cols=1)
    banner.autofit = False
    cell = banner.rows[0].cells[0]
    cell.width = PAGE_W - 2 * MARGIN
    shade_cell(cell, COLOR_PANEL, auto_color=True)
    _set_cell_margins(cell, top=90, bottom=90, left=100, right=100)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_border(cell, bottom_size=8, bottom_color=style["accent"])
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if has_logo:
        run = p.add_run()
        run.add_picture(str(logo_path), width=Inches(style["logo_width"]))
    else:
        run = p.add_run(title)
        run.bold = True
        run.font.size = FONT_HEADING
        run.font.name = "Georgia"
        run.font.color.rgb = RGBColor.from_string(style["text"])
    _keep_with_next(p)
    banner.rows[0].height = Inches(0.72 if has_logo else 0.52)
    _set_table_borders(banner, color=COLOR_BORDER, outer_size=4, inner_size=0)


def _add_title_heading(doc: DocxDocument, title: str, accent: str, *, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2 if subtitle else 6)
    run = p.add_run(title)
    run.bold = True
    run.font.size = FONT_HEADING
    run.font.name = "Georgia"
    run.font.color.rgb = RGBColor.from_string(accent if accent != "D3D3D3" else "222222")
    _keep_with_next(p)
    if subtitle:
        s = doc.add_paragraph()
        s.paragraph_format.space_before = Pt(0)
        s.paragraph_format.space_after = Pt(6)
        r = s.add_run(subtitle)
        r.font.size = FONT_SECTION
        r.font.name = "Georgia"
        r.font.color.rgb = COLOR_MUTED
        _keep_with_next(s)


def _add_section_label(doc: DocxDocument, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(text.upper())
    run.bold = True
    run.font.size = FONT_SECTION
    run.font.name = "Georgia"
    run.font.color.rgb = COLOR_MUTED
    _keep_with_next(p)


def _add_body_paragraph(doc: DocxDocument, text: str, *, keep: bool = True) -> None:
    p = doc.add_paragraph(text)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    for run in p.runs:
        run.font.size = FONT_BODY
        run.font.name = "Georgia"
        run.font.color.rgb = COLOR_BODY
    if keep:
        _keep_with_next(p)


def _add_bullet(doc: DocxDocument, text: str, *, keep: bool = True) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.15)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.space_before = Pt(0)
    run = p.add_run(f"• {text}")
    run.font.size = FONT_BULLET
    run.font.name = "Georgia"
    run.font.color.rgb = COLOR_BODY
    if keep:
        _keep_with_next(p)


def _style_data_table(table: Table, accent: str, *, center_first: bool = True) -> None:
    header = table.rows[0]
    for idx, cell in enumerate(header.cells):
        _set_cell_margins(cell, top=35, bottom=35, left=45, right=45)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _set_cell_border(cell, bottom_size=8, bottom_color=accent)
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center_first and idx == 0 else WD_ALIGN_PARAGRAPH.LEFT
            for run in p.runs:
                run.bold = True
                run.font.size = FONT_TABLE_HEAD
                run.font.name = "Georgia"
                run.font.color.rgb = COLOR_INK

    for row in table.rows[1:]:
        for idx, cell in enumerate(row.cells):
            _set_cell_margins(cell, top=28, bottom=28, left=45, right=45)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center_first and idx == 0 else WD_ALIGN_PARAGRAPH.LEFT
                for run in p.runs:
                    run.font.size = FONT_TABLE
                    run.font.name = "Georgia"
                    run.font.color.rgb = COLOR_BODY
        _set_row_cant_split(row)


def _add_spot_table(doc: DocxDocument, rows: list[SpotRow], accent: str) -> None:
    table = doc.add_table(rows=1, cols=5)
    for i, text in enumerate(("Spot", "Track", "Cars", "In", "Out")):
        table.rows[0].cells[i].text = text
    for row in rows:
        cells = table.add_row().cells
        cells[0].text = row["spot"]
        cells[1].text = row["usage"]
        cells[2].text = row["cars"]
        cells[3].text = row["inbound"]
        cells[4].text = row["outbound"]
    _set_table_column_widths(table, TABLE_COLS_IN)
    _set_table_borders(table)
    _style_data_table(table, accent)


def _add_track_table(doc: DocxDocument, rows: list[TrackRow], accent: str) -> None:
    table = doc.add_table(rows=1, cols=4)
    for i, text in enumerate(("Track", "Cars", "In", "Out")):
        table.rows[0].cells[i].text = text
    for row in rows:
        cells = table.add_row().cells
        cells[0].text = row["track"]
        cells[1].text = row["cars"]
        cells[2].text = row["inbound"]
        cells[3].text = row["outbound"]
    _set_table_column_widths(table, TABLE_COLS_TRACK)
    _set_table_borders(table)
    _style_data_table(table, accent, center_first=False)


def _add_industry_section(
    doc: DocxDocument, industry: str, rows: list[SpotRow], style: IndustryStyle, *, page_break: bool
) -> None:
    if page_break:
        doc.add_page_break()

    _add_banner(doc, industry, style)
    _accent_rule(doc, style["accent"])
    # The page names the industry by its name, the accurate company name STS prints on the waybills, under its logo
    # as the yard pages do (ruling 33 of the data review plan).
    _add_title_heading(doc, industry, style["accent"])

    summary_lines = INDUSTRY_SUMMARIES.get(industry, [])
    for i, line in enumerate(summary_lines):
        _add_body_paragraph(doc, line, keep=i < len(summary_lines) - 1)

    if SHEET_INDUSTRY_IDS.get(industry) == SHENANGO:
        _add_section_label(doc, "Tracks")
        _add_track_table(doc, SHENANGO_TRACK_ROWS, style["accent"])
        note = doc.add_paragraph()
        note.paragraph_format.space_before = Pt(6)
        note.paragraph_format.space_after = Pt(0)
        r = note.add_run("No numbered spots. Weigh all outgoing coke at South Yard scale.")
        r.font.size = FONT_BULLET
        r.font.name = "Georgia"
        r.font.color.rgb = COLOR_MUTED
        return

    _add_section_label(doc, "Tracks & spots")
    _add_spot_table(doc, rows, style["accent"])


def _add_yard_section(doc: DocxDocument, page: YardPage, *, page_break: bool) -> None:
    if page_break:
        doc.add_page_break()

    style: IndustryStyle = {
        "accent": page["accent"],
        "text": page["text"],
        "logo": page.get("logo"),
        "logo_width": float(page.get("logo_width") or 0.0),
    }
    _add_banner(doc, page["title"], style)
    _accent_rule(doc, page["accent"])
    # Always show the desk/yard name — logos are railroad marks, not page titles.
    _add_title_heading(doc, page["title"], page["accent"], subtitle=page.get("subtitle", ""))

    for line in page.get("role", []):
        _add_body_paragraph(doc, line)

    for label, items in page.get("sections", []):
        _add_section_label(doc, label)
        for item in items:
            _add_bullet(doc, item)

    if page.get("trains"):
        _add_section_label(doc, "Trains this session")
        for job in page["trains"]:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(2)
            run = p.add_run(job["name"])
            run.bold = True
            run.font.size = FONT_BULLET
            run.font.name = "Georgia"
            run.font.color.rgb = COLOR_INK
            _keep_with_next(p)
            for line in job["lines"]:
                _add_bullet(doc, line)

    if page.get("blocking"):
        _add_section_label(doc, "Blocking priority")
        for item in page["blocking"]:
            _add_bullet(doc, item)

    if page.get("jobs"):
        _add_section_label(doc, "Jobs")
        for item in page["jobs"]:
            _add_bullet(doc, item)


def _names(items: tuple[str, ...]) -> str:
    return ", ".join(items) or "Empty cars"


def _load_all_spot_rows() -> dict[str, list[SpotRow]]:
    """Each sheet industry's spot table by name (the coke works has none: it prints track rows). An off-spot
    or storage spot carries no load: its In and Out print a dash."""
    combined: dict[str, list[SpotRow]] = {}
    for name, industry_id in SHEET_INDUSTRY_IDS.items():
        if industry_id == SHENANGO:
            continue
        combined[name] = [
            {
                "spot": s.spot,
                "usage": s.usage,
                "cars": ", ".join(s.cars),
                "inbound": "—" if s.idle else _names(s.inbound),
                "outbound": "—" if s.idle else _names(s.outbound),
                "sort": int(s.spot.split("-")[0].split(",")[0]),
            }
            for s in industry_facts.spots(industry_id)
        ]
    return combined


def generate(output: Path = OUTPUT, colours: dict[str, str] | None = None) -> int:
    """Write the operator sheet to output and return its page count (colours: as load_industry_styles takes them)."""
    styles = load_industry_styles(colours)
    doc = Document()
    _configure_document(doc)

    by_industry = _load_all_spot_rows()
    ordered = sorted(SHEET_INDUSTRY_ORDER, key=lambda n: SHEET_INDUSTRY_ORDER[n])
    page_count = 0

    for industry in ordered:
        rows = [] if SHEET_INDUSTRY_IDS.get(industry) == SHENANGO else by_industry.get(industry, [])
        if rows or SHEET_INDUSTRY_IDS.get(industry) == SHENANGO:
            if industry not in styles:
                raise IndustryColourMissingError(f"{industry} has no colour for the sheet")
            style = styles[industry]
            _add_industry_section(doc, industry, rows, style, page_break=page_count > 0)
            page_count += 1

    for yard in YARD_PAGES:
        _add_yard_section(doc, yard, page_break=page_count > 0)
        page_count += 1

    doc.save(output)
    return page_count


def main() -> None:
    pages = generate()
    print(f"Wrote {OUTPUT} ({PAGE_W.inches:.0f}×{PAGE_H.inches:.0f} in, {pages} pages)")


if __name__ == "__main__":
    try:
        main()
    except CardPipelineError as exc:
        raise SystemExit(str(exc)) from exc
