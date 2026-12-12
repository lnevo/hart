from __future__ import annotations

import functools
from typing import Any, NamedTuple

from docx.document import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches
from docx.table import Table, _Cell, _Row

import crew_master
from hart_ooxml import float_table_to_page_y, set_cell_margins, set_row_height
from hart_pub_styles import (
    ACCENT,
    BODY,
    HEADER_FILL,
    WHITE,
    BodySpacing,
    _set_run_font,
    _spacing,
    add_body,
    fill_header_row,
    fill_swatch_cell,
    set_cell_shading,
    style_table,
)

CrewMaster = dict[str, Any]


class ColorKeyError(ValueError):
    pass


@functools.cache
def _master() -> CrewMaster:
    return crew_master.load()


class KeyMetrics(NamedTuple):
    header_pt: float
    body_pt: float
    swatch_pad: int
    dest_pad: int
    header_font_pt: float
    dest_font_pt: float


KEY_METRICS = {
    True: KeyMetrics(header_pt=12, body_pt=13, swatch_pad=14, dest_pad=20, header_font_pt=7.5, dest_font_pt=7),
    False: KeyMetrics(header_pt=14, body_pt=16, swatch_pad=20, dest_pad=28, header_font_pt=8, dest_font_pt=7.5),
}
KEY_TITLE_PT = 16
KEY_TITLE_PAD = 25
KEY_SIDE_PAD = 30
KEY_WIDTHS_IN = (0.26, 1.85, 0.26, 1.85)

Swatch = tuple[str, str]


def _color_key_groups(master: CrewMaster) -> tuple[list[Swatch], list[Swatch]]:
    offline, island = crew_master.color_key(master)
    if len(offline) > len(island):
        raise ColorKeyError(
            f"the crew master has {len(offline)} interchange colours and {len(island)} island colours; "
            "the key prints one row per island colour, so interchange colours would be dropped"
        )
    return offline, island


def abridged_color_key_height_in(*, compact: bool = False, pin_title: bool = True) -> float:
    n = len(crew_master.color_key(_master())[1])
    title_h = KEY_TITLE_PT if pin_title else 0
    m = KEY_METRICS[compact]
    return (title_h + m.header_pt + n * m.body_pt) / 72.0 + 0.05


def _key_swatch(cell: _Cell, fill_hex: str) -> None:
    fill_swatch_cell(cell, "", fill_hex=fill_hex, text_hex="000000")
    for p in cell.paragraphs:
        _spacing(p)


def _key_dest(cell: _Cell, text: str, m: KeyMetrics) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    _spacing(p)
    _set_run_font(p.add_run(text), size_pt=m.dest_font_pt, color=BODY, name="Calibri")


def _add_key_heading(doc: DocxDocument, heading: str, *, space_before: float, compact: bool) -> None:
    h = doc.add_paragraph()
    _spacing(h, before=space_before, after=1 if compact else 2)
    _set_run_font(h.add_run(heading.upper()), size_pt=9 if compact else 10, bold=True, color=ACCENT)
    if not compact:
        add_body(
            doc,
            "Interchange (left). Local industries (right).",
            BodySpacing(space_after=2, size_pt=8, line_spacing=1.05),
        )


def _fill_key_title_row(row: _Row, heading: str) -> None:
    row.cells[0].merge(row.cells[3])
    title = row.cells[0]
    title.text = ""
    set_cell_shading(title, HEADER_FILL)
    tp = title.paragraphs[0]
    tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run_font(tp.add_run(heading.upper()), size_pt=8.5, bold=True, color=WHITE, name="Calibri")


def _paint_key_header(row: _Row, m: KeyMetrics) -> None:
    for cell in row.cells:
        set_cell_shading(cell, HEADER_FILL)
        for p in cell.paragraphs:
            _spacing(p)
            for run in p.runs:
                _set_run_font(run, size_pt=m.header_font_pt, bold=True, color=WHITE, name="Calibri")


def _fill_key_rows(rows: list[_Row], offline: list[Swatch], island: list[Swatch], m: KeyMetrics) -> None:
    for i, (row, (island_fill, island_dest)) in enumerate(zip(rows, island, strict=True)):
        if i < len(offline):
            _key_swatch(row.cells[0], offline[i][0])
            _key_dest(row.cells[1], offline[i][1], m)
        else:
            row.cells[0].text = ""
            row.cells[1].text = ""
            set_cell_shading(row.cells[0], "FFFFFF")
        _key_swatch(row.cells[2], island_fill)
        _key_dest(row.cells[3], island_dest, m)


def _size_key_rows(table: Table, *, header_index: int, pinned: bool, m: KeyMetrics) -> None:
    for ri, row in enumerate(table.rows):
        title_row = pinned and ri == 0
        if title_row:
            set_row_height(row, KEY_TITLE_PT)
        elif ri == header_index:
            set_row_height(row, m.header_pt)
        else:
            set_row_height(row, m.body_pt)
        for ci, cell in enumerate(row.cells):
            pad = m.swatch_pad if ci in (0, 2) else m.dest_pad
            if title_row:
                pad = KEY_TITLE_PAD
            set_cell_margins(cell, top=pad, left=KEY_SIDE_PAD, bottom=pad, right=KEY_SIDE_PAD)
            for p in cell.paragraphs:
                _spacing(p)


def _repaint_key_swatches(rows: list[_Row], offline: list[Swatch], island: list[Swatch], m: KeyMetrics) -> None:
    for i, (row, (island_fill, _dest)) in enumerate(zip(rows, island, strict=True)):
        cells = [(row.cells[0], offline[i][0])] if i < len(offline) else []
        for cell, fill in [*cells, (row.cells[2], island_fill)]:
            _key_swatch(cell, fill)
            set_cell_margins(cell, top=m.swatch_pad, left=KEY_SIDE_PAD, bottom=m.swatch_pad, right=KEY_SIDE_PAD)


class KeyPin(NamedTuple):
    page_height_in: float = 8.0
    bottom_clearance_in: float = 0.42


def add_abridged_color_key(
    doc: DocxDocument,
    *,
    heading: str = "Destination Colors",
    space_before: float = 6,
    compact: bool = False,
    pin: KeyPin | None = None,
) -> None:
    offline, island = _color_key_groups(_master())
    m = KEY_METRICS[compact]
    pinned = pin is not None
    if not pinned:
        _add_key_heading(doc, heading, space_before=space_before, compact=compact)

    header_index = 1 if pinned else 0
    table = doc.add_table(rows=header_index + 1 + len(island), cols=4)
    fill_header_row(table.rows[header_index], ["", "Interchange", "", "Local Industries"])
    style_table(table)
    if pinned:
        _fill_key_title_row(table.rows[0], heading)
    _paint_key_header(table.rows[header_index], m)

    body = list(table.rows)[header_index + 1 :]
    _fill_key_rows(body, offline, island, m)
    _size_key_rows(table, header_index=header_index, pinned=pinned, m=m)
    _repaint_key_swatches(body, offline, island, m)
    for row in table.rows:
        for cell, w in zip(row.cells, KEY_WIDTHS_IN, strict=True):
            cell.width = Inches(w)

    if pin is not None:
        block_in = abridged_color_key_height_in(compact=compact, pin_title=True)
        float_table_to_page_y(table, int((pin.page_height_in - pin.bottom_clearance_in - block_in) * 1440))
