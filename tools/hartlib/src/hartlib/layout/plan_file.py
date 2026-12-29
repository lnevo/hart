"""plan.json: which AnyRail plan file the railroad is built from, its version, and the names of its levels."""

from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple

from . import paths
from ..core.errors import FactsError

PLAN_JSON = paths.LAYOUT_DATA / "schematic/plan.json"


class LevelName(NamedTuple):
    name: str
    title: str
    cm: float | None  # about how high the level's lowest deck lies; None for a level with no track in the plan
    section: str  # the plan_overrides.json section that numbers its switches
    anchor: str  # its link on the track plan page
    note: str


class PlanFile(NamedTuple):
    file: str  # under ~/Documents/Layout
    version: str
    levels: tuple[LevelName, ...]  # lowest first


def read(path: Path = PLAN_JSON) -> PlanFile:
    """plan.json; FactsError when it cannot be read, or a value is missing or of the wrong type."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = [
            LevelName(
                name=row["name"],
                title=row["title"],
                cm=row.get("cm"),
                section=row["section"],
                anchor=row.get("anchor", row["name"]),
                note=row.get("note", ""),
            )
            for row in data["levels"]
        ]
        plan = PlanFile(data["file"], data["version"], tuple(rows))
    except (OSError, ValueError) as exc:
        raise FactsError(f"{path}: cannot be read ({exc})") from exc
    except (KeyError, TypeError, AttributeError) as exc:
        raise FactsError(f"{path}: not a plan file, version and levels with name, title and section ({exc!r})") from exc
    words = [plan.file, plan.version, *(w for r in rows for w in (r.name, r.title, r.section, r.anchor, r.note))]
    if not all(isinstance(w, str) for w in words) or not all(
        r.cm is None or (isinstance(r.cm, (int, float)) and not isinstance(r.cm, bool)) for r in rows
    ):
        raise FactsError(f"{path}: every value is text, and a level's cm a number")
    if len({r.name for r in rows}) != len(rows):
        raise FactsError(f"{path}: two levels have one name")
    return plan
