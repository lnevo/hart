from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal
from collections.abc import Iterable, Mapping

from hartlib.layout import head_lamps

import sml_snapshot
from lcos_bumper_side import BumperSideError, in_path_order as _in_path_order, leaves, os_at as _os_at
from build_lcos_node_pages import APPEARANCE, TWO_HEAD, Head, mast_type
from lcos_compare import RANK
from lcos_setup import LCOS_ASPECT, Aspect, Lamp

# Why a turnout of the kept routes is checked or not, as the page tags it.
OWN_ROUTE = "own route"
BOTH_WAYS = "not checked: needed both ways"
NOT_EVERY_ROUTE = "not checked: not on every route"
MOTION_BOTH_WAYS = "motion only: needed both ways"
SPLIT = "split: Normal clear, Reverse Approach"
SPLIT_R = "split: Reverse clear, Normal Approach"
PAST_SPLIT = "not checked: past the split"
UNLIT = "Stop toward {}: a route this head does not light"
BUMPER_SIDE = {"N": "bumper side: Normal clear, Reverse Approach", "R": "bumper side: Reverse clear, Normal Approach"}


@dataclass(frozen=True)
class Watch:
    """One occupancy sensor a route watches, with the layout blocks that report through it."""

    sensor: str
    blocks: tuple[str, ...]

    def json(self) -> dict[str, Any]:
        return {"sensor": self.sensor, "blocks": list(self.blocks)}


@dataclass(frozen=True)
class Route:
    """An enabled SML pair from a mast, as the sheets show it."""

    dest: str
    dest_stop: bool  # the destination is always at Stop in JMRI: a bumper or a mast with no pairs
    diverging: bool | None  # None: a two-head mast whose pair has no clear case in the twin
    turnouts: tuple[sml_snapshot.Turnout, ...]
    stop: tuple[Watch, ...]
    approach: tuple[Watch, ...]
    twin_aspect: str | None
    next_turnouts: tuple[sml_snapshot.Turnout, ...] = ()  # the destination needs each so on every one of its pairs
    next_varies: tuple[str, ...] = ()  # the destination's other turnouts: its route choice
    digicon: bool = False  # a disabled pair of a Digicon mast: signal_coordinator runs it, not ABS

    @property
    def next_clear(self) -> str | None:
        """JMRI's mast aspect with the next mast clear; None when it never is (hartlib.layout.head_lamps.aspects)."""
        return head_lamps.aspects(self.diverging, self.dest_stop)[0]

    @property
    def next_stop(self) -> str | None:
        return head_lamps.aspects(self.diverging, self.dest_stop)[1]


@dataclass(frozen=True)
class Check:
    """A turnout the head checks: its safe alignment (N, R, or ANY for Motion only), the aspect it sets when the
    turnout is not there (Motion only: while it moves), and the reason the page shows."""

    name: str
    clear: Literal["N", "R", "ANY"]
    otherwise: Aspect
    reason: str = OWN_ROUTE

    @property
    def motion_only(self) -> bool:
        return self.clear == "ANY"


@dataclass(frozen=True)
class Split:
    """Where a head's kept routes part (ruling 11): the switch they need both ways, the blocks every kept route
    passes before its OS block, and that OS block; the head's Stop blocks are both. `clear` is the switch's clear
    position (ruling 13): Normal, unless every kept route on the Normal side ends where JMRI holds the next signal at
    Stop (a bumper) and a route on the Reverse side does not; the other side then gets the Approach."""

    switch: str
    before: tuple[Watch, ...]
    os: Watch
    clear: Literal["N", "R"] = "N"

    @property
    def reason(self) -> str:
        return SPLIT if self.clear == "N" else SPLIT_R


@dataclass(frozen=True)
class Skip:
    """A turnout of the head's kept routes that it leaves unchecked, and why."""

    name: str
    reason: str


def jmri_lamps(mtype: str, routes: Iterable[Route], head: Head) -> set[Lamp]:
    """The lamps JMRI can show on `head`: its lamp in each JMRI aspect of every route, plus red
    (hartlib.layout.head_lamps.lamps, which the device map's pin counts read too)."""
    return head_lamps.lamps(mtype, head.lamp, (a for r in routes for a in (r.next_clear, r.next_stop)))


def _watches(blocks: Iterable[sml_snapshot.Block]) -> list[Watch]:
    """One Watch per sensor, in the order the sensors first appear, each with its layout blocks."""
    order: dict[str, list[str]] = {}
    for b in blocks:
        names = order.setdefault(b.sensor, [])
        if b.name not in names:
            names.append(b.name)
    return [Watch(s, tuple(n)) for s, n in order.items()]


