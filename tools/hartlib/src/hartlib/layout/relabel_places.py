"""The `relabel` edit of plan_overrides.json: which plan switch each of its places (a position in the plan) is."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from typing import Any

from ..core.errors import HartlibError

PX_PER_CM = 12 / 2.54  # the plan graph's xy: 12 px per inch of plan
PLACE_CM, PLACE_Z_CM = 2.0, 0.5  # the plugin's own reach (schematic.edits PLACE_CM, HEIGHT_CM)


class TrackNameError(HartlibError, ValueError):
    """A plan graph, plan override section or name store that does not give a track its name."""


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_place(place: Any) -> bool:
    if not isinstance(place, dict) or set(place) - {"alias"} != {"cm", "z", "label"}:
        return False
    cm, label = place["cm"], place["label"]
    return (
        isinstance(cm, list)
        and len(cm) == 2
        and all(map(_is_number, (*cm, place["z"])))
        and isinstance(label, str)
        and bool(label.strip())
    )


def nodes_at(place: Mapping[str, Any], nodes: Mapping[str, Any]) -> list[str]:
    """The ids of the plan switches that stand at a place."""
    return [
        n
        for n, d in nodes.items()
        if d["kind"] != "end"
        and math.dist([c / PX_PER_CM for c in d["xy"]], place["cm"]) <= PLACE_CM
        and (d.get("z") is None or abs(d["z"] - place["z"]) <= PLACE_Z_CM)
    ]


def _at_place(place: Any, nodes: Mapping[str, Any]) -> str:
    if not _is_place(place):
        raise TrackNameError(f'a relabel place is {{"cm": [x, y], "z": height, "label": number}}, not {place!r}')
    hits = [str(nodes[n].get("label") or n) for n in nodes_at(place, nodes)]
    if len(hits) != 1:
        raise TrackNameError(
            f"relabel to {place['label']}: {len(hits)} plan switches ({', '.join(hits) or 'none'}) within "
            f"{PLACE_CM:g} cm of {place['cm']} at height {place['z']:g} cm, not one"
        )
    return hits[0]


def relabel_map(section: Mapping[str, Any], nodes: Mapping[str, Any]) -> dict[str, str]:
    """{plan label, or the node id of a switch with none: drawing label} of a plan override section's `relabel` edits,
    later edits over earlier ones. `nodes`: the plan graph's, in which each edit's `places` are looked up.
    TrackNameError: an edit with no places, a place not one switch, a half with no alias."""
    placed: dict[str, dict[str, Any]] = {}
    for e in section.get("edits", ()):
        if e.get("op") != "relabel":
            continue
        places = e.get("places")
        if not isinstance(places, list) or not places or {"map", "within", "px_per_cm"} & set(e):
            raise TrackNameError("a relabel edit needs `places`, one per switch, and no map, within or px_per_cm")
        found: dict[str, dict[str, Any]] = {}
        for p in places:
            old = _at_place(p, nodes)
            if old in found:
                raise TrackNameError(
                    f"relabel to {found[old]['label']} and to {p['label']}: both places are plan switch {old}"
                )
            found[old] = p
        placed.update(found)
    shared = Counter(p["label"] for p in placed.values())
    bare = sorted({p["label"] for p in placed.values() if shared[p["label"]] > 1 and not p.get("alias")})
    if bare:
        raise TrackNameError(f"relabel to {', '.join(bare)}: places share the number, and each needs an `alias`")
    return {old: p["label"] for old, p in placed.items()}
