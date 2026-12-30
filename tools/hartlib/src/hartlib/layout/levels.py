"""The railroad's levels, from levels.csv (number, name, sheet). One type and one parser for every fact file."""

from __future__ import annotations

import csv
from collections.abc import Collection

from . import paths
from ..core.errors import FactsError

Level = int
# A level as text: the device master's level column, and Switch.level, which callers compare with LOWER_TEXT.
LevelText = str

PATH = paths.LAYOUT_DATA / "levels.csv"
with PATH.open(encoding="utf-8", newline="") as _file:
    _ROWS = tuple(csv.DictReader(_file))

ALL_LEVELS: tuple[Level, ...] = tuple(int(r["level"]) for r in _ROWS)
(LOWER,) = (int(r["level"]) for r in _ROWS if r["sheet"] == "lower")
MAIN_UPPER: tuple[Level, ...] = tuple(int(r["level"]) for r in _ROWS if r["sheet"] == "main_upper")
NAMES: dict[int, str] = {int(r["level"]): r["name"] for r in _ROWS}
SHORT_NAMES: dict[int, str] = {n: name.split()[0].capitalize() for n, name in NAMES.items()}


def either(allowed: Collection[Level] = ALL_LEVELS) -> str:
    """The levels as an error text lists them: "1, 2 or 3"."""
    *most, last = map(str, sorted(allowed))
    return f"{', '.join(most)} or {last}" if most else last


def parse_level(value: str | int, where: str, allowed: Collection[Level] = ALL_LEVELS) -> Level:
    """value (a cell's text or a number) as a Level that is one of allowed; FactsError naming `where` otherwise."""
    try:
        level = int(value)
    except ValueError as exc:
        raise FactsError(f"{where}: level is a whole number, not {value!r}") from exc
    if level not in allowed:
        names = ", ".join(NAMES[n] for n in sorted(allowed))
        raise FactsError(f"{where}: level is {either(allowed)} ({names}), not {level}")
    return level


def level_text(level: Level) -> LevelText:
    """level as the text the device master writes."""
    return str(level)


LOWER_TEXT: LevelText = level_text(LOWER)
ALL_TEXTS: tuple[LevelText, ...] = tuple(level_text(n) for n in ALL_LEVELS)
MAIN_UPPER_TEXTS: tuple[LevelText, ...] = tuple(level_text(n) for n in MAIN_UPPER)
