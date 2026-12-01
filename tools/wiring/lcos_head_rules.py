#!/usr/bin/env python3
"""The LCOS Signal Manager settings of every signal head, from JMRI's resolved Signal Mast Logic: the data of the
LCOS mast sheets (www/data/lcos-sheets.json).

  python3 tools/wiring/lcos_head_rules.py            write www/data/lcos-sheets.json for the local preview
  python3 tools/wiring/lcos_head_rules.py --check    build it in memory; exit 1 when it cannot be built, fails a
                                                     check, or the SML snapshot is stale against masts.csv

The JSON is a site view (ADR-036): gitignored, built by the site build and the local preview through
www/scripts/site_views.py. The owner's rulings are in wiki/projects/lcos-mast-sheets.md: each head is its own LCOS
signal (5) and carries the routes where JMRI's aspect lights it; a block checkbox sets Stop or Approach for the whole
head (4), never one route; Approach blocks are the next signal's blocks (6); the JMRI side is the stored snapshot
sml_resolved.json (7, tools/wiring/sml_snapshot.py), never a rebuild of the SML paths.

Per route of a mast (an enabled SML pair from it): its turnouts; its Stop blocks (the pair's blocks, one per
occupancy sensor); its Approach blocks (the sensors the destination mast watches on every one of its own pairs; none
toward a bumper or a mast with no pairs, which JMRI holds at Stop); JMRI's aspect when the next mast is clear and
when it is at Stop (basic rule: next at Stop gives Approach or Diverging Approach, else Clear or Diverging Clear; the
route is diverging when the twin's clear-case aspect is); and what this head shows in JMRI and in LCOS for each.
A head's LCOS settings are the union over its routes: each switch with the position(s) its routes need, each sensor
Stop or Approach, OR aspect Stop. Where LCOS cannot follow JMRI, the head lists a difference in one sentence.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import devices, level_masts, paths, wiring  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sml_snapshot  # noqa: E402
# APPEARANCE: the lamps each head shows per mast aspect, from JMRI's xml/signals/basic/appearance-<type>.xml (and
# aspects.xml) for every type masts.csv uses: one-searchlight, one-low, two-searchlight, two-low.
from build_lcos_node_pages import (APPEARANCE, BLOCK_RE, TWO_HEAD, Head, PageError, check_head,  # noqa: E402
                                   checkbox, heads_of, mast_type)
from build_lcos_signal_manager_plan import port_index  # noqa: E402
from head_plan import PlanHead, read as read_head_plan  # noqa: E402

PORTAL = paths.REPO_ROOT / "www"
OUT = PORTAL / "data" / "lcos-sheets.json"
OUT_REL = OUT.relative_to(PORTAL).as_posix()          # its path in the site (site_views.VIEWS)
LCOS_ASPECT = {"green": "Clear", "yellow": "Approach", "red": "Stop"}   # a lamp as the LCOS aspect that lights it
LEVEL_NAME = {1: "Staging", 2: "Main", 3: "Upper"}
NODE_RE = re.compile(r"^C(\d+)$")

Aspect = Literal["Clear", "Approach", "Stop"]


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
    dest_stop: bool                       # the destination is always at Stop in JMRI: a bumper or a mast with no pairs
    diverging: bool | None                # None: a two-head mast whose pair has no clear case in the twin
    turnouts: tuple[sml_snapshot.Turnout, ...]
    stop: tuple[Watch, ...]
    approach: tuple[Watch, ...]
    twin_aspect: str | None

    @property
    def next_clear(self) -> str | None:
        """JMRI's mast aspect with the next mast clear; None when it never is."""
        if self.diverging is None or self.dest_stop:
            return None
        return "Diverging Clear" if self.diverging else "Clear"

    @property
    def next_stop(self) -> str | None:
        if self.diverging is None:
            return None
        return "Diverging Approach" if self.diverging else "Approach"


@dataclass
class Inputs:
    """What the sheets are built from; load_inputs() reads the repo's, a test gives its own."""
    snapshot: Mapping[str, Any]
    masts: list[dict[str, Any]]                                  # masts.csv rows (hartlib.level_masts.read)
    plan: Mapping[tuple[str, str], PlanHead]                     # docs/wiring/README.md head tables
    unplaced: Mapping[tuple[str, str], int]
    wired: Mapping[tuple[str, str], dict[str, Any]]              # wiring.csv heads, lamps {R, Y, G: port id}
    detectors: Mapping[str, tuple[int, int]] = field(default_factory=dict)   # sensor user name -> (node, block)


