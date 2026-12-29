"""The shape of a track plan, found from its track heights and joins alone: the decks, the climbs between them, which
climbs are helixes, and the levels the helixes part the plan into. No height, count or name is expected."""

from __future__ import annotations

import collections
import functools
import heapq
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NamedTuple

LEVEL_CM = 0.05  # a part's ends within this much height are level
SAME_DECK_CM = 3.0  # level track this close in height is one deck: no train of any scale passes under another there
DECK_SHARE = 0.05  # level track with no switch and less than this share of the plan's is a landing, not a deck
TURNOUT_CM = 20.0  # what a turnout counts for beside measured track
STEEPEST_PCT = 15.0  # a part steeper than this is no grade
HELIX_DEG = 360.0
HELIX_SHARE = 0.5  # a climb once round the room, or a folded one, turns as far but lies on itself for less than this
ON_ITSELF_CM = 10.0  # two turns of a helix lie this close in plan
CUT_UNDER_CM = 5.0  # a helix is cut this far under the deck it reaches, or halfway up a lower one

Part = Mapping[str, Any]  # a part as the schematic-maps plugin's plan reader (schematic.anyplan) gives it
Link = tuple[int, int, int, int]  # (part, end, part, end): two ends that meet
Neighbours = Mapping[int, Sequence[tuple[int, int, int]]]  # {part: (its end, part, that part's end)}
Point = tuple[float, float]


class Deck(NamedTuple):
    cm: float  # the height most of its track lies at
    heights: tuple[float, ...]  # the heights its switches sit at, or cm when it has none, lowest first
    parts: frozenset[int]
    track_cm: float
    switches: int


class Climb(NamedTuple):
    """A graded stretch that rises all the way: its ends, the decks they lie on (None when an end lies on none), and
    the way from its lowest end to its highest."""

    parts: frozenset[int]
    foot_cm: float
    top_cm: float
    foot: int | None
    top: int | None
    cm: float
    grade_pct: float
    turn_deg: float
    helix: bool

    @property
    def between(self) -> bool:
        """True for a climb from one deck to another."""
        return self.foot is not None and self.top is not None and self.foot != self.top


class Shape(NamedTuple):
    decks: tuple[Deck, ...]  # lowest first
    climbs: tuple[Climb, ...]
    levels: tuple[tuple[int, ...], ...]  # the decks of each level, lowest first: a helix parts two levels
    steps: tuple[int, ...]  # parts steeper than any track, a fault in the plan: they join nothing

    def level_of(self, deck: int) -> int:
        return next(n for n, decks in enumerate(self.levels) if deck in decks)

    def helixes(self) -> list[Climb]:
        return [c for c in self.climbs if c.helix and c.between]

    def cut_cm(self, climb: Climb) -> float:
        """The height a helix is cut at: under the lowest deck of the level it reaches that lies above its foot."""
        if climb.foot is None or climb.top is None:
            raise ValueError(f"the climb at {climb.foot_cm:g} cm joins no two decks, so nothing cuts it")
        foot = self.decks[climb.foot].cm
        top = min(z for n in self.levels[self.level_of(climb.top)] if (z := self.decks[n].cm) > foot)
        return round(top - min(CUT_UNDER_CM, (top - foot) / 2), 2)


def _rise(p: Part) -> float:
    zs = [e["z"] for e in p["ends"]]
    return max(zs) - min(zs)


