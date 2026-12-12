"""Text and table styling for the HART letter publications: theme colors, runs, rules, masthead, headings, body
text, lists, table rows and color swatches.

hart_pub_helpers.py imports every name here, and the rebuild scripts import them from hart_pub_helpers. Cell shading
is hart_ooxml.shade_cell, shared with the card pipeline.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

from docx.document import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Length, Pt, RGBColor
from docx.table import Table, _Cell, _Row
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from hart_ooxml import set_cell_margins, set_row_height
from hart_ooxml import shade_cell as set_cell_shading

# Theme accent used by Heading styles in EQ-01 / standards
ACCENT = RGBColor(0x0F, 0x47, 0x61)
RULE = RGBColor(0x2A, 0x2A, 0x2A)
BODY = RGBColor(0x1A, 0x1A, 0x1A)
MUTED = RGBColor(0x4A, 0x4A, 0x4A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


HEADER_FILL = "0F4761"  # the header bar of the timetable and the colour key


def _spacing(paragraph: Paragraph, *, before: float = 0, after: float = 0) -> None:
    paragraph.paragraph_format.space_before = Pt(before)
    paragraph.paragraph_format.space_after = Pt(after)


def _set_run_font(
    run: Run, *, size_pt: float, bold: bool = False, color: RGBColor | None = None, name: str = "Georgia"
) -> None:
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:ascii"), name)
    run._element.rPr.rFonts.set(qn("w:hAnsi"), name)
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def add_horizontal_rule(paragraph: Paragraph, color: RGBColor = RULE) -> None:
    """Bottom border on the paragraph as a heavy rule."""
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "18")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), f"{color[0]:02X}{color[1]:02X}{color[2]:02X}")
    pBdr.append(bottom)
    pPr.append(pBdr)


class Masthead(NamedTuple):
    title: str
    subtitle: str
    pub_id: str
    revision: str = "D"
    effective: str = "21 July 2026"


def _centred_paragraph(doc: DocxDocument, space_after: float) -> Paragraph:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    return p


def _add_masthead_title(doc: DocxDocument, masthead: Masthead) -> None:
    brand = _centred_paragraph(doc, 2)
    _set_run_font(brand.add_run("HART Railroad"), size_pt=22, bold=True, color=ACCENT)

    div = _centred_paragraph(doc, 8)
    _set_run_font(div.add_run("Pittsburgh & Chartiers Valley Division"), size_pt=11, color=MUTED)

    rule = doc.add_paragraph()
    rule.paragraph_format.space_before = Pt(0)
    rule.paragraph_format.space_after = Pt(8)
    add_horizontal_rule(rule)

    t = _centred_paragraph(doc, 2)
    _set_run_font(t.add_run(f"{masthead.title}  ·  Revision {masthead.revision}"), size_pt=14, bold=True, color=BODY)

    ops = _centred_paragraph(doc, 10)
    _set_run_font(ops.add_run(masthead.subtitle), size_pt=10, color=MUTED)


def _add_masthead_block(doc: DocxDocument, masthead: Masthead) -> None:
    block_lines = [
        "Issuing Authority: Office of the Superintendent",
        f"Publication {masthead.pub_id}",
        f"Effective {masthead.effective}",
        f"Revision {masthead.revision}",
        "Official Publication",
    ]
    for i, line in enumerate(block_lines):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0 if i < len(block_lines) - 1 else 4)
        p.paragraph_format.line_spacing = 1.05
        _set_run_font(p.add_run(line), size_pt=9, color=MUTED, name="Calibri")

    rule2 = doc.add_paragraph()
    rule2.paragraph_format.space_before = Pt(2)
    rule2.paragraph_format.space_after = Pt(10)
    add_horizontal_rule(rule2)


def add_masthead(doc: DocxDocument, masthead: Masthead) -> None:
    """Typography-led HART publication block (no decorative drawings)."""
    _add_masthead_title(doc, masthead)
    _add_masthead_block(doc, masthead)


def add_heading(doc: DocxDocument, text: str, *, level: int = 1) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(4)
    size = 12 if level == 1 else 10.5
    r = p.add_run(text.upper() if level == 1 else text)
    _set_run_font(r, size_pt=size, bold=True, color=ACCENT)
    if level == 1:
        add_horizontal_rule(p, ACCENT)


class BodySpacing(NamedTuple):
    space_before: float = 0
    space_after: float = 6
    size_pt: float = 10
    line_spacing: float = 1.15


DEFAULT_BODY = BodySpacing()


def add_body(doc: DocxDocument, text: str, spacing: BodySpacing = DEFAULT_BODY) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(spacing.space_before)
    p.paragraph_format.space_after = Pt(spacing.space_after)
    p.paragraph_format.line_spacing = spacing.line_spacing
    r = p.add_run(text)
    _set_run_font(r, size_pt=spacing.size_pt, color=BODY, name="Calibri")


def add_numbered_items(doc: DocxDocument, items: list[str]) -> None:
    for i, item in enumerate(items, start=1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.left_indent = Inches(0.15)
        r = p.add_run(f"{i}.  {item}")
        _set_run_font(r, size_pt=10, color=BODY, name="Calibri")


def add_bullet_items(doc: DocxDocument, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.left_indent = Inches(0.15)
        r = p.add_run(f"•  {item}")
        _set_run_font(r, size_pt=10, color=BODY, name="Calibri")


def style_table(table: Table) -> None:
    """Compact operational table: header bar, hairline borders, no spreadsheet look."""
    tbl = table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement("w:tblPr")
    if tbl.tblPr is None:
        tbl.insert(0, tblPr)

    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "A0A0A0")
        borders.append(el)
    # replace existing borders if present
    old = tblPr.find(qn("w:tblBorders"))
    if old is not None:
        tblPr.remove(old)
    tblPr.append(borders)

    for ri, row in enumerate(table.rows):
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                for run in p.runs:
                    _set_run_font(
                        run,
                        size_pt=8.5 if ri > 0 else 9,
                        bold=(ri == 0),
                        color=WHITE if ri == 0 else BODY,
                        name="Calibri",
                    )
            if ri == 0:
                set_cell_shading(cell, "0F4761")


def fill_header_row(row: _Row, texts: list[str]) -> None:
    for i, text in enumerate(texts):
        cell = row.cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        r = p.add_run(text)
        _set_run_font(r, size_pt=9, bold=True, color=WHITE, name="Calibri")


def fill_row(row: _Row, texts: list[str]) -> None:
    for i, text in enumerate(texts):
        cell = row.cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        r = p.add_run(text)
        _set_run_font(r, size_pt=8.5, color=BODY, name="Calibri")


def fill_swatch_cell(cell: _Cell, label: str, *, fill_hex: str, text_hex: str = "000000") -> None:
    """Colored legend swatch cell (STS destination color)."""
    cell.text = ""
    set_cell_shading(cell, fill_hex)
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(label)
    rgb = RGBColor(
        int(text_hex[0:2], 16),
        int(text_hex[2:4], 16),
        int(text_hex[4:6], 16),
    )
    _set_run_font(r, size_pt=9, bold=True, color=rgb, name="Calibri")


# Pieces of the compact crew sheets (DS-01, YM-01): section headings, quiet spacers and tables with
# exact row heights.


def add_section_heading(doc: DocxDocument, text: str, *, space_before: float, size_pt: float) -> None:
    """A numbered section heading in upper case, accent colour, 2 pt after."""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(text.upper())
    _set_run_font(r, size_pt=size_pt, bold=True, color=ACCENT)


def add_soft_pad(doc: DocxDocument, *, before: float, after: float) -> None:
    """One empty paragraph used as a small gap between page-1 blocks."""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)


def paint_header_row(row: _Row, *, size_pt: float) -> None:
    """White bold Calibri on every run of a header row, with no paragraph spacing.

    style_table rewrites the run fonts, so the crew sheets paint their header again after it.
    """
    for cell in row.cells:
        for p in cell.paragraphs:
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            for run in p.runs:
                _set_run_font(run, size_pt=size_pt, bold=True, color=WHITE, name="Calibri")


def fix_table_rows(table: Table, *, header_pt: float, body_pt: float, margin: int, side_margin: int) -> None:
    """Exact row heights (header, then body), cell margins in twips and no paragraph spacing."""
    for ri, row in enumerate(table.rows):
        set_row_height(row, header_pt if ri == 0 else body_pt)
        for cell in row.cells:
            set_cell_margins(cell, top=margin, left=side_margin, bottom=margin, right=side_margin)
            for p in cell.paragraphs:
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)


def set_column_widths(table: Table, widths: Sequence[Length]) -> None:
    """Give each cell of every row the width of its column."""
    for row in table.rows:
        for cell, w in zip(row.cells, widths):
            cell.width = w
