"""The switches of an AnyRail plan (.any) with the IDs AnyRail keeps on each, and the match of a plan's switches to
those of an earlier one (ADR-033, amendment of 2026-12-29).

A switch here is one set of points: a turnout, each half of a crossover, each half of a three-way. Its legs are the
plan graph's: A the points, B the straight leg, C the diverging one."""

from __future__ import annotations

import math
import re
import struct
from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

import le_common as lc
from hartlib.layout.relabel_places import PLACE_CM, PLACE_Z_CM, PX_PER_CM

# AnyRail writes a piece's GUID as a length-prefixed text of 36 characters
GUID = re.compile(rb"\x24\x00{7}([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")
SAME_CM, SAME_SHARE = 2.0, 0.05  # two runs are the same length within the larger of these


class Reach(NamedTuple):
    """What a leg's track leads to: a switch and its leg, or a track end ("" and "")."""

    to: str
    leg: str
    cm: float


class Switch(NamedTuple):
    guid: str
    element: str  # AnyRail's own number of the piece; the second half of a three-way has a b after it
    kind: str  # turnout, threeway, double_crossover
    hand: str
    x: float
    y: float
    z: float
    legs: dict[str, Reach]


Switches = Mapping[str, Switch]


class Match(NamedTuple):
    found: dict[str, str]  # {the new plan's switch: the earlier plan's}
    looks_like: dict[str, str]  # {a switch of the earlier plan not found: the new plan's switch most like it}


def element_number(data: bytes, name_at: int) -> int | None:
    """AnyRail's number of the part whose name record starts at `name_at`; None when the bytes before it do not read.
    They are the object number, the element number, the label typed in AnyRail (its length, then the text) and eight
    bytes of a number. A text holds no zero byte and its length always ends in one, so there is one way to read it."""
    end = name_at - 8
    text = data.rfind(b"\0", 0, max(end, 0)) + 1
    length_at = text - 8
    if length_at < 8 or struct.unpack_from("<Q", data, length_at)[0] != end - text:
        return None
    return struct.unpack_from("<I", data, length_at - 4)[0]


def _ids(path: Path, parts: Iterable[Mapping[str, Any]]) -> dict[int, tuple[str, str]]:
    """{a part's index: (GUID, element number)}; the GUID is empty in a file saved by an AnyRail that kept none."""
    data = path.read_bytes()
    at = [(p["index"], p["offset"]) for p in parts]
    out = {}
    for (index, start), (_next, end) in zip(at, [*at[1:], (0, len(data))]):
        guid = GUID.search(data, start, end)
        element = element_number(data, start)
        if element is None:
            raise lc.BuildError(f"{path}: the element number of part {index} (byte {start}) cannot be read")
        out[index] = guid.group(1).decode() if guid else "", str(element)
    return out


def read(path: Path) -> tuple[dict[str, Switch], dict[str, dict[str, Any]]]:
    """({element: Switch}, {element: its plan graph node}) of the plan's railroad."""
    parts = lc.plugin_module("anyplan").read(path)
    ids = _ids(path, parts)
    graph = lc.plugin_module("any_graph").read(path, largest=True)
    of: dict[str, tuple[str, dict[str, Any]]] = {}
    for key, node in graph["nodes"].items():
        if node["kind"] != "end":
            index = node["label"][1:]
            of[key] = ids[int(index.rstrip("b"))][1] + ("b" if index.endswith("b") else ""), node
    legs: defaultdict[str, dict[str, Reach]] = defaultdict(dict)
    for e in graph["edges"]:
        for (a, port), (b, far) in (((e["u"], e["up"]), (e["v"], e["vp"])), ((e["v"], e["vp"]), (e["u"], e["up"]))):
            if a in of:
                legs[of[a][0]][port] = Reach(of[b][0], far, e["cm"]) if b in of else Reach("", "", e["cm"])
    switches = {}
    for element, node in of.values():
        index = int(node["label"][1:].rstrip("b"))
        x, y = (round(c / PX_PER_CM, 1) for c in node["xy"])
        hand = "R" if node["hand"] > 0 else "L"
        switches[element] = Switch(
            ids[index][0], element, parts[index]["kind"], hand, x, y, node["z"], dict(sorted(legs[element].items()))
        )
    return switches, {element: node for element, node in of.values()}


def apart(a: Switch, b: Switch) -> float:
    return math.dist((a.x, a.y, a.z), (b.x, b.y, b.z))


def _same_type(a: Switch, b: Switch) -> bool:
    return (a.kind, a.hand) == (b.kind, b.hand)


def _same_place(a: Switch, b: Switch) -> bool:
    return math.dist((a.x, a.y), (b.x, b.y)) <= PLACE_CM and abs(a.z - b.z) <= PLACE_Z_CM


def _piece(s: Switch) -> Hashable:
    return s.guid, s.element.endswith("b")


def _one_to_one(pairs: Iterable[tuple[str, str]]) -> dict[str, str]:
    """The pairs in which neither side is in another pair."""
    left, right = defaultdict(set), defaultdict(set)
    for n, o in pairs:
        left[n].add(o)
        right[o].add(n)
    return {n: next(iter(os)) for n, os in left.items() if len(os) == 1 and len(right[next(iter(os))]) == 1}


def match(old: Switches, new: Switches) -> Match:
    """A new switch is an old one when it has its GUID and type, and either stands at its place or, with no other
    switch of the old plan at that place, has at least half its neighbours. With no GUID to go by, the same place, type
    and every neighbour make it the old one, rebuilt. Anything else is not matched."""
    pairs = [(n, o) for n in new for o in old if _same_type(new[n], old[o])]
    by_guid = _one_to_one((n, o) for n, o in pairs if new[n].guid and _piece(new[n]) == _piece(old[o]))
    by_place = _one_to_one((n, o) for n, o in pairs if _same_place(new[n], old[o]))
    likely = by_place | by_guid

    def neighbours(n: str, o: str) -> float:
        a, b = new[n].legs, old[o].legs
        return sum(leg in a and leg in b and same_reach(a[leg], b[leg]) for leg in a.keys() | b.keys()) / len(a | b)

    def same_reach(a: Reach, b: Reach) -> bool:
        return (likely.get(a.to, ""), a.leg) == (b.to, b.leg) and abs(a.cm - b.cm) <= max(
            SAME_CM, SAME_SHARE * max(a.cm, b.cm)
        )

    found = {}
    for n, o in likely.items():
        at = by_place.get(n)
        if n in by_guid:
            ok = at == o or (at is None and neighbours(n, o) >= 0.5)
        else:
            ok = o not in by_guid.values() and neighbours(n, o) == 1
        if ok:
            found[n] = o
    looks_like = {}
    left = [n for n in new if n not in found]
    with_guid = {o: n for n, o in by_guid.items()}
    for o in old.keys() - set(found.values()):
        near = [n for n in left if _same_type(new[n], old[o])]
        if o in with_guid:
            looks_like[o] = with_guid[o]
        elif near:
            looks_like[o] = min(near, key=lambda n: apart(new[n], old[o]))
    return Match(found, looks_like)