def approach_watches(dest_pairs: list[sml_snapshot.Pair]) -> list[Watch]:
    """The sensors the destination watches on every one of its own pairs (none when it has none)."""
    if not dest_pairs:
        return []
    first = _watches(dest_pairs[0].blocks)
    common = set.intersection(*({b.sensor for b in p.blocks} for p in dest_pairs))
    names: dict[str, list[str]] = {}
    for p in dest_pairs:
        for b in p.blocks:
            if b.sensor in common and b.name not in names.setdefault(b.sensor, []):
                names[b.sensor].append(b.name)
    return [Watch(w.sensor, tuple(names[w.sensor])) for w in first if w.sensor in common]


def next_turnouts(dest_pairs: list[sml_snapshot.Pair]) -> tuple[list[sml_snapshot.Turnout], list[str]]:
    """(the turnouts the destination needs in one position on every one of its pairs, in its first pair's order;
    its other turnouts, which pick between its routes)."""
    if not dest_pairs:
        return [], []
    sets = [{(t.name, t.need) for t in p.turnouts} for p in dest_pairs]
    common = set.intersection(*sets)
    fixed = [t for t in dest_pairs[0].turnouts if (t.name, t.need) in common]
    others = sorted({t.name for p in dest_pairs for t in p.turnouts} - {t.name for t in fixed})
    return fixed, others


def mast_routes(mast: Mapping[str, Any], by_source: Mapping[str, list[sml_snapshot.Pair]]) -> list[Route]:
    two = mast_type(mast) in TWO_HEAD
    out = []
    for p in by_source.get(mast["mast"], []):
        dest_pairs = by_source.get(p.dest, [])
        stop = _watches(p.blocks)
        mine = {w.sensor for w in stop}
        approach = [w for w in approach_watches(dest_pairs) if w.sensor not in mine]
        diverging = head_lamps.diverging(two, p.clear_aspect)
        fixed, others = next_turnouts(dest_pairs)
        out.append(
            Route(
                p.dest,
                not dest_pairs,
                diverging,
                p.turnouts,
                tuple(stop),
                tuple(approach),
                p.clear_aspect,
                tuple(fixed),
                tuple(others),
                not p.enabled,
            )
        )
    return out


def lamp(mtype: str, aspect: str | None, head: Head) -> str | None:
    """What `head` shows, as an LCOS aspect, when its mast shows `aspect`."""
    return None if aspect is None else LCOS_ASPECT[APPEARANCE[mtype][aspect][head.lamp]]


def lights(mtype: str, route: Route, head: Head) -> bool:
    return any(lamp(mtype, a, head) not in (None, "Stop") for a in (route.next_clear, route.next_stop))


def _names(items: Iterable[str], word: str = "and") -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def kept_routes(mast: Mapping[str, Any], head: Head, lit: list[Route]) -> list[Route]:
    """The routes the head keeps of those JMRI lights it for (ruling 9): when they need the mast's own plant switch
    both ways, those that agree with the position most of them need; on a tie a top or single head keeps Main (N)
    and a bottom head Diverged (R). A route that does not name the plant switch is kept."""
    plant = f"Switch {mast['switch']}" if mast["switch"] else ""
    count = {"N": 0, "R": 0}
    for r in lit:
        for t in r.turnouts:
            if t.name == plant:
                count[t.need] += 1
    if not (count["N"] and count["R"]):
        return list(lit)
    keep = "N" if count["N"] > count["R"] else "R" if count["R"] > count["N"] else ("R" if head.role == "B" else "N")
    return [r for r in lit if all(t.need == keep for t in r.turnouts if t.name == plant)]


def find_split(kept: list[Route]) -> Split | None:
    """The switch the kept routes part at (ruling 11): of the switches they need both ways that every kept route
    passes, the one whose OS block (OS Switch N, or N with a letter) comes first on the first route; with the blocks
    every kept route passes before that OS block (in the first route's order) and the OS block. None when no such
    switch: the head keeps ruling 9."""
    needs: dict[str, set[str]] = {}
    for r in kept:
        for t in r.turnouts:
            needs.setdefault(t.name, set()).add(t.need)
    found: list[tuple[int, str, list[int]]] = []
    for name, got in needs.items():
        if len(got) < 2:
            continue
        at = [_os_at(r, name) for r in kept]
        if min(at) >= 0:
            found.append((at[0], name, at))
    if not found:
        return None
    _, name, at = min(found)
    os_watch = kept[0].stop[at[0]]
    common = set.intersection(*({w.sensor for w in r.stop[:i]} for r, i in zip(kept, at))) - {os_watch.sensor}

    def bumpers(pos: str) -> bool:
        return all(r.dest_stop for r in kept for t in r.turnouts if t.name == name and t.need == pos)

    clear: Literal["N", "R"] = "R" if bumpers("N") and not bumpers("R") else "N"
    return Split(name, tuple(w for w in kept[0].stop[: at[0]] if w.sensor in common), os_watch, clear)


def _past(kept: list[Route], name: str, split: str) -> bool:
    """`name` lies past the `split` switch: no kept route passes its OS block at or before the split's OS block. A
    switch the routes reach first is not past the split and keeps ruling 9."""
    for r in kept:
        at, cut = _os_at(r, name), _os_at(r, split)
        if at >= 0 and (cut < 0 or at <= cut):
            return False
    return True


