from __future__ import annotations

import json
from pathlib import Path

from portal_nojs_shared import esc, read_json

WIRING_REL = Path("behind/wiring.html")
DATA_REL = "data/wiring-inventory.json"
MARKER = "<!--wiring-zones-->"
COLUMNS = ("Zone", "Level", "Node", "Switches", "Signals", "Blocks")


def place_of(node: dict) -> tuple[str, str]:
    parts = str(node.get("location") or "").split(" - ")
    return parts[0], parts[1] if len(parts) > 1 else ""


def zone_rows(inv: dict) -> list[tuple[str, str, dict]]:
    rank = {level: i for i, level in enumerate(inv["levels"])}
    rows = [(*place_of(n), n) for n in inv["nodes"]]
    return sorted(rows, key=lambda r: (r[0], rank.get(r[1], len(rank))))


def _cell(items: list[str]) -> str:
    return esc(", ".join(items)) if items else '<span class="muted">none</span>'


def zones_table(inv: dict) -> str:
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
    if text.count(MARKER) != 1:
        return None
    return text.replace(MARKER, zones_table(inv), 1)


def add_pages(dest: Path) -> list[str]:
    page = dest / WIRING_REL
    if not page.is_file():
        return []
    try:
        inv = read_json(dest, DATA_REL)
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
