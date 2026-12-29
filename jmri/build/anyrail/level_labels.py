"""Places the switch labels of a level drawing (levels_svg.py) clear of every track and of each other. Plan centimetres."""

from __future__ import annotations

import collections
import functools
import math
from collections.abc import Iterable, Iterator, Sequence
from typing import NamedTuple

Point = tuple[float, float]
Line = tuple[float, float, float, float]  # (x1, y1, x2, y2)

TRACK_GAP_CM = 2.0  # from a label's box to a track's centre line, half of the drawn line included
LABEL_GAP_CM = 4.0  # between two boxes, and from a box to another label's leader
BESIDE_CM = 4.0  # a box this close to its own switch needs no leader, unless another switch is about as close
UNSURE_CM = 2.0  # another switch less than this much farther than the box's own makes the box unclear ...
UNSURE_COST_CM = 10.0  # ... which counts as this much more distance
CROSSING_CM = 15.0  # a leader square across a track counts as this much more distance, a slanting one as more
FARTHEST_CM = 150
CELL_CM = 20.0


class LabelError(ValueError):
    pass


class Box(NamedTuple):
    x: float
    y: float
    w: float
    h: float

    def grown(self, by: float) -> Box:
        return Box(self.x - by, self.y - by, self.w + 2 * by, self.h + 2 * by)

    def nearest(self, q: Point) -> Point:
        return (min(max(q[0], self.x), self.x + self.w), min(max(q[1], self.y), self.y + self.h))

    def overlaps(self, o: Box) -> bool:
        return self.x < o.x + o.w and o.x < self.x + self.w and self.y < o.y + o.h and o.y < self.y + self.h

    def meets(self, s: Line) -> bool:
        """True when any part of line s lies inside the box."""
        t0, t1 = 0.0, 1.0
        for start, step, low, size in ((s[0], s[2] - s[0], self.x, self.w), (s[1], s[3] - s[1], self.y, self.h)):
            if step == 0:
                if not low < start < low + size:
                    return False
                continue
            a, b = sorted(((low - start) / step, (low + size - start) / step))
            t0, t1 = max(t0, a), min(t1, b)
        return t0 < t1

    def distance(self, s: Line) -> float:
        """The shortest distance from the box to line s."""
        if self.meets(s):
            return 0.0
        corners = [(x, y) for x in (self.x, self.x + self.w) for y in (self.y, self.y + self.h)]
        ends = (s[:2], s[2:])
        return min(*(to_segment(c, *ends) for c in corners), *(math.dist(e, self.nearest(e)) for e in ends))


def label_box(x: float, y: float, text: str) -> Box:
    """The plate drawn behind a switch label whose text starts at (x, y)."""
    return Box(x - 0.8, y - 7.6, 4.4 * len(text) + 1.6, 10.0)


class Switch(NamedTuple):
    label: str
    at: Point
    lines: list[Line]


class Placed(NamedTuple):
    label: str
    x: float
    y: float
    leader: Line | None
    cost: float

    @property
    def box(self) -> Box:
        return label_box(self.x, self.y, self.label)