def load_inputs() -> Inputs:
    wired: dict[tuple[str, str], dict[str, Any]] = {}
    for row in wiring.digicon_rows():
        entry = wired.setdefault((row["mast_user_name"], row["disc_role"]), {**row, "lamps": {}})
        entry["lamps"][row["lamp_color"]] = row["port_id"]
    detectors: dict[str, tuple[int, int]] = {}
    for r in devices.load():
        m = BLOCK_RE.search(r.wiring or "") if r.layer == "occupancy" else None
        if m:
            detectors.setdefault(r.user_name, (int(m.group(1)), int(m.group(2))))
    plan, unplaced = read_head_plan()
    return Inputs(sml_snapshot.load(), level_masts.read(), plan, unplaced, wired, detectors)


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


def mast_routes(mast: Mapping[str, Any], by_source: Mapping[str, list[sml_snapshot.Pair]]) -> list[Route]:
    two = mast_type(mast) in TWO_HEAD
    out = []
    for p in by_source.get(mast["mast"], []):
        dest_pairs = by_source.get(p.dest, [])
        stop = _watches(p.blocks)
        mine = {w.sensor for w in stop}
        approach = [w for w in approach_watches(dest_pairs) if w.sensor not in mine]
        diverging = (p.clear_aspect.startswith("Diverging") if p.clear_aspect else None) if two else False
        out.append(Route(p.dest, not dest_pairs, diverging, p.turnouts, tuple(stop), tuple(approach),
                         p.clear_aspect))
    return out


def lamp(mtype: str, aspect: str | None, head: Head) -> str | None:
    """What `head` shows, as an LCOS aspect, when its mast shows `aspect`."""
    return None if aspect is None else LCOS_ASPECT[APPEARANCE[mtype][aspect][head.lamp]]


def lights(mtype: str, route: Route, head: Head) -> bool:
    return any(lamp(mtype, a, head) not in (None, "Stop") for a in (route.next_clear, route.next_stop))


