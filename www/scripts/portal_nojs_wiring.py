"""Stage 7b: the wiring viewer's zones and devices as a plain table for visitors without JavaScript.

behind/wiring.html holds a <noscript> section with a marker comment where the table goes. The table lists each radio
node of data/wiring-inventory.json (the data js/wiring.js reads) under its zone and level, with the switches, signals
and blocks wired to it. With JavaScript the <noscript> is never parsed, so the page is unchanged.
"""

from __future__ import annotations

import json
from pathlib import Path

from portal_nojs_crew import esc
from portal_nojs_pages import _read

WIRING_REL = Path("behind/wiring.html")
DATA_REL = "data/wiring-inventory.json"
MARKER = "<!--wiring-zones-->"
LEVEL_ORDER = ["Staging", "Main", "Upper"]  # js/wiring.js LEVEL_ORDER
COLUMNS = ("Zone", "Level", "Node", "Switches", "Signals", "Blocks")


def place_of(node: dict) -> tuple[str, str]:
    """A node's zone and level from its location ("West - Staging"), as js/wiring.js placeOf reads it."""
    parts = str(node.get("location") or "").split(" - ")
    return parts[0], parts[1] if len(parts) > 1 else ""


def _level_rank(level: str) -> int:
    return LEVEL_ORDER.index(level) if level in LEVEL_ORDER else len(LEVEL_ORDER)


def zone_rows(inv: dict) -> list[tuple[str, str, dict]]:
    """(zone, level, node) for every node, by zone, then level, then the inventory's own node order."""
    rows = [(*place_of(n), n) for n in inv["nodes"]]
    return [r for _, r in sorted(enumerate(rows), key=lambda ir: (ir[1][0], _level_rank(ir[1][1]), ir[0]))]


def _cell(items: list[str]) -> str:
    return esc(", ".join(items)) if items else '<span class="muted">none</span>'


def zones_table(inv: dict) -> str:
    """The table: one row per node, its switches (the "Switch " prefix dropped, as the viewer's node card does),
    signals and blocks."""
    body = "".join(
        f'<tr><th scope="row" data-label="Zone">{esc(zone)}</th>'
        f'<td data-label="Level">{esc(level)}</td><td data-label="Node">{esc(n["id"])}</td>'
        f'<td data-label="Switches">{_cell([t.removeprefix("Switch ") for t in n.get("turnouts") or []])}</td>'
        f'<td data-label="Signals">{_cell(n.get("signals") or [])}</td>'
        f'<td data-label="Blocks">{_cell(n.get("blockNames") or [])}</td></tr>'
        for zone, level, n in zone_rows(inv)
    )
    head = "".join(f"<th>{c}</th>" for c in COLUMNS)
    return (
        '<div class="wr-table-wrap" role="region" aria-label="Zones and devices" tabindex="0">'
        f'<table class="wr-table wr-stack"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'
    )


def render(text: str, inv: dict) -> str | None:
    """The page with the table at its marker; None when the marker has moved or is already filled."""
    if text.count(MARKER) != 1:
        return None
    return text.replace(MARKER, zones_table(inv), 1)


def add_pages(dest: Path) -> list[str]:
    page = dest / WIRING_REL
    if not page.is_file():
        return []
    try:
        inv = _read(dest, DATA_REL)
        if inv is None:
            print(f"WARNING: no static content for {WIRING_REL.as_posix()}: {DATA_REL} is missing")
            return []
        new = render(page.read_text(encoding="utf-8"), inv)
    except (json.JSONDecodeError, OSError, KeyError, TypeError, ValueError) as e:
        print(f"WARNING: no static content for {WIRING_REL.as_posix()}: {e!r}")
        return []
    if new is None:
        print(f"WARNING: no static content for {WIRING_REL.as_posix()}: its {MARKER} marker has moved")
        return []
    page.write_text(new, encoding="utf-8")
    return [WIRING_REL.as_posix()]
