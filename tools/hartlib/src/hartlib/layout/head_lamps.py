"""The lamps JMRI can show on each signal head, from the stored Signal Mast Logic snapshot (sml_resolved.json,
written by docs/wiring/scripts/sml_snapshot.py) and the mast's appearance type, and the pins a head takes for them.

A head has only the pins it lights (the owner's rule in docs/wiring/README.md, "Digicon heads and OU boards"): 1 when
it is pinned red, 2 when JMRI shows it red and yellow only (Clear on the yellow pin), otherwise 3. The LCOS mast
sheets (docs/wiring/scripts/lcos_head_rules.py) set each head up from the same lamps; the main and upper device map
(jmri/build/schematic/device_map_nodes.py) gives each head that many pins."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from ..core.errors import HartlibError
from .level_masts import SML_SNAPSHOT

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
FULL = 3  # R, Y and G: a head the snapshot does not know yet keeps all three


class SnapshotReadError(HartlibError):
    """sml_resolved.json cannot be read; the message names the file."""


def read(path: Path = SML_SNAPSHOT) -> dict[str, Any]:
    """The snapshot as stored: its masts list and pairs (source, dest, enabled, turnouts, blocks, clear_aspect)."""
    try:
        snap = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotReadError(f"{path}: {exc}") from exc
    if not isinstance(snap, dict) or not isinstance(snap.get("pairs"), list) or "masts" not in snap:
        raise SnapshotReadError(f"{path}: no pairs or masts list")
    return snap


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


def pins(lit: Iterable[Lamp]) -> int:
    """The pins a head with lamps `lit` takes: 1 pinned red, 2 red and yellow, else 3."""
    got = set(lit) | {"red"}
    return 1 if got == {"red"} else 2 if "green" not in got else 3


def coordinated(snap: Mapping[str, Any]) -> set[str]:
    """The masts with a pair stored disabled: the twin's tables disable only the pairs of the masts signal_coordinator
    runs (hartlib.layout.tables_sml.disable_digicon)."""
    return {p["source"] for p in snap["pairs"] if not p.get("enabled", True)}


def routes(snap: Mapping[str, Any], digicon: Iterable[str] | None = None) -> dict[str, list[tuple[str, str | None]]]:
    """Each source mast's routes as (destination, the twin's clear-case aspect): its enabled pairs, and the disabled
    pairs of the `digicon` masts (signal_coordinator runs those, so JMRI still lights their heads; None: coordinated)."""
    keep = coordinated(snap) if digicon is None else set(digicon)
    out: dict[str, list[tuple[str, str | None]]] = {}
    for p in snap["pairs"]:
        if p.get("enabled", True) or p["source"] in keep:
            out.setdefault(p["source"], []).append((p["dest"], p.get("clear_aspect")))
    return out


def mast_pins(
    snap: Mapping[str, Any],
    mast: str,
    mtype: str,
    heads: int,
    by_source: Mapping[str, Sequence[tuple[str, str | None]]],
) -> tuple[int, ...]:
    """The pins of each head of `mast` (its user name), top first: from its routes in `by_source` (routes()); FULL
    for every head of a mast the snapshot does not list yet (no twin run since it was added)."""
    if mast not in set(snap["masts"]) or mtype not in APPEARANCE:
        return (FULL,) * heads
    two = mtype in TWO_HEAD
    shown = [
        a for dest, clear in by_source.get(mast, ()) for a in aspects(diverging(two, clear), not by_source.get(dest))
    ]
    return tuple(pins(lamps(mtype, i, shown)) for i in range(heads))