def _names(items: Iterable[str], word: str = "and") -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def head_entry(mast: Mapping[str, Any], head: Head, routes: list[Route], inp: Inputs) -> dict[str, Any]:
    mtype = mast_type(mast)
    key = (mast["mast"], head.role)
    node, ports = _ports(key, inp)
    mine = [r for r in routes if lights(mtype, r, head)]
    diffs: list[dict[str, str]] = []

    def diff(kind: str, text: str) -> None:
        diffs.append({"kind": kind, "text": text})

    route_rows = []
    for r in mine:
        lcos_stop: Aspect = "Approach" if r.approach else "Clear"
        jc, js = lamp(mtype, r.next_clear, head), lamp(mtype, r.next_stop, head)
        route_rows.append({
            "dest": r.dest,
            "turnouts": [{"name": t.name, "need": t.need} for t in r.turnouts],
            "stop_blocks": [w.json() for w in r.stop],
            "approach_blocks": [w.json() for w in r.approach],
            "jmri": {"next_clear": {"aspect": r.next_clear, "head": jc} if r.next_clear else None,
                     "next_stop": {"aspect": r.next_stop, "head": js}},
            "lcos": {"next_clear": "Clear" if r.next_clear else None, "next_stop": lcos_stop},
            "twin_aspect": r.twin_aspect,
        })
        if r.dest_stop and js != lcos_stop:
            why = "a bumper is a permanent Stop" if r.dest.startswith("Bumper") else f"{r.dest} has no SML pair"
            diff("bumper" if r.dest.startswith("Bumper") else "dest_no_logic",
                 f"Toward {r.dest}: JMRI shows {r.next_stop} ({why}); LCOS has no next signal there, so Clear.")
        if r.twin_aspect and r.twin_aspect not in (r.next_clear, r.next_stop):
            diff("twin_aspect", f"Toward {r.dest}: the twin showed {r.twin_aspect}, not {r.next_clear} or "
                                f"{r.next_stop} as the basic rule gives.")

    # turnouts: one position per switch for the whole head
    needs: dict[str, dict[str, list[str]]] = {}
    for r in mine:
        for t in r.turnouts:
            needs.setdefault(t.name, {}).setdefault(t.need, []).append(r.dest)
    turnouts = []
    for name, by_need in needs.items():
        turnouts.append({"name": name, "need": "/".join(sorted(by_need))})
        if len(by_need) > 1:
            diff("turnout_both_ways", f"{name} is " + " and ".join(
                f"{n} toward {_names(d)}" for n, d in sorted(by_need.items()))
                + "; LCOS aligns a head to one position per switch.")
        elif len(mine) > 1 and len(next(iter(by_need.values()))) < len(mine):
            (need, dests), = by_need.items()
            diff("turnout_every_route", f"LCOS: {name} {need} holds this head on every route; JMRI needs it only "
                                        f"toward {_names(dests)}.")

    # blocks: Stop or Approach for the whole head
    stop_at: dict[str, list[str]] = {}
    appr_at: dict[str, list[str]] = {}
    names: dict[str, list[str]] = {}
    for r in mine:
        for w, at in [(w, stop_at) for w in r.stop] + [(w, appr_at) for w in r.approach]:
            at.setdefault(w.sensor, []).append(r.dest)
            names.setdefault(w.sensor, [])
            names[w.sensor] += [b for b in w.blocks if b not in names[w.sensor]]
    blocks = []
    for sensor, layout_blocks in names.items():
        stop, appr = stop_at.get(sensor, []), appr_at.get(sensor, [])
        entry: dict[str, Any] = {"sensor": sensor, "set": "Stop" if stop else "Approach",
                                 "blocks": layout_blocks}
        det = inp.detectors.get(sensor)
        if det:
            entry["detector"] = f"Node: {det[0]} Block: {det[1]}"
            n = NODE_RE.match(node or "")
            if n:
                entry["checkbox"] = checkbox(det[0], det[1], int(n.group(1)))
        blocks.append(entry)
        if stop and appr:
            diff("stop_and_approach", f"{sensor} is Stop toward {_names(stop)} and Approach toward {_names(appr)}; "
                                      "one checkbox per head, set to Stop.")
        elif stop and len(stop) < len(mine):
            diff("stop_every_route", f"LCOS: {sensor} stops this head on every route; JMRI only toward "
                                     f"{_names(stop)}.")
        elif appr and len(appr) < len(mine):
            diff("approach_every_route", f"LCOS: {sensor} drops this head to Approach on every route; JMRI only "
                                         f"toward {_names(appr)}.")
    nexts = [r.dest for r in mine if not r.dest_stop]
    if nexts:
        diff("approach_occupancy_only", f"LCOS drops to Approach only when a block the next mast "
                                        f"({_names(nexts, 'or')}) watches is occupied; JMRI also when that mast is "
                                        "at Stop for another reason, such as a switch set against its route.")
    if not mine:
        diff("no_routes", "No SML route lights this head in JMRI; LCOS holds it at Stop.")
    return {
        "id": f"{mast['mast']} {head.role}", "mast": mast["mast"], "role": head.role, "head": head.name,
        "system_name": head.system_name, "level": int(mast["level"]), "node": node, "ports": ports,
        "routes": route_rows,
        "lcos": {"turnouts": turnouts, "blocks": blocks, "or_aspect": "Stop"},
        "differences": diffs,
    }


def _ports(key: tuple[str, str], inp: Inputs) -> tuple[str | None, dict[str, Any] | None]:
    """(node, ports) of a head: wiring.csv's, else the README plan's marked "plan", else the README's not-placed
    node with no ports, else (None, None)."""
    wired, plan = inp.wired.get(key), inp.plan.get(key)
    if wired:
        lamps = wired["lamps"]
        return wired["parent_node_id"], {
            "from": "wired", "signal": int(wired["signal_index"]), "uid": int(wired["uid"]),
            "packed": int(wired["packed"]),
            **{port: {"pin": lamps[c], "port": port_index(lamps[c])} for port, c in zip("ABC", "RYG")}}
    if plan:
        node = f"C{plan.node}"
        return node, {
            "from": "plan", "signal": plan.signal_index, "uid": plan.signal_index + wiring.LCOS["head"].uid,
            "packed": plan.packed,
            **{port: {"pin": f"{node}-{ou}", "port": port_index(f"{node}-{ou}")} for port, ou in zip("ABC", plan.ports)}}
    if key in inp.unplaced:
        return f"C{inp.unplaced[key]}", None
    return None, None


