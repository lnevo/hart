"""The lamps JMRI can show on each signal head, from the mast's appearance type and the aspects of its routes. The LCOS
mast sheets (docs/wiring/scripts/lcos_head_rules.py) compare each head's LCOS settings with them."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

Lamp = Literal["red", "yellow", "green"]
# The lamps each head shows per mast aspect: JMRI's xml/signals/basic/appearance-<type>.xml, top head first.
APPEARANCE: dict[str, dict[str, tuple[Lamp, ...]]] = {
    "one-searchlight": {"Clear": ("green",), "Approach": ("yellow",), "Stop": ("red",)},
    "one-low": {"Clear": ("green",), "Approach": ("yellow",), "Stop": ("red",)},
    "two-searchlight": {
        "Clear": ("green", "red"),
        "Approach": ("yellow", "red"),
        "Stop": ("red", "red"),
        "Diverging Clear": ("red", "green"),
        "Diverging Approach": ("red", "yellow"),
    },
}
APPEARANCE["two-low"] = APPEARANCE["two-searchlight"]
TWO_HEAD = {"two-searchlight", "two-low"}  # top head Main, bottom head Diverged


def diverging(two: bool, clear_aspect: str | None) -> bool | None:
    """Whether a pair's route is diverging: never on a one-head mast; on a two-head mast when the twin's clear-case
    aspect is a Diverging one; None when the twin has no clear case for it."""
    if not two:
        return False
    return clear_aspect.startswith("Diverging") if clear_aspect else None


def aspects(div: bool | None, dest_stop: bool) -> tuple[str | None, str | None]:
    """JMRI's mast aspect on a route with the next mast clear and with it at Stop (basic rule): None where it never
    shows one (no clear case, or a destination JMRI always holds at Stop: a bumper or a mast with no pairs)."""
    if div is None:
        return None, None
    clear = None if dest_stop else ("Diverging Clear" if div else "Clear")
    return clear, "Diverging Approach" if div else "Approach"


def lamps(mtype: str, index: int, shown: Iterable[str | None]) -> set[Lamp]:
    """The lamps JMRI can show on head `index` (0 top or single, 1 bottom) of a `mtype` mast over the mast aspects
    `shown`, plus red."""
    got: set[Lamp] = {"red"}
    for a in shown:
        if a is not None:
            got.add(APPEARANCE[mtype][a][index])
    return got