def crossing(p1: Sequence[float], p2: Sequence[float], q1: Sequence[float], q2: Sequence[float]) -> Point | None:
    """(t, u) where segment p1-p2 crosses segment q1-q2 at p1 + t (p2 - p1) = q1 + u (q2 - q1), or None when they do
    not cross (touching at an end, or running along each other, does not count)."""
    rx, ry = p2[0] - p1[0], p2[1] - p1[1]
    sx, sy = q2[0] - q1[0], q2[1] - q1[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    qx, qy = q1[0] - p1[0], q1[1] - p1[1]
    t, u = (qx * sy - qy * sx) / den, (qx * ry - qy * rx) / den
    return (t, u) if 0 < t < 1 and 0 < u < 1 else None


def to_segment(q: Sequence[float], a: Sequence[float], b: Sequence[float]) -> float:
    """Distance in plan from point q to segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d2 = dx * dx + dy * dy
    t = 0.0 if d2 == 0 else max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / d2))
    return math.dist(q[:2], (a[0] + t * dx, a[1] + t * dy))


class Tracks:
    """Every drawn track line, found by the squares of the plan it runs through."""

    def __init__(self, lines: Iterable[Line]) -> None:
        self.cells: dict[tuple[int, int], list[Line]] = collections.defaultdict(list)
        for s in lines:
            for cell in self._cells(s):
                self.cells[cell].append(s)

    @staticmethod
    def _cells(s: Line) -> Iterator[tuple[int, int]]:
        (x0, x1), (y0, y1) = sorted((s[0], s[2])), sorted((s[1], s[3]))
        for i in range(math.floor(x0 / CELL_CM), math.floor(x1 / CELL_CM) + 1):
            for j in range(math.floor(y0 / CELL_CM), math.floor(y1 / CELL_CM) + 1):
                yield i, j

    def near(self, s: Line) -> set[Line]:
        """The lines in the squares that s, or the box with s as its diagonal, runs through."""
        return {o for cell in self._cells(s) for o in self.cells.get(cell, ())}

    def clear(self, box: Box) -> bool:
        b = box.grown(TRACK_GAP_CM)
        return not any(b.meets(s) for s in self.near((b.x, b.y, b.x + b.w, b.y + b.h)))


@functools.cache
def _spots(text: str) -> list[tuple[float, Point]]:
    """Text positions relative to a switch, nearest box first; of two as near, the upper and then the right one."""
    at = [(float(x), float(y)) for x in range(-FARTHEST_CM, FARTHEST_CM) for y in range(-FARTHEST_CM, FARTHEST_CM)]
    far = [(round(math.dist((0, 0), label_box(*q, text).nearest((0, 0))), 2), q) for q in at]
    return sorted(far, key=lambda f: (f[0], f[1][1], -f[1][0]))


def _leader(switch: Switch, box: Box) -> Line:
    """The line from the box towards the middle of its switch, up to where it meets the switch."""
    a, b = box.nearest(switch.at), switch.at
    t = min((hit[0] for s in switch.lines if (hit := crossing(a, b, s[:2], s[2:]))), default=1.0)
    return (*a, a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def _crossing_cost(leader: Line, tracks: Tracks) -> float:
    cost = 0.0
    a, b = leader[:2], leader[2:]
    for s in tracks.near(leader):
        if crossing(a, b, s[:2], s[2:]):
            rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], s[2] - s[0], s[3] - s[1]
            cost += CROSSING_CM * math.hypot(rx, ry) * math.hypot(sx, sy) / abs(rx * sy - ry * sx)
    return cost


def _apart(box: Box, leader: Line, placed: Iterable[Placed]) -> bool:
    """True when the box and its leader keep clear of the labels and leaders already placed."""
    for p in placed:
        if box.grown(LABEL_GAP_CM).overlaps(p.box) or p.box.grown(LABEL_GAP_CM).meets(leader):
            return False
        if p.leader and (
            box.grown(LABEL_GAP_CM).meets(p.leader) or crossing(leader[:2], leader[2:], p.leader[:2], p.leader[2:])
        ):
            return False
    return True


def _place(switch: Switch, tracks: Tracks, others: Sequence[Switch], placed: Sequence[Placed]) -> Placed:
    """The cheapest clean spot: the distance from the switch, and more for each track its leader would cross."""
    best: Placed | None = None
    for far, (dx, dy) in _spots("0" * len(switch.label)):
        if best and far >= best.cost:
            break
        x, y = round(switch.at[0] + dx, 1), round(switch.at[1] + dy, 1)
        box = label_box(x, y, switch.label)
        if not tracks.clear(box):
            continue
        leader = _leader(switch, box)
        if not _apart(box, leader, placed):
            continue
        across = _crossing_cost(leader, tracks)
        if best and far + across >= best.cost:
            continue
        own = min(box.distance(s) for s in switch.lines)
        unsure = any(box.distance(s) < own + UNSURE_CM for o in others for s in o.lines)
        cost = round(far + across + UNSURE_COST_CM * unsure, 2)
        if best and cost >= best.cost:
            continue
        beside = not across and not unsure and own <= BESIDE_CM
        best = Placed(switch.label, x, y, None if beside else leader, cost)
    if best is None:
        raise LabelError(f"no clear spot for the label of switch {switch.label} within {FARTHEST_CM} cm")
    return best


def place(switches: Sequence[Switch], track: Iterable[Line]) -> list[Placed]:
    """Each switch's label, in the order given; the ones with the least room near them are placed first."""
    tracks = Tracks([*track, *(s for w in switches for s in w.lines)])
    others = [[*switches[:n], *switches[n + 1 :]] for n in range(len(switches))]
    alone = [_place(w, tracks, others[n], ()).cost for n, w in enumerate(switches)]
    done: dict[int, Placed] = {}
    for n in sorted(range(len(switches)), key=lambda n: (-alone[n], n)):
        done[n] = _place(switches[n], tracks, others[n], list(done.values()))
    return [done[n] for n in range(len(switches))]
