#!/usr/bin/env hart-python
"""The LCOS Signal Manager settings of every signal head, from JMRI's resolved Signal Mast Logic: the data of the
LCOS mast sheets (www/data/lcos-sheets.json).

  python3 docs/wiring/scripts/lcos_head_rules.py            write www/data/lcos-sheets.json for the local preview
  python3 docs/wiring/scripts/lcos_head_rules.py --check    build it in memory; exit 1 when it cannot be built, fails a
                                                            check, or the SML snapshot is stale against masts.csv

The JSON is a site view (ADR-036): gitignored, built by the site build and the local preview through
www/scripts/site_views.py. The owner's rulings are in archive/history/wiki/projects/lcos-mast-sheets.md: each head is its own LCOS
signal (5) and carries the routes where JMRI's aspect lights it; a block checkbox sets Stop or Approach for the whole
head (4, 8), never one route; Approach blocks are the next signal's blocks (6), and Approach comes only from them,
never from the next signal's turnouts (10); the JMRI side is the stored snapshot sml_resolved.json (7,
docs/wiring/scripts/sml_snapshot.py), never a rebuild of the SML paths.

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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from collections.abc import Iterable, Mapping

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import devices, level_masts  # noqa: E402
from hartlib.core import paths  # noqa: E402
from hartlib.layout import tables, tables_sml  # noqa: E402
from hartlib.layout import wiring  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
import sml_snapshot  # noqa: E402

# APPEARANCE: the lamps each head shows per mast aspect, from JMRI's xml/signals/basic/appearance-<type>.xml (and
# aspects.xml) for every type masts.csv uses: one-searchlight, one-low, two-searchlight, two-low.
from build_lcos_node_pages import (  # noqa: E402
    APPEARANCE,
    BLOCK_RE,
    TURNOUT_RE,
    Head,
    PageError,
    check_head,
    checkbox,
    heads_of,
    mast_type,
)
from head_plan import PlanHead, read as read_head_plan  # noqa: E402
from lcos_compare import Compare, compare  # noqa: E402
from lcos_head_ports import head_ports  # noqa: E402
from lcos_setup import (  # noqa: E402,F401
    COLOR,
    LCOS_ASPECT,
    Aspect,
    Lamp,
    Setup,
    setup_of,
    signal_entry,
)
from lcos_route_rules import (  # noqa: E402,F401
    BOTH_WAYS,
    BUMPER_SIDE,
    MOTION_BOTH_WAYS,
    NOT_EVERY_ROUTE,
    OWN_ROUTE,
    PAST_SPLIT,
    SPLIT,
    SPLIT_R,
    UNLIT,
    Check,
    Route,
    Skip,
    Split,
    Watch,
    _names,
    _past,
    _watches,
    approach_watches,
    bumper_side_checks,
    find_split,
    jmri_lamps,
    kept_routes,
    lamp,
    lcos_outcome,
    lights,
    mast_routes,
    next_turnouts,
    unlit_checks,
)

PORTAL = paths.REPO_ROOT / "www"
OUT = PORTAL / "data" / "lcos-sheets.json"
OUT_REL = OUT.relative_to(PORTAL).as_posix()  # its path in the site (site_views.VIEWS)
LEVEL_NAME = {1: "Staging", 2: "Main", 3: "Upper"}
NODE_RE = re.compile(r"^C(\d+)$")
CONDITION = {"next_clear": "the next signal clear", "next_stop": "the next signal at Stop"}
RULE_SOURCE = "rule (old Legend), vendor mapping not documented"
# Staging heads exempt from having a node, while a head is restored before its board plan places it (Masts 2R and 6R
# were, until C4's board plan in docs/wiring/README.md placed them on OU3 and OU5). Empty: every staging head has a node.
NOT_ON_A_BOARD_YET: frozenset[str] = frozenset()
# Motion only (safe alignment ANY, an aspect only while the turnout moves) for a turnout the kept routes need either
# way. Off until the owner confirms the field turnouts report motion (the vendor pages do not say how it is detected);
# while off, such a turnout stays unchecked and the head lists a turnout_motion difference.
USE_MOTION_ONLY = False


class LcosRulesError(ValueError):
    """The sheets cannot be built or fail a check; the message names the mast or head and what is wrong."""


@dataclass
class Inputs:
    """What the sheets are built from; load_inputs() reads the repo's, a test gives its own."""

    snapshot: Mapping[str, Any]
    masts: list[dict[str, Any]]  # masts.csv rows (hartlib.layout.level_masts.read)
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


