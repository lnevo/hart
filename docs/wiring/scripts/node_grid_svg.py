#!/usr/bin/env hart-python
"""Draw the LCOS node grid for the website and write its workbook, both from docs/wiring/node_grid.csv.

    python3 docs/wiring/scripts/node_grid_svg.py           # write docs/wiring/LCOS_Node_Grid.xlsx
    python3 docs/wiring/scripts/node_grid_svg.py --check   # exit 1 if the workbook differs from what the data gives

node_grid.csv is the floor grid of the layout room, a cell a square: empty for floor, "bench" for benchwork,
"node 043" for benchwork with that LCOS radio address, "live 02" for a node in service. Edit it, never the workbook.
The site build draws assets/behind/lcos-node-grid.svg from it (jmri/build/site/site_package.py; not committed, ADR-036).
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402

ROOT = paths.REPO_ROOT
GRID = ROOT / "docs/wiring/node_grid.csv"
OUT = ROOT / "docs/wiring/LCOS_Node_Grid.xlsx"
SQUARE = re.compile(r"(?:bench|(node|live) (0[0-7]{1,2}))?")
CELL = 30
FLOOR, BENCH, LIVE = "#ffffff", "#cc4a1b", "#fff200"


def squares(path: Path = GRID) -> list[list[tuple[str, str]]]:
    """(fill, address or "") of each square, row by row. FactsError on a cell that is none of the four kinds, a row
    out of order or short, or an address given twice."""
    with path.open(newline="", encoding="utf-8") as fh:
        header, *rows = csv.reader(fh)
    out, seen = [], set()
    for n, (number, *cells) in enumerate(rows, 1):
        if number != str(n) or len(cells) != len(header) - 1:
            raise FactsError(f"{path.name} row {n}: expected row {n} with {len(header) - 1} squares")
        line = []
        for column, cell in zip(header[1:], cells):
            m = SQUARE.fullmatch(cell)
            if not m or m.group(2) in seen:
                why = "is on the grid already" if m else "is not bench, node 0NN or live 0NN"
                raise FactsError(f"{path.name} row {n} column {column}: {cell!r} {why}")
            kind, address = m.groups()
            if address:
                seen.add(address)
            line.append((LIVE if kind == "live" else BENCH if cell else FLOOR, address or ""))
        out.append(line)
    return out


def svg(path: Path = GRID) -> str:
    grid = squares(path)
    w, h = len(grid[0]) * CELL, len(grid) * CELL
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w + 2} {h + 2}" width="{w + 2}" height="{h + 2}" '
        f'role="img" aria-label="LCOS radio node addresses on a floor plan of the layout room">',
        f'<rect x="0" y="0" width="{w + 2}" height="{h + 2}" fill="#ffffff"/>',
        '<g transform="translate(1,1)" font-family="Helvetica, Arial, sans-serif" font-size="11" font-weight="700">',
    ]
    for r, line in enumerate(grid):
        for c, (fill, address) in enumerate(line):
            x, y = c * CELL, r * CELL
            out.append(
                f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" fill="{fill}" '
                f'stroke="#d6d6d6" stroke-width="0.6"/>'
            )
            if address:
                out.append(
                    f'<text x="{x + CELL / 2}" y="{y + CELL / 2 + 4}" text-anchor="middle" '
                    f'fill="{"#ffffff" if fill == BENCH else "#111111"}">{address}</text>'
                )
    out += ["</g>", "</svg>"]
    return "\n".join(out) + "\n"


def workbook(path: Path = GRID):
    """The grid as a sheet of colored squares."""
    from openpyxl import Workbook  # why: the site build draws the grid and needs no openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    grid = squares(path)
    wb = Workbook()
    ws = wb.active
    ws.title = "Node Grid"
    line = Side(style="thin", color="FFD0D0D0")
    for r, cells in enumerate(grid, 1):
        ws.row_dimensions[r].height = 26
        for c, (fill, address) in enumerate(cells, 1):
            cell = ws.cell(r, c, address or None)
            cell.border = Border(left=line, right=line, top=line, bottom=line)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.number_format = "@"
            cell.font = Font(name="Arial", size=9, color="FFFFFFFF" if fill == BENCH else "FF000000")
            if fill != FLOOR:
                cell.fill = PatternFill("solid", fgColor="FF" + fill[1:].upper())
    for c in range(1, len(grid[0]) + 1):
        ws.column_dimensions[get_column_letter(c)].width = 4.66
    return wb


def _looks(wb) -> list[tuple[str, object, object]]:
    return [(x.coordinate, x.value, x.fill.fgColor.rgb if x.fill.fill_type else None) for row in wb.active for x in row]


def main(argv: list[str] | None = None) -> int:
    from openpyxl import load_workbook

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if the workbook differs from what the data gives")
    args = ap.parse_args(argv)
    try:
        fresh = workbook()
    except FactsError as exc:
        print(f"{Path(__file__).name}: {exc}", file=sys.stderr)
        return 2
    if not args.check:
        fresh.save(OUT)
        print(f"wrote {OUT.relative_to(ROOT)}")
        return 0
    same = OUT.is_file() and _looks(load_workbook(OUT)) == _looks(fresh)
    print(f"{OUT.name} is current" if same else f"{OUT.name} is stale: run docs/wiring/scripts/{Path(__file__).name}")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
