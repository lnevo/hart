"""Shared page, footer, back-page and colour-key helpers for the HART letter publications (DS, YM, crew sheets).

The timetable and the destination colours come from the crew master (ops/hart-ops/data/crew.json, ADR-039), read once
on first use. The text and table styling lives in hart_pub_styles.py and the raw OOXML writers in hart_ooxml.py; both
are imported here so the rebuild scripts import from one module.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from docx.document import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

PUB = Path(__file__).resolve().parent
ASSETS = PUB / "assets"
use("ops/hart-ops/publications")

import crew_master  # noqa: E402
from hart_ooxml import clear_table_borders, float_table_to_page_y, set_cell_width  # noqa: E402,F401
from hart_pub_colorkey import (  # noqa: E402,F401  (the rebuild scripts and tests import these names from here)
    ColorKeyError,
    CrewMaster,
    KeyPin,
    _master,
    abridged_color_key_height_in,
    add_abridged_color_key,
)
from hart_pub_styles import (  # noqa: E402,F401  (the rebuild scripts import these names from here)
    ACCENT,
    BODY,
    MUTED,
    HEADER_FILL,
    RULE,
    WHITE,
    BodySpacing,
    Masthead,
    _set_run_font,
    _spacing,
    add_body,
    add_bullet_items,
    add_heading,
    add_horizontal_rule,
    add_masthead,
    add_numbered_items,
    fill_header_row,
    fill_row,
    fill_swatch_cell,
    set_cell_shading,
    style_table,
)

STATION_MAP = ASSETS / "station_map_diagram_only.png"


class PublicationAssetError(FileNotFoundError):
    """An image that a publication page places is missing (not a file)."""


def _set_col_width(cell: _Cell, width_in: float) -> None:
    """Width for python-docx layout (cell.width) and the one exact w:tcW Word reads."""
    cell.width = Inches(width_in)
    set_cell_width(cell, int(width_in * 1440))


def _picture_path(map_path: str | Path) -> Path:
    path = Path(map_path)
    if not path.is_file():
        raise PublicationAssetError(f"Station map not found: {path}")
    return path


def set_letter_portrait(doc: Document, *, compact: bool = False) -> None:
    """US letter portrait; compact narrows the margins (top, bottom, sides)."""
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    top, bottom, side = (0.5, 0.55, 0.6) if compact else (0.7, 0.7, 0.75)
    section.top_margin = Inches(top)
    section.bottom_margin = Inches(bottom)
    section.left_margin = Inches(side)
    section.right_margin = Inches(side)


class PageGeometry(NamedTuple):
    width_in: float
    height_in: float
    margin_in: float = 0.3
    top_margin_in: float | None = None
    bottom_margin_in: float | None = None


def set_page_size(doc: Document, page: PageGeometry) -> None:
    """Custom page size (e.g. 8×5 landscape desk sheet), oriented landscape when wider than tall for print dialogs.

    top_margin_in defaults to at least 0.55 in so clipboard clips don't eat the title.
    """
    width_in, height_in, margin_in, top_margin_in, bottom_margin_in = page
    section = doc.sections[0]
    # Assign orientation before size — python-docx may swap dims on orient change
    if width_in > height_in:
        section.orientation = WD_ORIENT.LANDSCAPE
    else:
        section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Inches(width_in)
    section.page_height = Inches(height_in)
    top = top_margin_in if top_margin_in is not None else max(margin_in, 0.55)
    bottom = bottom_margin_in if bottom_margin_in is not None else margin_in
    section.top_margin = Inches(top)
    section.bottom_margin = Inches(bottom)
    section.left_margin = Inches(margin_in)
    section.right_margin = Inches(margin_in)
    section.header_distance = Inches(0.15)
    section.footer_distance = Inches(0.18)
    # Avoid empty header eating vertical space
    header = section.header
    header.is_linked_to_previous = False
    if header.paragraphs:
        for run in list(header.paragraphs[0].runs):
            run.text = ""


def add_compact_title(
    doc: Document, title: str, *, size_pt: float = 13, rule_after: float = 6, space_before: float = 0
) -> None:
    """Single-line title for one-page desk sheets."""
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.LEFT
    _spacing(t, before=space_before, after=1)
    r = t.add_run(f"HART Railroad  ·  {title}")
    _set_run_font(r, size_pt=size_pt, bold=True, color=ACCENT)
    rule = doc.add_paragraph()
    _spacing(rule, after=rule_after)
    add_horizontal_rule(rule)


class PubIdentity(NamedTuple):
    pub_id: str
    revision: str = "D"
    effective: str = "21 July 2026"


def add_publication_footer(
    doc: Document,
    identity: PubIdentity,
    *,
    authority: str = "Office of the Superintendent · Neville Island Operations",
    compact: bool = False,
) -> None:
    """Put publication identity in the section footer (not the body)."""
    pub_id, revision, effective = identity
    section = doc.sections[0]
    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    for run in list(p.runs):
        run.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(p)
    if compact:
        line = f"{pub_id}  ·  Rev {revision}  ·  Eff. {effective}  ·  Neville Island Ops"
        size = 6.5
    else:
        line = (
            f"{authority}  ·  Publication {pub_id}  ·  "
            f"Effective {effective}  ·  Revision {revision}  ·  Official Publication"
        )
        size = 7.5
    r = p.add_run(line)
    _set_run_font(r, size_pt=size, color=MUTED, name="Calibri")


def add_station_map_page(
    doc: Document,
    *,
    map_path: str | Path | None = None,
    page_break: bool = True,
    plain_bg: bool = False,
) -> None:
    """Append the subdivision diagram only (no extra title) as a full page.

    With no map_path the chrome-free diagram is used when it exists, else the SM-01 export (plain or cream).
    """
    if map_path is None:
        fallback = ASSETS / ("station_map_subdivision_plain.png" if plain_bg else "station_map_subdivision.png")
        map_path = STATION_MAP if STATION_MAP.is_file() else fallback
    path = _picture_path(map_path)

    if page_break:
        p = doc.add_paragraph()
        _spacing(p)
        p.add_run().add_break(WD_BREAK.PAGE)

    pic = doc.add_paragraph()
    pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(pic)
    pic.add_run().add_picture(str(path), height=Inches(7.0))


# The back page: STATION MAP (left) and the ROUTE 23 timetable (right), about 50/50.

TIMETABLE_COLUMNS = ("AM", "STATION", "PM")
TIMETABLE_WIDTHS_IN = (0.52, 0.92, 0.58)
TIMETABLE_ALIGN = (WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER)


def _add_back_page_lead(doc: Document, *, page_break: bool) -> None:
    """The lead-in paragraph above the back page; it carries the page break (no empty blank page)."""
    lead = doc.add_paragraph()
    lead.alignment = WD_ALIGN_PARAGRAPH.LEFT
    _spacing(lead, before=12, after=4)  # a small pad under the clipboard zone
    if page_break:
        p_pr = lead._p.get_or_add_pPr()
        for child in list(p_pr):
            if child.tag == qn("w:pageBreakBefore"):
                p_pr.remove(child)
        p_pr.append(OxmlElement("w:pageBreakBefore"))


def _add_column_title(cell: _Cell, text: str, *, after: float) -> None:
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(p, after=after)
    _set_run_font(p.add_run(text), size_pt=8, bold=True, color=ACCENT, name="Arial")


def _add_map_column(cell: _Cell, map_path: Path) -> None:
    _add_column_title(cell, "STATION MAP", after=2)
    pic = cell.add_paragraph()
    pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(pic)
    # Slightly shorter so the whole back page stays on one sheet
    pic.add_run().add_picture(str(map_path), width=Inches(2.05), height=Inches(5.6))


def _fill_timetable_cell(cell: _Cell, width_in: float) -> Paragraph:
    """Empty the cell, give it its width and return its paragraph."""
    cell.text = ""
    _set_col_width(cell, width_in)
    return cell.paragraphs[0]


def _timetable_table(doc: Document, rows: list[tuple[str, str, str]]) -> Table:
    """The AM | STATION | PM table, added at the end of the body (the caller moves it into its cell)."""
    sched = doc.add_table(rows=1 + len(rows), cols=3)
    sched.autofit = False
    style_table(sched)
    for cell, text, w in zip(sched.rows[0].cells, TIMETABLE_COLUMNS, TIMETABLE_WIDTHS_IN, strict=True):
        p = _fill_timetable_cell(cell, w)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _spacing(p)
        _set_run_font(p.add_run(text), size_pt=6, bold=True, color=WHITE, name="Arial")
        set_cell_shading(cell, HEADER_FILL)
    for row, values in zip(sched.rows[1:], rows, strict=True):
        for cell, text, align, w in zip(row.cells, values, TIMETABLE_ALIGN, TIMETABLE_WIDTHS_IN, strict=True):
            p = _fill_timetable_cell(cell, w)
            p.alignment = align
            _spacing(p, before=2, after=2)
            _set_run_font(p.add_run(text), size_pt=6.5, color=BODY, name="Georgia")
    return sched


def _add_timetable_column(doc: Document, cell: _Cell, master: CrewMaster) -> None:
    back_page = crew_master.tt23_back_page(master)
    _add_column_title(cell, "ROUTE 23 TIMETABLE", after=0)
    sub = cell.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(sub, after=4)
    _set_run_font(sub.add_run(back_page["subtitle"]), size_pt=6.5, color=MUTED, name="Georgia")

    tbl_el = _timetable_table(doc, crew_master.tt23_rows(master))._tbl
    tbl_el.getparent().remove(tbl_el)
    cell._tc.append(tbl_el)

    note = cell.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.LEFT
    _spacing(note, before=6)
    _set_run_font(note.add_run(back_page["note"]), size_pt=5.5, color=MUTED, name="Calibri")


def add_diagram_and_timetable_page(
    doc: Document,
    *,
    map_path: str | Path | None = None,
    page_break: bool = True,
) -> None:
    """Back page: STATION MAP (left) + ROUTE 23 timetable (right), ~50/50.

    The timetable is the master's TT-23 rows (AM | STATION | PM): each trip runs Barn to McKees Rocks, waits 10
    minutes and returns, so AM reads down and PM reads up.
    """
    master = _master()
    path = _picture_path(STATION_MAP if map_path is None else map_path)
    _add_back_page_lead(doc, page_break=page_break)

    outer = doc.add_table(rows=1, cols=2)
    outer.alignment = WD_TABLE_ALIGNMENT.CENTER
    outer.autofit = False
    clear_table_borders(outer)
    left, right = outer.rows[0].cells
    _set_col_width(left, 2.15)
    _set_col_width(right, 2.15)
    _add_map_column(left, path)
    _add_timetable_column(doc, right, master)