def _checkbox(at: tuple[int, int] | None, node: str | None, local_offset: int) -> dict[str, str]:
    """The wiring and checkbox fields of a checked block (offset -1: block B is local B-1) or turnout (offset 0)."""
    if at is None:
        return {}
    n = NODE_RE.match(node or "")
    if not n:
        return {}
    # build_lcos_node_pages.checkbox numbers block B as B-1; a turnout's index is already its local number
    return {"checkbox": checkbox(at[0], at[1] + 1 + local_offset, int(n.group(1))), "rule_source": RULE_SOURCE}


def watched_blocks(split: Split | None, kept: list[Route], r: Route) -> tuple[tuple[Watch, ...], tuple[Watch, ...]]:
    """(Stop, Approach) blocks LCOS watches for route r: its own up to the split on a split head's kept route
    (ruling 11), and the next signal's blocks Approach on every route (rulings 6, 13)."""
    return (split.before + (split.os,), r.approach) if split and r in kept else (r.stop, r.approach)


@dataclass(frozen=True)
class HeadView:
    mtype: str
    head: Head
    lit: list[Route]
    kept: list[Route]
    split: Split | None
    turnouts: list[Check]
    blocks: dict[str, Aspect]
    setup: Setup

    def watched(self, r: Route) -> tuple[tuple[Watch, ...], tuple[Watch, ...]]:
        return watched_blocks(self.split, self.kept, r)


@dataclass
class Watched:
    stop_at: dict[str, list[str]] = field(default_factory=dict)
    appr_at: dict[str, list[str]] = field(default_factory=dict)
    names: dict[str, list[str]] = field(default_factory=dict)


def watch_sets(kept: list[Route], split: Split | None) -> Watched:
    # blocks: each kept route's own blocks Stop, the next signal's blocks Approach; Stop overrides Approach
    w = Watched()
    for r in kept:
        st, ap = watched_blocks(split, kept, r)
        for b, at in [(b, w.stop_at) for b in st] + [(b, w.appr_at) for b in ap]:
            at.setdefault(b.sensor, []).append(r.dest)
            w.names.setdefault(b.sensor, [])
            w.names[b.sensor] += [n for n in b.blocks if n not in w.names[b.sensor]]
    return w


