"""The schematic's title block: the page's preferences, and the revision and date the station maps show."""

from __future__ import annotations

import datetime
from pathlib import Path

from hartlib.layout import layer_files
from hartlib.layout import paths

SCHEMATIC = paths.LAYOUT_DATA / "schematic"
PAGE_SHEET = "main_upper"  # the last input (publish_draft.INPUTS): its preferences set the page


def page_prefs(data: Path = SCHEMATIC) -> layer_files.Section:
    """The preferences section that sets the schematic's page: main_upper's in preferences.json. The plugin would merge
    a sheet.preferences.json over every input's, so one there stops this (hart keeps the title block in one place)."""
    sheet = Path(data) / "sheet.preferences.json"
    if sheet.exists():
        raise ValueError(
            f"{sheet.name}: hart keeps the page's preferences in preferences.json's {PAGE_SHEET} section; "
            "move its keys there and delete it"
        )
    return layer_files.Section("preferences", PAGE_SHEET, Path(data))


def fields(prefs: layer_files.Section | None = None) -> tuple[str, str]:
    """(revision, effective) from the title block: ("10", "16 November 2026")."""
    prefs = prefs or page_prefs()
    p = prefs.read()
    rev, date = p.get("revision"), p.get("date")
    if rev is None or isinstance(rev, bool) or not str(rev).strip():
        raise ValueError(f"{prefs.name}: no revision in the title block")
    try:
        day = datetime.date.fromisoformat(str(date))
    except ValueError as exc:
        raise ValueError(f"{prefs.name}: date {date!r} is not YYYY-MM-DD") from exc
    return str(rev).strip(), f"{day.day} {day:%B %Y}"