def _wrap(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def _points(p: Part) -> list[Point]:
    """Points along a two-ended part, from its first end to its second."""
    a, b = ((e["x"], e["y"]) for e in p["ends"])
    ctrl = p.get("curve") or ()
    out: list[Point] = []
    for s in range(0, len(ctrl) - 3, 3):
        q = ctrl[s : s + 4]
        for u in (k / 8 for k in range(9)):
            w = ((1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u**3)
            out.append((sum(c * v[0] for c, v in zip(w, q)), sum(c * v[1] for c, v in zip(w, q))))
    if not out:
        return [a, b]
    return out if math.dist(out[0], a) <= math.dist(out[0], b) else out[::-1]


def _turn(p: Part, enter: int, leave: int) -> float:
    """How far (degrees, signed) the track turns through part `p` from end `enter` to end `leave`: along its curve, or
    from the headings of its ends, which AnyRail counts the other way round from its x and y."""
    ctrl = p.get("curve")
    if not ctrl:
        return _wrap(180.0 - math.degrees(p["ends"][leave]["a"] - p["ends"][enter]["a"]))
    pts = _points(p)
    tips = (ctrl[1], ctrl[-2]) if math.dist(ctrl[0][:2], pts[0]) < 1e-6 else (ctrl[-2], ctrl[1])
    legs = [(pts[0], tips[0]), *zip(pts, pts[1:]), (tips[1], pts[-1])]
    ways = [math.degrees(math.atan2(d[1] - c[1], d[0] - c[0])) for c, d in legs if math.dist(c[:2], d[:2]) > 1e-6]
    turn = sum(_wrap(b - a) for a, b in zip(ways, ways[1:]))
    return turn if enter == 0 else -turn


def _groups(items: Iterable[int], pairs: Iterable[tuple[int, int]]) -> list[set[int]]:
    root = {i: i for i in items}

    def find(x: int) -> int:
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    for a, b in pairs:
        root[find(a)] = find(b)
    out: dict[int, set[int]] = collections.defaultdict(set)
    for i in root:
        out[find(i)].add(i)
    return sorted(out.values(), key=min)


def _length(p: Part) -> float:
    return float(p["cm"] or TURNOUT_CM)


def _decks(by: Mapping[int, Part]) -> list[Deck]:
    """The level track grouped by height, the height with most track first, each joining a deck within SAME_DECK_CM."""
    found: list[tuple[float, set[int]]] = []
    at: dict[float, set[int]] = collections.defaultdict(set)
    for i, p in by.items():
        if _rise(p) <= LEVEL_CM:
            at[round(p["ends"][0]["z"], 2) + 0.0].add(i)
    size = {z: sum(_length(by[i]) for i in parts) for z, parts in at.items()}
    for z in sorted(at, key=lambda z: (-size[z], z)):
        near = min(found, key=lambda d: abs(d[0] - z), default=None)
        if near and abs(near[0] - z) < SAME_DECK_CM:
            near[1].update(at[z])
        else:
            found.append((z, set(at[z])))
    whole = sum(size.values())
    decks = []
    for z, parts in sorted(found, key=lambda d: d[0]):
        switches = [by[i]["ends"][0]["z"] for i in parts if len(by[i]["ends"]) > 2]
        track = sum(_length(by[i]) for i in parts)
        if switches or track >= DECK_SHARE * whole:
            heights = tuple(sorted({round(s, 2) for s in switches})) or (z,)
            decks.append(Deck(z, heights, frozenset(parts), track, len(switches)))
    return decks


def _way(by: Mapping[int, Part], near: Neighbours, stretch: set[int]) -> tuple[float, list[tuple[int, int, int]]]:
    """(length, [(part, end in, end out)]) of the shortest way from the stretch's lowest end to its highest."""
    ends = [(by[i]["ends"][k]["z"], i, k) for i in sorted(stretch) for k in range(len(by[i]["ends"]))]
    _, start, enter = min(ends)
    top = max(ends)[0]
    heap: list[tuple[float, int, int, tuple[tuple[int, int, int], ...]]] = [(0.0, start, enter, ())]
    seen: set[tuple[int, int]] = set()
    while heap:
        done, i, k, way = heapq.heappop(heap)
        if (i, k) in seen:
            continue
        seen.add((i, k))
        far = done + _length(by[i])
        for out in range(len(by[i]["ends"])):
            if out == k:
                continue
            step = (*way, (i, k, out))
            if by[i]["ends"][out]["z"] >= top - LEVEL_CM:
                return far, list(step)
            for e, j, m in near.get(i, ()):
                if e == out and j in stretch:
                    heapq.heappush(heap, (far, j, m, step))
    return 0.0, []


def _on_itself(by: Mapping[int, Part], way: Sequence[tuple[int, int, int]]) -> float:
    """The share of the way that has the track of another turn (more than 300 degrees on) over or under it."""
    turned = 0.0
    spots: list[tuple[float, Point, float]] = []  # (degrees turned so far, where, the length it stands for)
    for i, k, m in way:
        p = by[i]
        ends = [(p["ends"][e]["x"], p["ends"][e]["y"]) for e in (k, m)]
        pts = ends if len(p["ends"]) > 2 else _points(p)[:: -1 if k else 1]
        turn = _turn(p, k, m)
        spots += [(turned + turn * n / len(pts), q, _length(p) / len(pts)) for n, q in enumerate(pts)]
        turned += turn
    on = sum(w for a, p, w in spots if any(abs(b - a) > 300 and math.dist(p, q) < ON_ITSELF_CM for b, q, _ in spots))
    return on / (sum(w for _, _, w in spots) or 1.0)


def shape(parts: Sequence[Part], links: Sequence[Link]) -> Shape:
    """The decks, climbs and levels of a plan: `parts` as the plan reader gives them, `links` its joins."""
    by = {p["index"]: p for p in parts if len(p["ends"]) > 1}
    links = [k for k in links if k[0] in by and k[2] in by]
    near: dict[int, list[tuple[int, int, int]]] = collections.defaultdict(list)
    for a, ka, b, kb in links:
        near[a].append((ka, b, kb))
        near[b].append((kb, a, ka))
    decks = _decks(by)
    deck_of = {i: n for n, d in enumerate(decks) for i in d.parts}
    steps = {i for i, p in by.items() if _rise(p) > LEVEL_CM and 100 * _rise(p) > STEEPEST_PCT * _length(p)}
    graded = {i for i, p in by.items() if _rise(p) > LEVEL_CM} - steps
    landing = set(by) - graded - steps - set(deck_of)

    @functools.cache
    def way_up(i: int, k: int) -> int:
        """1 when the track rises from end k into the part, -1 when it falls, 0 when level."""
        zs = [e["z"] for e in by[i]["ends"]]
        d = max(zs) + min(zs) - 2 * zs[k]
        return 0 if i in landing or abs(d) <= LEVEL_CM else int(math.copysign(1, d))

    climbing = graded | landing
    pairs = [
        (a, b)
        for a, ka, b, kb in links
        if a in climbing and b in climbing and way_up(a, ka) + way_up(b, kb) in (-1, 0, 1)
    ]

    def deck_at(z: float) -> int | None:
        n = min(range(len(decks)), key=lambda n: abs(decks[n].cm - z), default=None)
        return n if n is not None and abs(decks[n].cm - z) < SAME_DECK_CM else None

    climbs = []
    for stretch in _groups(climbing, pairs):
        if not stretch & graded:
            continue
        zs = [e["z"] for i in stretch for e in by[i]["ends"]]
        cm, way = _way(by, near, stretch)
        turn = abs(sum(_turn(by[i], k, m) for i, k, m in way))
        foot, top = min(zs), max(zs)
        helix = turn > HELIX_DEG and _on_itself(by, way) > HELIX_SHARE
        climbs.append(
            Climb(
                frozenset(stretch),
                round(foot, 2),
                round(top, 2),
                deck_at(foot),
                deck_at(top),
                cm,
                100 * (top - foot) / cm if cm else 0.0,
                turn,
                helix,
            )
        )
    joined = [(c.foot, c.top) for c in climbs if not c.helix and c.foot is not None and c.top is not None]
    levels = sorted((tuple(sorted(g)) for g in _groups(range(len(decks)), joined)), key=lambda g: decks[g[0]].cm)
    climbs.sort(key=lambda c: (c.foot_cm, c.top_cm, c.cm))
    return Shape(tuple(decks), tuple(climbs), tuple(levels), tuple(sorted(steps)))


def level_names(found: Shape, names: Mapping[str, float | None]) -> list[str]:
    """The name of each deck: `names` gives each level's name and about how high its lowest deck lies. A name goes to
    the nearest deck, the closest pair first; a deck no name reaches takes the name of the nearest named deck of its
    own level, or "level-3" when its level has none."""
    pairs = sorted(
        (abs(d.cm - z), n, name) for name, z in names.items() if z is not None for n, d in enumerate(found.decks)
    )
    named: dict[int, str] = {}
    for _, n, name in pairs:
        if n not in named and name not in named.values():
            named[n] = name
    out = []
    for n, deck in enumerate(found.decks):
        level = found.level_of(n)
        kin = [m for m in found.levels[level] if m in named]
        out.append(named[min(kin, key=lambda m: abs(found.decks[m].cm - deck.cm))] if kin else f"level-{level + 1}")
    return out