def unlit_checks(
    kept: list[Route], unlit: Iterable[Route], turnouts: list[Check], split: Split | None
) -> tuple[list[Check], list[dict[str, str]]]:
    """(the checks ruling 13 adds, the differences they make). On a split head, a route of the mast the head does not
    light that its `turnouts` leave at a proceed aspect gets a check on the first switch where it leaves the head's
    kept routes: clear where the kept routes go, Stop when set toward the unlit route. Where a kept route does not use
    that switch, LCOS also stops the head toward it while the switch is set the other way, which JMRI does not."""
    if not split:
        return [], []
    added: list[Check] = []
    toward: dict[str, list[str]] = {}
    for r in unlit:
        if lcos_outcome(r, (), turnouts + added, {}) == "Stop":
            continue
        for t in _in_path_order(r):
            goes = {kt.need for k in kept for kt in k.turnouts if kt.name == t.name}
            if goes and t.need not in goes:
                if t.name not in toward:
                    added.append(Check(t.name, next(iter(goes)), "Stop"))  # type: ignore[arg-type]
                toward.setdefault(t.name, []).append(r.dest)
                break
    out: list[Check] = []
    diffs: list[dict[str, str]] = []
    for c in added:
        dests = _names(toward[c.name], "or")
        out.append(Check(c.name, c.clear, "Stop", UNLIT.format(dests)))
        free = [k.dest for k in kept if not any(t.name == c.name for t in k.turnouts)]
        if free:
            other = "Normal" if c.clear == "R" else "Reverse"
            diffs.append(
                {
                    "kind": "unlit_route_check",
                    "text": f"LCOS: {c.name} is checked to keep this head red toward {dests}, so it also stops "
                    f"the head toward {_names(free, 'or')} while {c.name} is {other}; JMRI does not.",
                }
            )
    return out, diffs


def bumper_side_checks(
    kept: list[Route], turnouts: list[Check], split: Split | None
) -> tuple[list[Check], list[dict[str, str]]]:
    """(the checks ruling 14 adds, the differences they make). On the clear side of a split, each switch where a kept
    route to a bumper leaves the kept routes to a mast (lcos_bumper_side.leaves) and that `turnouts` do not check yet:
    clear toward the masts, Approach toward the bumper. A kept route that does not cross the switch and would show
    a better aspect while it is set toward the bumper is a difference (bumper_side_check); JMRI does not drop it."""
    if not split:
        return [], []
    have = {c.name: c.clear for c in turnouts}
    found = leaves(kept, split.switch, split.clear)
    for lv in found:
        if have.get(lv.switch, lv.clear) != lv.clear:
            raise BumperSideError(
                f"split {split.switch}: {lv.switch} is already checked clear {have[lv.switch]}, "
                f"but {_names(lv.bumpers, 'and')} need it clear {lv.clear}"
            )
    new = [lv for lv in found if lv.switch not in have]
    out = [Check(lv.switch, lv.clear, "Approach", BUMPER_SIDE[lv.clear]) for lv in new]
    diffs: list[dict[str, str]] = []
    for c, lv in zip(out, new):
        away = sml_snapshot.Turnout(c.name, "R" if c.clear == "N" else "N")
        hit = [
            k.dest
            for k in kept
            if not k.dest_stop
            and all(t.name != c.name for t in k.turnouts)
            and lcos_outcome(replace(k, turnouts=k.turnouts + (away,)), (), turnouts + out, {})
            != lcos_outcome(k, (), turnouts + out, {})
        ]
        if hit:
            diffs.append(
                {
                    "kind": "bumper_side_check",
                    "text": f"LCOS: {c.name} is checked to show Approach toward {_names(lv.bumpers, 'or')}, so it also "
                    f"drops this head to Approach toward {_names(hit, 'or')} while {c.name} is "
                    f"{'Reverse' if c.clear == 'N' else 'Normal'}; JMRI does not.",
                }
            )
    return out, diffs


def lcos_outcome(route: Route, occupied: Iterable[str], turnouts: list[Check], blocks: Mapping[str, Aspect]) -> Aspect:
    """What the head shows with `route`'s turnouts and its destination's fixed turnouts set and the sensors
    `occupied`: it starts at Clear, each checked turnout away from its safe alignment and each occupied checked block
    applies its aspect, and the most restrictive wins (ruling 9). A Motion only check has no effect at rest; a checked
    turnout neither the route nor its destination names is taken to be at its safe alignment."""
    shown: Aspect = "Clear"
    at = {t.name: t.need for t in route.next_turnouts}
    at.update({t.name: t.need for t in route.turnouts})
    for c in turnouts:
        if not c.motion_only and at.get(c.name, c.clear) != c.clear and RANK[c.otherwise] > RANK[shown]:
            shown = c.otherwise
    for s in occupied:
        got = blocks.get(s)
        if got and RANK[got] > RANK[shown]:
            shown = got
    return shown
