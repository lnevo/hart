"""Switch direction from the plan and direction_breaks: wiki/pipelines/schematic-panels.md."""

from __future__ import annotations

import collections
import functools
import importlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import plan_bands
import publish_draft as pd
from map_error import MapError
from schematic.plan_tracks import Bands, Levels
from hartlib.core.files import read_bytes
from hartlib.layout import layer_files, track_names

KEY = "direction_breaks"
Graph = dict[str, Any]  # why: the plugin's prepared plan graph, its own JSON shape
Rail = dict[str, int]  # why: {junction node: +1 or -1}, the sense of a band's `rail` (TAU[leg] * rail is +1 eastward)


def _folder(data: Path | None) -> Path:
    """`data`, or publish_draft.DATA as it is when called (a default bound at import keeps the folder of the first
    import, which is a patched one in a test)."""
    return Path(pd.DATA if data is None else data)


def read(sheet: str, data: Path | None = None) -> list[str]:
    runs = layer_files.read("plan_overrides", sheet, _folder(data)).get(KEY)
    if not isinstance(runs, list) or not all(isinstance(r, str) and "-" in r for r in runs):
        raise MapError(
            f'plan_overrides.json[{sheet}] {KEY} must be a list of runs ("1C-5A"), not {runs!r}: each sheet lists '
            "where direction turns back"
        )
    runs = [track_names.run_of(*r.split("-", 1)) for r in runs]
    if len(set(runs)) != len(runs):
        raise MapError(f"plan_overrides.json[{sheet}] {KEY} lists a run twice: {runs}")
    return runs


def _plugin(name: str) -> Any:
    import le_common

    le_common.plugin()
    return importlib.import_module(f"schematic.{name}")


def prepared(data: Path | None = None) -> dict[str, tuple[Graph, dict]]:
    return _prepared(_folder(data))


@functools.cache
def _prepared(data: Path) -> dict[str, tuple[Graph, dict]]:
    # why: sheet.solve's steps before any layout (node ids are the bands'); layer 1 only, as preferences only draw
    sheet = _plugin("sheet")
    inputs = [(str(pd.GRAPHS / g), n) for g, n in pd.INPUTS]
    plan = layer_files.merged(data)
    optlist = [dict(sheet.DEFAULTS, **{k: v for k, v in plan[n].items() if not k.startswith("_")}) for _g, n in inputs]
    declared = [v for o in optlist for v in o.get("helix", {}).values()]
    tracks = sheet.helix_order(declared, optlist[-1])
    return {name: (sheet.prepare(json.loads(read_bytes(g)), o, tracks), o) for (g, name), o in zip(inputs, optlist)}


def switch_tracks(g: Graph) -> list[dict]:
    orient, core = _plugin("orient"), _plugin("core")
    g2, _notes = orient.split_through_loops(g)
    nodes = g2["nodes"]
    return [e for e in g2["edges"] if all(nodes[n]["kind"] in core.JUNCTION for n in (e["u"], e["v"]))]


def break_edges(sheet: str, g: Graph, runs: Sequence[str]) -> set[str]:
    by_run: dict[str, list[str]] = collections.defaultdict(list)
    for e in switch_tracks(g):
        by_run[track_names.edge_run(g["nodes"], e)].append(e["id"])
    missing = [r for r in runs if r not in by_run]
    if missing:
        raise MapError(
            f"plan_overrides.json[{sheet}] {KEY}: {missing} name no track between two switches of the plan "
            f"(runs there: {', '.join(sorted(by_run))})"
        )
    twice = [r for r in runs if len(by_run[r]) > 1]
    if twice:
        raise MapError(
            f"plan_overrides.json[{sheet}] {KEY}: {twice} are each two tracks of the plan; a break names one"
        )
    return {by_run[r][0] for r in runs}


def _groups(g: Graph, sw: Sequence[dict]) -> list[list[str]]:
    junction = _plugin("core").JUNCTION
    adj: dict[str, set[str]] = collections.defaultdict(set)
    for e in sw:
        adj[e["u"]].add(e["v"])
        adj[e["v"]].add(e["u"])
    seen: set[str] = set()
    out = []
    for n, d in g["nodes"].items():
        if d["kind"] not in junction or n in seen:
            continue
        group, todo = [], [n]
        seen.add(n)
        while todo:
            u = todo.pop()
            group.append(u)
            for v in adj[u] - seen:
                seen.add(v)
                todo.append(v)
        out.append(group)
    return out