def route_entry(view: HeadView, r: Route, diffs: list[dict[str, str]]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    mtype, head, lit, kept = view.mtype, view.head, view.lit, view.kept
    jmri = {"next_clear": lamp(mtype, r.next_clear, head), "next_stop": lamp(mtype, r.next_stop, head)}
    # the LCOS aspect from the head's settings (a head no route lights has none: it stays at its start, Clear),
    # and the lamp that aspect lights under the head's mapping (ruling 12), as the LCOS aspect of that lamp
    aspect: dict[str, Aspect | None] = {
        "next_clear": lcos_outcome(r, (), view.turnouts, view.blocks) if r.next_clear else None,
        "next_stop": lcos_outcome(r, (w.sensor for w in view.watched(r)[1]), view.turnouts, view.blocks)
        if r.next_stop
        else None,
    }
    lcos = {c: view.setup.shows(a) if a else None for c, a in aspect.items()}
    row = {
        "dest": r.dest,
        "lit": r in lit,
        "kept": r in kept,
        "dropped": r in lit and r not in kept,
        "turnouts": [{"name": t.name, "need": t.need} for t in r.turnouts],
        "stop_blocks": [w.json() for w in r.stop],
        "approach_blocks": [w.json() for w in r.approach],
        "next_turnouts": [{"name": t.name, "need": t.need} for t in r.next_turnouts],
        "lcos_blocks": {
            "stop": [w.sensor for w in view.watched(r)[0]],
            "approach": [w.sensor for w in view.watched(r)[1]],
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
    cases = [(j, x) for c in ("next_clear", "next_stop") for j, x in [(jmri[c], lcos[c])] if j and x]
    wrong = [c for c in ("next_clear", "next_stop") if jmri[c] and lcos[c] != jmri[c]]
    if wrong:
        said = "; ".join(f"with {CONDITION[c]} it shows {lcos[c]}, JMRI {jmri[c]}" for c in wrong)
        diffs.append({"kind": route_difference(view, r), "text": f"LCOS: this head toward {r.dest}: {said}."})
    if r.twin_aspect and r.twin_aspect not in (r.next_clear, r.next_stop):
        diffs.append(
            {
                "kind": "twin_aspect",
                "text": f"Toward {r.dest}: the twin showed {r.twin_aspect}, not {r.next_clear} or "
                f"{r.next_stop} as the basic rule gives.",
            }
        )
    return row, cases


def route_difference(view: HeadView, r: Route) -> str:
    if r in view.lit and r not in view.kept:
        return "dropped_route"
    if r.dest_stop and r in view.kept:
        return "bumper" if r.dest.startswith("Bumper") else "dest_no_logic"
    if r not in view.lit:
        return "proceeds_off_route"
    return "aspect"


def block_entries(view: HeadView, w: Watched, inp: Inputs, node: str | None) -> list[dict[str, Any]]:
    rows = []
    for sensor, layout_blocks in w.names.items():
        entry: dict[str, Any] = {"sensor": sensor, "set": view.blocks[sensor], "blocks": layout_blocks}
        det = inp.detectors.get(sensor)
        if det:
            entry["detector"] = f"Node: {det[0]} Block: {det[1]}"
            entry.update(_checkbox(det, node, -1))
        rows.append(entry)
    return rows


def block_differences(kept: list[Route], w: Watched) -> list[dict[str, str]]:
    diffs = []
    for sensor in w.names:
        stop, appr = w.stop_at.get(sensor, []), w.appr_at.get(sensor, [])
        if stop and len(stop) < len(kept):
            text = f"LCOS: {sensor} stops this head on every route; JMRI only toward {_names(stop)}."
            diffs.append({"kind": "stop_every_route", "text": text})
        elif appr and not stop and len(appr) < len(kept):
            text = f"LCOS: {sensor} drops this head to Approach on every route; JMRI only toward {_names(appr)}."
            diffs.append({"kind": "approach_every_route", "text": text})
    return diffs


def split_difference(split: Split, kept: list[Route], w: Watched) -> dict[str, str]:
    seen = {b.sensor for b in split.before} | {split.os.sensor}
    past = list(dict.fromkeys(b.sensor for r in kept for b in r.stop if b.sensor not in seen))
    clear = "Normal" if split.clear == "N" else "Reverse"
    return {
        "kind": "split",
        "text": f"LCOS watches this head's own blocks only up to {split.switch}, which its routes need both "
        "ways: Stop on "
        + _names([b.sensor for b in split.before] + [split.os.sensor])
        + f", Approach when {split.switch} is not {clear}"
        + (", and Approach on the next signals' blocks." if w.appr_at else ".")
        + (f" JMRI also watches {_names(past)} past it." if past else ""),
    }


def occupancy_differences(kept: list[Route]) -> list[dict[str, str]]:
    diffs = []
    for r in kept:
        ahead = [t.name for t in r.next_turnouts] + list(r.next_varies)
        if not r.dest_stop and ahead:
            text = (
                f"LCOS drops to Approach only on {r.dest}'s blocks; JMRI also when none "
                f"of {r.dest}'s routes is set ({_names(ahead)} not lined for one)."
            )
            diffs.append({"kind": "approach_occupancy_only", "text": text})
    return diffs


def placed(inp: Inputs, node: str | None, name: str, row: dict[str, Any]) -> dict[str, Any]:
    place = inp.turnout_wiring.get(name)
    if place:
        row["wiring"] = f"Node: {place[0]} Turnout: {place[1]}"
        row.update(_checkbox(place, node, 0))
    return row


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
    w = watch_sets(kept, split)
    blocks: dict[str, Aspect] = {s: "Stop" if s in w.stop_at else "Approach" for s in w.names}
    view = HeadView(mtype, head, lit, kept, split, turnouts, blocks, setup)
    route_rows = []
    cases: list[tuple[str, str]] = []  # (JMRI lamp, LCOS lamp) wherever JMRI lights one
    for r in routes:
        row, found = route_entry(view, r, diffs)
        route_rows.append(row)
        cases += found
    block_rows = block_entries(view, w, inp, node)
    diffs += block_differences(kept, w)
    if split:
        diffs.append(split_difference(split, kept, w))
    diffs += occupancy_differences(kept)
    turnout_rows = [
        placed(
            inp,
            node,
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
    unchecked_rows = [placed(inp, node, k.name, {"name": k.name, "reason": k.reason}) for k in skipped]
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


def check_heads(mast: Mapping[str, Any], heads: list[Head], inp: Inputs) -> None:
    try:
        for h in heads:
            check_head(mast, h, inp.wired.get((mast["mast"], h.role)))
    except PageError as exc:
        raise LcosRulesError(str(exc)) from exc


def mast_entry(
    mast: Mapping[str, Any], heads: list[Head], routes: list[Route], entries: list[dict[str, Any]]
) -> dict[str, Any]:
    mtype = mast_type(mast)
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
    return {
        "mast": mast["mast"],
        "level": int(mast["level"]),
        "node": next((e["node"] for e in entries if e["node"]), None),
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
        check_heads(mast, heads, inp)
        routes = mast_routes(mast, by_source)
        entries = [head_entry(mast, h, routes, inp) for h in heads]
        heads_out += entries
        entry = mast_entry(mast, heads, routes, entries)
        masts_out.append(entry)
        node, level = entry["node"], entry["level"]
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
        "(sml_resolved.json); written by docs/wiring/scripts/lcos_head_rules.py. Conditions: next_clear (the "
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
