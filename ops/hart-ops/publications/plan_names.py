"""What the station maps print for a switch or a track, by its permanent number, and for a station, by its ID."""

from __future__ import annotations

import sys
from functools import cache
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import levels, permanent_numbers, places, track_names  # noqa: E402

WHERE = "the station maps"


@cache
def printed(number: str) -> str:
    """The switch number (N0027 is "5") or the lower level track name (N0100 is "Track S-1") of `number` now."""
    now = permanent_numbers.filled(number, permanent_numbers.read(), WHERE)
    if now.isdigit():
        return now
    return track_names.names_by_id([now], where=WHERE, levels=[levels.LOWER_TEXT])[now]


def bare(number: str) -> str:
    """A track's name without "Track": N0106 is "W-1"."""
    return printed(number).removeprefix(track_names.TRACK_PREFIX)


def station(station_id: str) -> str:
    """The name of a station of stations.csv now: st:brick is "Brick"."""
    return places.names(station_id, WHERE)