def build(inp: Inputs) -> dict[str, Any]:
    """The sheets' data: the snapshot's run, any staleness, the appearance table, the node picker, masts and heads."""
    snap_pairs = [p for p in sml_snapshot.pairs(inp.snapshot) if p.enabled]
    by_source: dict[str, list[sml_snapshot.Pair]] = {}
    for p in snap_pairs:
        by_source.setdefault(p.source, []).append(p)
    masts_out, heads_out = [], []
    picker: dict[tuple[int, str], list[str]] = {}
    for mast in inp.masts:
        heads = heads_of(mast)
        if not heads:
            continue          # a bumper: a destination only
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
        notes = [f"Toward {r.dest}: the twin has no clear case, so which head it lights is unknown." for r in routes
                 if r.diverging is None]
        masts_out.append({
            "mast": mast["mast"], "level": level, "node": node, "type": mtype, "facing": mast["facing"],
            "protects": mast["protects"], "switch": mast["switch"], "heads": [e["id"] for e in entries],
            "all": [{"dest": r.dest, "turnouts": [{"name": t.name, "need": t.need} for t in r.turnouts],
                     "next_clear": r.next_clear, "next_stop": r.next_stop, "twin_aspect": r.twin_aspect,
                     "lamps": {h.role: {"next_clear": lamp(mtype, r.next_clear, h),
                                        "next_stop": lamp(mtype, r.next_stop, h)} for h in heads},
                     "heads": [h.role for h in heads if lights(mtype, r, h)]} for r in routes],
            "notes": notes,
        })
        place = node if node else (f"{LEVEL_NAME[level]}, no node" if level == 1 else LEVEL_NAME[level])
        picker.setdefault((level, place), []).append(mast["mast"])
    switch_of = {m["mast"]: m["switch"] for m in masts_out}

    def mast_order(name: str) -> tuple[int, str]:
        return (int(switch_of[name]) if switch_of[name].isdigit() else 10**6, name)

    def place_order(item: tuple[tuple[int, str], list[str]]) -> tuple[int, int, str]:
        (level, place), _ = item
        n = NODE_RE.match(place)
        return (level, int(n.group(1)) if n else 10**6, place)

    nodes = [{"id": place, "level": level, "level_name": LEVEL_NAME[level], "masts": sorted(names, key=mast_order)}
             for (level, place), names in sorted(picker.items(), key=place_order)]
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
    block, a staging head with no node."""
    out = []
    ids = [h["id"] for h in doc["heads"]]
    out += [f"head {i} is listed twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    picked = [m for n in doc["nodes"] for m in n["masts"]]
    out += [f"{m['mast']} is in {picked.count(m['mast'])} picker entries, not one" for m in doc["masts"]
            if picked.count(m["mast"]) != 1]
    out += [f"{h['id']}: a route with no block" for h in doc["heads"] if h["routes"] and not h["lcos"]["blocks"]]
    out += [f"{h['id']}: a staging head with no LCOS node" for h in doc["heads"] if h["level"] == 1 and not h["node"]]
    return out


def text(doc: Mapping[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n"


def view() -> str:
    """The sheets' JSON for the site build and the local preview (site_views.VIEWS). A stale snapshot is listed in
    the JSON's "stale", not an error, so the page can say so."""
    try:
        doc = build(load_inputs())
    except (sml_snapshot.SnapshotError, ValueError, KeyError) as exc:
        raise LcosRulesError(f"cannot build the LCOS sheets: {exc}") from exc
    bad = check(doc)
    if bad:
        raise LcosRulesError("the LCOS sheets fail a check:\n" + "\n".join(bad))
    return text(doc)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="write nothing; exit 1 when the JSON cannot be built, fails a check, or the snapshot is stale")
    args = ap.parse_args(argv)
    me = Path(__file__).name
    try:
        out = view()
    except LcosRulesError as exc:
        print(f"{me}: {exc}", file=sys.stderr)
        return 1
    doc = json.loads(out)
    if args.check:
        for line in doc["stale"]:
            print(f"{me}: stale snapshot: {line}", file=sys.stderr)
        if doc["stale"]:
            print(f"{me}: {sml_snapshot.REFRESH}", file=sys.stderr)
            return 1
        print(f"{me}: {len(doc['heads'])} heads on {len(doc['masts'])} masts, "
              f"{sum(len(h['differences']) for h in doc['heads'])} differences; ok")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(out, encoding="utf-8")
    print(f"wrote {paths.rel(OUT)}: {len(doc['heads'])} heads on {len(doc['masts'])} masts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
