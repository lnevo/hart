#!/usr/bin/env python3
"""The LCOS Signal Manager settings of every signal head, from JMRI's resolved Signal Mast Logic: the data of the
LCOS mast sheets (www/data/lcos-sheets.json).

  python3 tools/wiring/lcos_head_rules.py            write www/data/lcos-sheets.json for the local preview
  python3 tools/wiring/lcos_head_rules.py --check    build it in memory; exit 1 when it cannot be built, fails a
                                                     check, or the SML snapshot is stale against masts.csv

The JSON is a site view (ADR-036): gitignored, built by the site build and the local preview through
www/scripts/site_views.py. The owner's rulings are in archive/history/wiki/projects/lcos-mast-sheets.md: each head is its own LCOS
signal (5) and carries the routes where JMRI's aspect lights it; a block checkbox sets Stop or Approach for the whole
head (4, 8), never one route; Approach blocks are the next signal's blocks (6), and Approach comes only from them,
never from the next signal's turnouts (10); the JMRI side is the stored snapshot sml_resolved.json (7,
tools/wiring/sml_snapshot.py), never a rebuild of the SML paths.

How an LCOS head works (ruling 9, and the vendor's Signal Manager pages, beaglebay.com/duinogear/docs/signal-manager/
and /multiple-signals-example/): it starts at Clear on ports A, B, C (Stop, Approach, Clear). Each checked turnout
has a safe alignment (Main, Diverged, or ANY: "Motion only", which acts only while the turnout moves) and the aspect
it sets when it is not there (Stop or Approach); each checked block sets Stop or Approach when occupied; the most
restrictive wins, with no OR between routes. A signal reads only blocks and turnouts, never another signal's aspect.

Per route of a mast (an enabled SML pair from it): its turnouts; its Stop blocks (the pair's blocks, one per
occupancy sensor); its Approach blocks (the sensors the destination mast watches on every one of its own pairs; none
toward a bumper or a mast with no pairs, which JMRI holds at Stop); the turnouts the destination needs in one
position on every one of its pairs; JMRI's aspect when the next mast is clear and when it is at Stop (basic rule:
next at Stop gives Approach or Diverging Approach, else Clear or Diverging Clear; the route is diverging when the
twin's clear-case aspect is). A head keeps, of the routes JMRI lights it for, those that agree on its own plant switch
(the position most of them need; on a tie Main for a top or single head, Diverged for a bottom head). It checks each
turnout of its kept routes: Stop when off the one position every kept route needs, else unchecked (Motion only ->
Stop once USE_MOTION_ONLY is on); each turnout carries the reason the page shows. The next signals' turnouts are not
checked (ruling 10): a check acts on every route of the head. Its blocks are the kept routes' own (Stop) and their
next signals' (Approach), Stop overriding Approach, unless the kept routes split at a later switch (one they need
both ways, ruling 11): then the head watches its own blocks only up to it, the blocks all kept routes share up to
and including the split switch's OS block Stop, nothing of its own past it, and it checks the split switch, clear
Normal (Reverse when only the Normal side ends at bumpers), Approach when not; it still takes Approach from its
kept routes' next signals' blocks, and a route of the mast it does not light gets a check on the first switch where
it leaves the kept routes, Stop when set toward it (ruling 13); on the clear side of the split, a kept route to a
bumper gets a check on the first switch where it leaves the kept routes to a mast, Approach toward the bumper
(ruling 14, lcos_bumper_side.py). For every route
of the mast the JSON gives this head's lamp in JMRI and in LCOS under each condition, LCOS computed from those
settings and the lamp each LCOS aspect lights (ruling 12, Setup: the signal type and pin mapping from the lamps
JMRI can show on the head; a head no route lights is pinned red); where they differ, the head lists the difference
in one sentence. Checkbox numbers follow the old Legend's
rule (local index; remote 8 + index), since the vendor shows remote objects from 8 but documents no mapping.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal
from collections.abc import Iterable, Mapping

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib import devices, head_lamps, level_masts, paths, tables, tables_sml, wiring  # noqa: E402

hartlib.root.use("tools/wiring")
import sml_snapshot  # noqa: E402
from lcos_bumper_side import BumperSideError, in_path_order as _in_path_order, leaves, os_at as _os_at  # noqa: E402

# APPEARANCE: the lamps each head shows per mast aspect, from JMRI's xml/signals/basic/appearance-<type>.xml (and
# aspects.xml) for every type masts.csv uses: one-searchlight, one-low, two-searchlight, two-low.
from build_lcos_node_pages import (  # noqa: E402
    APPEARANCE,
    BLOCK_RE,
    TURNOUT_RE,
    TWO_HEAD,
    Head,
    PageError,
    check_head,
    checkbox,
    heads_of,
    mast_type,
)
from build_lcos_signal_manager_plan import port_index  # noqa: E402
from head_plan import PlanHead, read as read_head_plan  # noqa: E402
from lcos_setup import (  # noqa: E402,F401
    COLOR,
    LCOS_ASPECT,
    Aspect,
    Lamp,
    Setup,
    setup_of,
    signal_entry,
)

PORTAL = paths.REPO_ROOT / "www"
OUT = PORTAL / "data" / "lcos-sheets.json"
OUT_REL = OUT.relative_to(PORTAL).as_posix()  # its path in the site (site_views.VIEWS)
LEVEL_NAME = {1: "Staging", 2: "Main", 3: "Upper"}
NODE_RE = re.compile(r"^C(\d+)$")
RANK = {"Clear": 0, "Approach": 1, "Stop": 2}
CONDITION = {"next_clear": "the next signal clear", "next_stop": "the next signal at Stop"}
RULE_SOURCE = "rule (old Legend), vendor mapping not documented"
# Staging heads exempt from having a node, while a head is restored before its board plan places it (Masts 2R and 6R
# were, until C4's board plan in docs/wiring/README.md placed them on OU3 and OU5). Empty: every staging head has a node.
NOT_ON_A_BOARD_YET: frozenset[str] = frozenset()
# Motion only (safe alignment ANY, an aspect only while the turnout moves) for a turnout the kept routes need either
# way. Off until the owner confirms the field turnouts report motion (the vendor pages do not say how it is detected);
# while off, such a turnout stays unchecked and the head lists a turnout_motion difference.
USE_MOTION_ONLY = False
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


class LcosRulesError(ValueError):
    """The sheets cannot be built or fail a check; the message names the mast or head and what is wrong."""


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
        """JMRI's mast aspect with the next mast clear; None when it never is (hartlib.head_lamps.aspects)."""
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
    (hartlib.head_lamps.lamps, which the device map's pin counts read too)."""
    return head_lamps.lamps(mtype, head.lamp, (a for r in routes for a in (r.next_clear, r.next_stop)))


@dataclass
class Inputs:
    """What the sheets are built from; load_inputs() reads the repo's, a test gives its own."""

    snapshot: Mapping[str, Any]
    masts: list[dict[str, Any]]  # masts.csv rows (hartlib.level_masts.read)
    plan: Mapping[tuple[str, str], PlanHead]  # docs/wiring/README.md head tables
    unplaced: Mapping[tuple[str, str], int]
    wired: Mapping[tuple[str, str], dict[str, Any]]  # wiring.csv heads, lamps {R, Y, G: port id}
    detectors: Mapping[str, tuple[int, int]] = field(default_factory=dict)  # sensor user name -> (node, block)
    turnout_wiring: Mapping[str, tuple[int, int]] = field(default_factory=dict)  # Switch N -> (node, turnout)
    digicon: frozenset[str] = (
        frozenset()
    )  # masts signal_coordinator drives (tables_sml.digicon_masts): pairs stored disabled
    device_heads: Mapping[str, wiring.HeadText] = field(default_factory=dict)  # head user name -> device master wiring


def load_inputs() -> Inputs:
    wired: dict[tuple[str, str], dict[str, Any]] = {}
    for row in wiring.digicon_rows():
        entry = wired.setdefault((row["mast_user_name"], row["disc_role"]), {**row, "lamps": {}})
        entry["lamps"][row["lamp_color"]] = row["port_id"]
    detectors: dict[str, tuple[int, int]] = {}
    turnouts: dict[str, tuple[int, int]] = {}
    device_heads: dict[str, wiring.HeadText] = {}
    for r in devices.load():
        parsed = wiring.head_text(r.wiring) if r.layer == "head" else None
        if parsed:
            device_heads.setdefault(r.user_name, parsed)
        m = BLOCK_RE.search(r.wiring or "") if r.layer == "occupancy" else None
        if m:
            detectors.setdefault(r.user_name, (int(m.group(1)), int(m.group(2))))
        m = TURNOUT_RE.search(r.wiring or "") if r.layer == "turnout" and r.role != "lcc_alias" else None
        if m:
            turnouts.setdefault(r.user_name, (int(m.group(1)), int(m.group(2))))
    plan, unplaced = read_head_plan()
    digicon = frozenset(tables_sml.digicon_masts(tables.read()))
    return Inputs(
        sml_snapshot.load(), level_masts.read(), plan, unplaced, wired, detectors, turnouts, digicon, device_heads
    )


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


def checks(kept: list[Route], split: Split | None = None) -> tuple[list[Check], list[Skip], list[dict[str, str]]]:
    """(the turnouts the head checks, those of its kept routes it leaves unchecked, the differences that makes)
    (ruling 9). A turnout of the kept routes: Stop when off the one position every kept route needs; the `split`
    switch clear at split.clear, Approach when not, and the others past it unchecked (rulings 11, 13); another they
    need either way is Motion only -> Stop when USE_MOTION_ONLY, else unchecked; one not on every kept route is
    unchecked. The next signals' turnouts are never checked (ruling 10)."""
    needs: dict[str, set[str]] = {}
    for r in kept:
        for t in r.turnouts:
            needs.setdefault(t.name, set()).add(t.need)
    out: list[Check] = []
    last: list[Check] = []
    skipped: list[Skip] = []
    diffs: list[dict[str, str]] = []
    for name, got in needs.items():
        everywhere = all(any(t.name == name for t in r.turnouts) for r in kept)
        if len(got) == 1 and everywhere:
            out.append(Check(name, next(iter(got)), "Stop"))  # type: ignore[arg-type]
            continue
        if split and name == split.switch:
            last = [Check(name, split.clear, "Approach", split.reason)]  # listed after the head's own-route checks
            continue
        if split and _past(kept, name, split.switch):
            skipped.append(Skip(name, PAST_SPLIT))
            continue
        both = len(got) > 1
        if both and USE_MOTION_ONLY:
            out.append(Check(name, "ANY", "Stop", MOTION_BOTH_WAYS))
            continue
        skipped.append(Skip(name, BOTH_WAYS if both else NOT_EVERY_ROUTE))
        diffs.append(
            {
                "kind": "turnout_motion",
                "text": f"LCOS: {name} unchecked, so this head does not drop to Stop while it moves; JMRI "
                "shows Stop while it is unset.",
            }
        )
    return out + last, skipped, diffs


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


@dataclass(frozen=True)
class Compare:
    """How a head's LCOS lamps compare with JMRI's over its routes' conditions: cases with a JMRI lamp, those LCOS
    matches, those where LCOS shows a less restrictive lamp, and those where it is more cautious."""

    cases: int = 0
    match: int = 0
    less_restrictive: int = 0
    more_cautious: int = 0

    def __add__(self, o: Compare) -> Compare:
        return Compare(
            self.cases + o.cases,
            self.match + o.match,
            self.less_restrictive + o.less_restrictive,
            self.more_cautious + o.more_cautious,
        )

    def json(self) -> dict[str, int]:
        return {
            "cases": self.cases,
            "match": self.match,
            "less_restrictive": self.less_restrictive,
            "more_cautious": self.more_cautious,
        }


def compare(pairs: Iterable[tuple[str, str]]) -> Compare:
    """Compare from (JMRI lamp, LCOS lamp) pairs, each as the LCOS aspect that lights it."""
    out = Compare()
    for jmri, lcos in pairs:
        out += Compare(1, int(lcos == jmri), int(RANK[lcos] < RANK[jmri]), int(RANK[lcos] > RANK[jmri]))
    return out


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


def _checkbox(at: tuple[int, int] | None, node: str | None, local_offset: int) -> dict[str, str]:
    """The wiring and checkbox fields of a checked block (offset -1: block B is local B-1) or turnout (offset 0)."""
    if at is None:
        return {}
    n = NODE_RE.match(node or "")
    if not n:
        return {}
    # build_lcos_node_pages.checkbox numbers block B as B-1; a turnout's index is already its local number
    return {"checkbox": checkbox(at[0], at[1] + 1 + local_offset, int(n.group(1))), "rule_source": RULE_SOURCE}


def head_entry(mast: Mapping[str, Any], head: Head, routes: list[Route], inp: Inputs) -> dict[str, Any]:
    mtype = mast_type(mast)
    key = (mast["mast"], head.role)
    node, ports = head_ports(key, head.name, inp)
    lamps = jmri_lamps(mtype, routes, head)
    three = ports and ports["from"] == "plan" and "C" in ports and int(mast["level"]) == 1
    setup = setup_of(lamps | {"green"} if three else lamps)
    lit = [r for r in routes if lights(mtype, r, head)]
    kept = kept_routes(mast, head, lit)
    split = find_split(kept)
    turnouts, skipped, diffs = checks(kept, split)
    extra, extra_diffs = unlit_checks(kept, [r for r in routes if r not in lit], turnouts, split)
    side, side_diffs = bumper_side_checks(kept, turnouts + extra, split)
    turnouts += extra + side
    skipped = [k for k in skipped if k.name not in {c.name for c in extra + side}]
    diffs += extra_diffs + side_diffs

    def diff(kind: str, text: str) -> None:
        diffs.append({"kind": kind, "text": text})

    def watched(r: Route) -> tuple[tuple[Watch, ...], tuple[Watch, ...]]:
        """(Stop, Approach) blocks LCOS watches for route r: its own up to the split on a split head's kept route
        (ruling 11), and the next signal's blocks Approach on every route (rulings 6, 13)."""
        return (split.before + (split.os,), r.approach) if split and r in kept else (r.stop, r.approach)

    # blocks: each kept route's own blocks Stop, the next signal's blocks Approach; Stop overrides Approach
    stop_at: dict[str, list[str]] = {}
    appr_at: dict[str, list[str]] = {}
    names: dict[str, list[str]] = {}
    for r in kept:
        st, ap = watched(r)
        for w, at in [(w, stop_at) for w in st] + [(w, appr_at) for w in ap]:
            at.setdefault(w.sensor, []).append(r.dest)
            names.setdefault(w.sensor, [])
            names[w.sensor] += [b for b in w.blocks if b not in names[w.sensor]]
    blocks: dict[str, Aspect] = {s: "Stop" if s in stop_at else "Approach" for s in names}

    route_rows = []
    cases: list[tuple[str, str]] = []  # (JMRI lamp, LCOS lamp) wherever JMRI lights one
    for r in routes:
        jmri = {"next_clear": lamp(mtype, r.next_clear, head), "next_stop": lamp(mtype, r.next_stop, head)}
        # the LCOS aspect from the head's settings (a head no route lights has none: it stays at its start, Clear),
        # and the lamp that aspect lights under the head's mapping (ruling 12), as the LCOS aspect of that lamp
        aspect: dict[str, Aspect | None] = {
            "next_clear": lcos_outcome(r, (), turnouts, blocks) if r.next_clear else None,
            "next_stop": lcos_outcome(r, (w.sensor for w in watched(r)[1]), turnouts, blocks) if r.next_stop else None,
        }
        lcos = {c: setup.shows(a) if a else None for c, a in aspect.items()}
        route_rows.append(
            {
                "dest": r.dest,
                "lit": r in lit,
                "kept": r in kept,
                "dropped": r in lit and r not in kept,
                "turnouts": [{"name": t.name, "need": t.need} for t in r.turnouts],
                "stop_blocks": [w.json() for w in r.stop],
                "approach_blocks": [w.json() for w in r.approach],
                "next_turnouts": [{"name": t.name, "need": t.need} for t in r.next_turnouts],
                "lcos_blocks": {
                    "stop": [w.sensor for w in watched(r)[0]],
                    "approach": [w.sensor for w in watched(r)[1]],
                },
                "jmri": {
                    c: {"aspect": a, "head": jmri[c]} if a else None
                    for c, a in (("next_clear", r.next_clear), ("next_stop", r.next_stop))
                },
                "lcos": lcos,
                "lcos_aspect": aspect,
                "twin_aspect": r.twin_aspect,
                "aspect_source": "twin" if r.twin_aspect else "rule",
                "digicon": r.digicon,
            }
        )
        cases += [(j, x) for c in ("next_clear", "next_stop") for j, x in [(jmri[c], lcos[c])] if j and x]
        wrong = [c for c in ("next_clear", "next_stop") if jmri[c] and lcos[c] != jmri[c]]
        if wrong:
            said = "; ".join(f"with {CONDITION[c]} it shows {lcos[c]}, JMRI {jmri[c]}" for c in wrong)
            if r in lit and r not in kept:
                kind = "dropped_route"
            elif r.dest_stop and r in kept:
                kind = "bumper" if r.dest.startswith("Bumper") else "dest_no_logic"
            elif r not in lit:
                kind = "proceeds_off_route"
            else:
                kind = "aspect"
            diff(kind, f"LCOS: this head toward {r.dest}: {said}.")
        if r.twin_aspect and r.twin_aspect not in (r.next_clear, r.next_stop):
            diff(
                "twin_aspect",
                f"Toward {r.dest}: the twin showed {r.twin_aspect}, not {r.next_clear} or "
                f"{r.next_stop} as the basic rule gives.",
            )

    block_rows = []
    for sensor, layout_blocks in names.items():
        stop, appr = stop_at.get(sensor, []), appr_at.get(sensor, [])
        entry: dict[str, Any] = {"sensor": sensor, "set": blocks[sensor], "blocks": layout_blocks}
        det = inp.detectors.get(sensor)
        if det:
            entry["detector"] = f"Node: {det[0]} Block: {det[1]}"
            entry.update(_checkbox(det, node, -1))
        block_rows.append(entry)
        if stop and len(stop) < len(kept):
            diff("stop_every_route", f"LCOS: {sensor} stops this head on every route; JMRI only toward {_names(stop)}.")
        elif appr and not stop and len(appr) < len(kept):
            diff(
                "approach_every_route",
                f"LCOS: {sensor} drops this head to Approach on every route; JMRI only toward {_names(appr)}.",
            )
    if split:
        seen = {w.sensor for w in split.before} | {split.os.sensor}
        past = list(dict.fromkeys(w.sensor for r in kept for w in r.stop if w.sensor not in seen))
        clear = "Normal" if split.clear == "N" else "Reverse"
        diff(
            "split",
            f"LCOS watches this head's own blocks only up to {split.switch}, which its routes need both "
            "ways: Stop on "
            + _names([w.sensor for w in split.before] + [split.os.sensor])
            + f", Approach when {split.switch} is not {clear}"
            + (", and Approach on the next signals' blocks." if appr_at else ".")
            + (f" JMRI also watches {_names(past)} past it." if past else ""),
        )
    for r in kept:
        ahead = [t.name for t in r.next_turnouts] + list(r.next_varies)
        if not r.dest_stop and ahead:
            diff(
                "approach_occupancy_only",
                f"LCOS drops to Approach only on {r.dest}'s blocks; JMRI also when none "
                f"of {r.dest}'s routes is set ({_names(ahead)} not lined for one).",
            )

    def placed(name: str, row: dict[str, Any]) -> dict[str, Any]:
        place = inp.turnout_wiring.get(name)
        if place:
            row["wiring"] = f"Node: {place[0]} Turnout: {place[1]}"
            row.update(_checkbox(place, node, 0))
        return row

    turnout_rows = [
        placed(
            c.name,
            {
                "name": c.name,
                "clear": c.clear,
                "otherwise": c.otherwise,
                "motion_only": c.motion_only,
                "reason": c.reason,
            },
        )
        for c in turnouts
    ]
    unchecked_rows = [placed(k.name, {"name": k.name, "reason": k.reason}) for k in skipped]
    return {
        "id": f"{mast['mast']} {head.role}",
        "mast": mast["mast"],
        "role": head.role,
        "head": head.name,
        "system_name": head.system_name,
        "level": int(mast["level"]),
        "node": node,
        "ports": ports,
        "signal": signal_entry(setup, lamps, ports),
        "routes": route_rows,
        "split": split
        and {
            "switch": split.switch,
            "before": [w.sensor for w in split.before],
            "os": split.os.sensor,
            "clear": split.clear,
        },
        "compare": compare(cases).json(),
        "lcos": {
            "start": "Clear" if lit else None,
            "no_route": not lit,
            "turnouts": turnout_rows,
            "unchecked": unchecked_rows,
            "blocks": block_rows,
        },
        "differences": diffs,
    }


def head_ports(key: tuple[str, str], name: str, inp: Inputs) -> tuple[str | None, dict[str, Any] | None]:
    """(node, ports) of a head: wiring.csv's, else the README plan's marked "plan", else the device master's head
    wiring text (main and upper, a draft) marked "device map", else the README's not-placed node with no ports, else
    (None, None)."""
    wired, plan, dev = inp.wired.get(key), inp.plan.get(key), inp.device_heads.get(name)
    if wired:
        lamps = wired["lamps"]
        return wired["parent_node_id"], {
            "from": "wired",
            "signal": int(wired["signal_index"]),
            "uid": int(wired["uid"]),
            "packed": int(wired["packed"]),
            **{port: {"pin": lamps[c], "port": port_index(lamps[c])} for port, c in zip("ABC", "RYG")},
        }
    if plan:
        node = f"C{plan.node}"
        return node, {
            "from": "plan",
            "signal": plan.signal_index,
            "uid": plan.signal_index + wiring.LCOS["head"].uid,
            "packed": plan.packed,
            **{
                port: {"pin": f"{node}-{ou}", "port": port_index(f"{node}-{ou}")} for port, ou in zip("ABC", plan.ports)
            },
        }
    if dev and len(dev.pins) == 3:
        node = f"C{dev.node}"
        uid = dev.signal + wiring.LCOS["head"].uid
        return node, {
            "from": "device map",
            "signal": dev.signal,
            "uid": uid,
            "packed": dev.node * 100 + uid,
            **{port: {"pin": f"{node}-{ou}", "port": port_index(f"{node}-{ou}")} for port, ou in zip("ABC", dev.pins)},
        }
    if key in inp.unplaced:
        return f"C{inp.unplaced[key]}", None
    return None, None


def build(inp: Inputs) -> dict[str, Any]:
    """The sheets' data: the snapshot's run, any staleness, the appearance table, the node picker, masts and heads."""
    snap_pairs = [p for p in sml_snapshot.pairs(inp.snapshot) if p.enabled or p.source in inp.digicon]
    by_source: dict[str, list[sml_snapshot.Pair]] = {}
    for p in snap_pairs:
        by_source.setdefault(p.source, []).append(p)
    masts_out, heads_out = [], []
    picker: dict[tuple[int, str], list[str]] = {}
    for mast in inp.masts:
        heads = heads_of(mast)
        if not heads:
            continue  # a bumper: a destination only
        mtype = mast_type(mast)
        try:
            for h in heads:
                check_head(mast, h, inp.wired.get((mast["mast"], h.role)))
        except PageError as exc:
            raise LcosRulesError(str(exc)) from exc
        routes = mast_routes(mast, by_source)
        entries = [head_entry(mast, h, routes, inp) for h in heads]
        heads_out += entries
        node = next((e["node"] for e in entries if e["node"]), None)
        level = int(mast["level"])
        notes = [
            f"Toward {r.dest}: the twin has no clear case, so which head it lights is unknown."
            for r in routes
            if r.diverging is None
        ]
        notes += [
            f"Toward {r.dest}: JMRI runs this pair through signal_coordinator (Digicon), not ABS."
            for r in routes
            if r.digicon
        ]
        masts_out.append(
            {
                "mast": mast["mast"],
                "level": level,
                "node": node,
                "type": mtype,
                "facing": mast["facing"],
                "protects": mast["protects"],
                "switch": mast["switch"],
                "heads": [e["id"] for e in entries],
                "all": [
                    {
                        "dest": r.dest,
                        "turnouts": [{"name": t.name, "need": t.need} for t in r.turnouts],
                        "next_clear": r.next_clear,
                        "next_stop": r.next_stop,
                        "twin_aspect": r.twin_aspect,
                        "aspect_source": "twin" if r.twin_aspect else "rule",
                        "digicon": r.digicon,
                        "lamps": {
                            h.role: {
                                "next_clear": lamp(mtype, r.next_clear, h),
                                "next_stop": lamp(mtype, r.next_stop, h),
                            }
                            for h in heads
                        },
                        "lcos": {e["role"]: e["routes"][i]["lcos"] for e in entries},
                        "heads": [h.role for h in heads if lights(mtype, r, h)],
                    }
                    for i, r in enumerate(routes)
                ],
                "notes": notes,
            }
        )
        place = node if node else (f"{LEVEL_NAME[level]}, no node" if level == 1 else LEVEL_NAME[level])
        picker.setdefault((level, place), []).append(mast["mast"])
    switch_of = {m["mast"]: m["switch"] for m in masts_out}

    def mast_order(name: str) -> tuple[int, str]:
        return (int(switch_of[name]) if switch_of[name].isdigit() else 10**6, name)

    def place_order(item: tuple[tuple[int, str], list[str]]) -> tuple[int, int, str]:
        (level, place), _ = item
        n = NODE_RE.match(place)
        return (level, int(n.group(1)) if n else 10**6, place)

    def total(masts: Iterable[str]) -> dict[str, int]:
        """The heads' Compare summed over `masts`."""
        out = Compare()
        for h in heads_out:
            if h["mast"] in masts:
                out += Compare(**h["compare"])
        return out.json()

    nodes = [
        {
            "id": place,
            "level": level,
            "level_name": LEVEL_NAME[level],
            "masts": sorted(names, key=mast_order),
            "compare": total(set(names)),
        }
        for (level, place), names in sorted(picker.items(), key=place_order)
    ]
    return {
        "about": "LCOS Signal Manager settings per signal head, from JMRI's resolved Signal Mast Logic "
        "(sml_resolved.json); written by tools/wiring/lcos_head_rules.py. Conditions: next_clear (the "
        "next mast shows a proceed aspect), next_stop (the next mast is at Stop). A head's lamp is given as "
        "the LCOS aspect that lights it: Clear green, Approach yellow, Stop red.",
        "snapshot": {"folder": inp.snapshot["run"]["folder"], "date": inp.snapshot["run"]["date"]},
        "stale": sml_snapshot.stale(inp.snapshot, (m["mast"] for m in inp.masts)),
        "appearance": {t: {a: list(l) for a, l in v.items()} for t, v in sorted(APPEARANCE.items())},
        "nodes": nodes,
        "masts": masts_out,
        "heads": heads_out,
    }


def check(doc: Mapping[str, Any]) -> list[str]:
    """Problems with built sheets: a head id twice, a mast in no picker entry or two, a head with a route but no
    block, a staging head with no node (but those in NOT_ON_A_BOARD_YET)."""
    out = []
    ids = [h["id"] for h in doc["heads"]]
    out += [f"head {i} is listed twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    picked = [m for n in doc["nodes"] for m in n["masts"]]
    out += [
        f"{m['mast']} is in {picked.count(m['mast'])} picker entries, not one"
        for m in doc["masts"]
        if picked.count(m["mast"]) != 1
    ]
    out += [
        f"{h['id']}: a kept route with no block"
        for h in doc["heads"]
        if any(r["kept"] for r in h["routes"]) and not h["lcos"]["blocks"]
    ]
    out += [
        f"{h['id']}: a staging head with no LCOS node"
        for h in doc["heads"]
        if h["level"] == 1 and not h["node"] and h["id"] not in NOT_ON_A_BOARD_YET
    ]
    out += [
        f"{h['id']}: has a node, remove it from NOT_ON_A_BOARD_YET"
        for h in doc["heads"]
        if h["id"] in NOT_ON_A_BOARD_YET and h["node"]
    ]
    return out


def text(doc: Mapping[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n"


def view() -> str:
    """The sheets' JSON for the site build and the local preview (site_views.VIEWS). A stale snapshot is listed in
    the JSON's "stale", not an error, so the page can say so."""
    import lcos_sheets_data

    try:
        inp = load_inputs()
        doc = lcos_sheets_data.apply(build(inp), inp)
    except (sml_snapshot.SnapshotError, ValueError, KeyError) as exc:
        raise LcosRulesError(f"cannot build the LCOS sheets: {exc}") from exc
    bad = check(doc)
    if bad:
        raise LcosRulesError("the LCOS sheets fail a check:\n" + "\n".join(bad))
    return text(doc)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 when the JSON cannot be built, fails a check, or the snapshot is stale",
    )
    args = ap.parse_args(argv)
    me = Path(__file__).name
    try:
        out = view()
    except LcosRulesError as exc:
        print(f"{me}: {exc}", file=sys.stderr)
        return 1
    doc = json.loads(out)
    for line in doc["stale"]:  # write mode says so too, and still writes (the page carries "stale")
        print(f"{me}: stale snapshot: {line}", file=sys.stderr)
    if doc["stale"]:
        print(f"{me}: {sml_snapshot.REFRESH}", file=sys.stderr)
    if args.check:
        if doc["stale"]:
            return 1
        print(
            f"{me}: {len(doc['heads'])} heads on {len(doc['masts'])} masts, "
            f"{sum(len(h['differences']) for h in doc['heads'])} differences; ok"
        )
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(out, encoding="utf-8")
    print(f"wrote {paths.rel(OUT)}: {len(doc['heads'])} heads on {len(doc['masts'])} masts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