def _east(g: Graph, opts: Mapping[str, Any]) -> Rail:
    if not opts.get("main_route"):
        return {}
    direction, edits = _plugin("direction"), _plugin("edits")
    rail, _conflicts = direction.east(g, opts["main_route"], lambda r: edits.by_label(g, r))
    return rail


def _west_leg(g: Graph, opts: Mapping[str, Any]) -> tuple[str, str] | None:
    west = _plugin("layout").west_end_node(g, opts)
    for e in g["edges"] if west is not None else ():
        if west in (e["u"], e["v"]):
            return (e["v"], e["vp"]) if e["u"] == west else (e["u"], e["up"])
    return None


def _sign(sheet: str, group: Sequence[str], sig: Rail, east: Rail, west: tuple[str, str] | None) -> int:
    # why: a group takes the main route's way where it reaches it, else left_end leaves west
    votes = {n: sig[n] == east[n] for n in group if n in east}
    if votes and len(set(votes.values())) > 1:
        odd = sorted(n for n, v in votes.items() if v != (sum(votes.values()) * 2 > len(votes)))
        raise MapError(
            f"plan_overrides.json[{sheet}] {KEY} and the main route disagree on the direction at {odd[:8]}: move "
            "a break so every switch the main route reaches faces its way"
        )
    if votes:
        return 1 if all(votes.values()) else -1
    if west is not None and west[0] in group:
        return 1 if sig[west[0]] * _plugin("core").TAU[west[1]] == -1 else -1
    raise MapError(
        f"{sheet}: switches {sorted(group)[:5]} have no direction: no main route reaches them and left_end is not "
        "among them"
    )


def solve(sheet: str, g: Graph, opts: Mapping[str, Any], runs: Sequence[str]) -> Rail:
    sw = switch_tracks(g)
    sig = _plugin("orient").colour(g, sw, break_edges(sheet, g, runs))
    if sig is None:
        raise MapError(
            f"plan_overrides.json[{sheet}] {KEY} {runs}: a loop of the plan has no direction with these breaks "
            "(it turns back an odd number of times where it should not, or the reverse); add or remove a break on it"
        )
    east, west = _east(g, opts), _west_leg(g, opts)
    out: Rail = {}
    for group in _groups(g, sw):
        s = _sign(sheet, group, sig, east, west)
        out.update({n: s * sig[n] for n in group})
    return out


def facts(sheet: str, data: Path | None = None) -> Rail:
    return _facts(sheet, _folder(data))


@functools.cache
def _facts(sheet: str, data: Path) -> Rail:
    got = _prepared(data)
    if sheet not in got:
        raise MapError(f"no plan input for sheet {sheet!r} (inputs: {', '.join(got)})")
    g, opts = got[sheet]
    return solve(sheet, g, opts, read(sheet, data))


def sheet_of(title: str, data: Path | None = None) -> str:
    for sheet in track_names.PLAN_GRAPHS:
        if title in plan_bands.band_levels(layer_files.read("plan_overrides", sheet, _folder(data))):
            return sheet
    raise MapError(f"no sheet of plan_overrides.json draws band {title!r}")


def band_rails(bands: Bands, levels: Levels, data: Path | None = None) -> dict[int, Rail]:
    data = _folder(data)
    out: dict[int, Rail] = {}
    for bi, (title, band, _o) in enumerate(bands):
        if not plan_bands.band_level(title, levels):
            continue
        sheet = sheet_of(title, data)
        rail = facts(sheet, data)
        junctions = [n for n, d in band["nodes"].items() if d["kind"] in ("switch", "dx")]
        lost = sorted(n for n in junctions if n not in rail)
        if lost:
            raise MapError(f"{title}: junctions {lost} are drawn but not in {sheet}'s plan graph")
        out[bi] = {n: rail[n] for n in junctions}
    return out
