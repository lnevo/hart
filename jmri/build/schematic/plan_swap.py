#!/usr/bin/env hart-python
"""Swap the AnyRail plan the railroad is built from (wiki/pipelines/schematic-panels.md, "A new plan").

    make plan-swap PLAN=<file.any> VERSION=5.6N

Names the plan in plan.json, reads its track graphs, carries the switch numbers and permanent numbers to the switches
that moved, runs `make panels`, and lists what is left to do by hand and by the owner. Safe to run again after a stop: the earlier
plan is always the one on main."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("jmri/build/schematic")
import plan_source
import plan_switches
import publish_draft as pd
from hartlib.layout import layer_files, levels, permanent_numbers, plan_file
from hartlib.layout.relabel_places import PX_PER_CM, nodes_at

ROOT = hartlib.root.REPO_ROOT
PANELS = ["make", "panels"]
LEVEL_CUT_CM = "-5"  # the two levels part here
HEIGHTS = {"lower": ("-100", LEVEL_CUT_CM), "main_upper": (LEVEL_CUT_CM, "100")}
MAY_BE = 3  # how many switches of the same kind and hand are named for a lost one
NUMBER = re.compile(r"\bN\d{4}")

Graph = Mapping[str, Any]
Place = dict[str, Any]
Around = tuple[str, int, dict[str, tuple[str, str]]]  # kind, hand, {leg: (what it leads to, that one's leg)}


class SwapError(Exception):
    pass


class Carried(NamedTuple):
    moved: dict[str, tuple[Place, Place]]  # {switch: (its place in the old plan, in the new one)}
    lost: dict[str, list[str]]  # {switch with no place in the plan: the ids of the switches it may be}
    unnumbered: list[str]  # the ids of the new plan's switches with no number
    names: dict[str, str]  # {a switch's id in either graph: its name}


class Sheet(NamedTuple):
    moved: dict[str, tuple[Place, Place]]  # Carried.moved
    lost: list[Place]  # the last plan's places of the switches with none in the new one
    hand: list[str]  # the hand edits left


def place_name(place: Place) -> str:
    return f"Switch {place['label']}{place.get('alias', '')}"


def spot(node: Mapping[str, Any]) -> list[float]:
    return [round(c / PX_PER_CM, 1) for c in node["xy"]]


def found(places: Sequence[Place], graph: Graph) -> dict[str, str]:
    """{node id: switch} of the places with one switch."""
    hits = {place_name(p): nodes_at(p, graph["nodes"]) for p in places}
    return {ids[0]: name for name, ids in hits.items() if len(ids) == 1}


def around(node: str, graph: Graph, names: Mapping[str, str]) -> Around:
    legs = {}
    for e in graph["edges"]:
        for a, leg, b, far in ((e["u"], e["up"], e["v"], e["vp"]), (e["v"], e["vp"], e["u"], e["up"])):
            if a == node:
                end = graph["nodes"][b]
                legs[leg] = names.get(b) or ((end.get("sub") or "cut") if end["kind"] == "end" else "?"), far
    d = graph["nodes"][node]
    return d["kind"], d["hand"], legs


def nearest(node: Mapping[str, Any], ids: Iterable[str], nodes: Mapping[str, Mapping[str, Any]]) -> list[str]:
    at = [*spot(node), node["z"]]
    return sorted(ids, key=lambda n: math.dist(at, [*spot(nodes[n]), nodes[n]["z"]]))[:MAY_BE]


def carry(old: Graph, old_places: Sequence[Place], new: Graph, places: Sequence[Place]) -> Carried:
    """Gives each of `places` with no switch the one new switch of the same kind and hand between the same neighbours,
    one of them numbered, and writes its position in the place. `moved` has those an earlier run placed too."""
    was, now = found(old_places, old), found(places, new)
    at = {name: n for n, name in was.items()}
    missing = {place_name(p): p for p in places if place_name(p) not in now.values()}
    while True:
        still = {n: name for n, name in was.items() if name in now.values()}
        free = {n: around(n, new, now) for n, d in new["nodes"].items() if d["kind"] != "end" and n not in now}
        old_around = {name: around(at[name], old, still) for name in missing if name in at}
        fits = {
            name: [n for n in free if free[n] == like]
            for name, like in old_around.items()
            if any(to in still.values() for to, _leg in like[2].values())
        }
        claims = Counter(n for ids in fits.values() for n in ids)
        sure = {name: ids[0] for name, ids in fits.items() if len(ids) == 1 and claims[ids[0]] == 1}
        if not sure:
            break
        for name, n in sure.items():
            node = new["nodes"][n]
            missing.pop(name).update(cm=spot(node), z=round(node["z"], 1))
            now[n] = name
    lost = {name: fits.get(name, []) for name in missing}
    for name, like in old_around.items():
        alike = [n for n in free if free[n][:2] == like[:2]]
        lost[name] = lost[name] or nearest(old["nodes"][at[name]], alike, new["nodes"])
    return Carried(moved_places(old, old_places, new, places), lost, list(free), was | now)


def moved_places(
    old: Graph, old_places: Sequence[Place], new: Graph, places: Sequence[Place]
) -> dict[str, tuple[Place, Place]]:
    was, now = found(old_places, old), found(places, new)
    both = set(was.values()) & set(now.values())
    was, now = ({n: name for n, name in names.items() if name in both} for names in (was, now))
    old_around = {name: around(n, old, was) for n, name in was.items()}
    stays = {name for n, name in now.items() if around(n, new, now) == old_around[name]}
    before = {place_name(p): p for p in old_places}
    return {
        name: (before[name], p)
        for p in places
        if (name := place_name(p)) in stays and (before[name]["cm"], before[name]["z"]) != (p["cm"], p["z"])
    }


def in_old_order(old: Graph, new: Graph, names: Mapping[str, str]) -> dict[str, Any]:
    """`new` with each switch and track of `old` in its old place in the file, the tracks with their old ids, so that
    what is numbered in that order stays as it was. `names`: Carried.names."""
    # why: a switch's id is its position, so the plugin's --like takes a moved one and its tracks for new

    def track(e: Mapping[str, Any]) -> frozenset[tuple[str, str]]:
        return frozenset((names.get(e[end], e[end]), e[port]) for end, port in (("u", "up"), ("v", "vp")))

    shared = Counter(track(e) for g in (old, new) for e in g["edges"])
    ids = {track(e): e["id"] for e in old["edges"] if shared[track(e)] == 2}
    edges = [{**e, "id": ids.get(track(e), e["id"])} for e in new["edges"]]
    edge_at = {e["id"]: i for i, e in enumerate(old["edges"])}
    node_at = {names.get(n, n): i for i, n in enumerate(old["nodes"])}
    nodes = sorted(new["nodes"].items(), key=lambda item: node_at.get(names.get(item[0], item[0]), len(node_at)))
    return {**new, "nodes": dict(nodes), "edges": sorted(edges, key=lambda e: edge_at.get(e["id"], len(edge_at)))}


def piece_nodes(pieces: Mapping[str, Mapping[str, str]]) -> dict[str, dict[str, Any]]:
    """{permanent number: its switch, as in a plan graph} of switch_pieces.csv's rows by number."""
    return {
        number: {"kind": row["kind"], "xy": [float(row[c]) * PX_PER_CM for c in "xy"], "z": float(row["z"])}
        for number, row in pieces.items()
    }


def same_answers(
    moved: Iterable[tuple[Place, Place]],
    pieces: Mapping[str, Mapping[str, str]],
    nodes: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    """The `--same` answers of build_permanent_numbers.py for the moved switches. `pieces`: the old plan's
    switch_pieces.csv by number; `nodes`: the new plan's switches by AnyRail element (plan_switches.read)."""
    old_nodes = piece_nodes(pieces)
    answers = []
    for before, after in moved:
        numbers, elements = nodes_at(before, old_nodes), nodes_at(after, nodes)
        if len(numbers) != 1 or len(elements) != 1:
            raise SwapError(f"{place_name(after)}: numbers {numbers} and plan pieces {elements}, not one of each")
        answers.append(f"--same={numbers[0]}={elements[0]}")
    return answers


def at_base(path: Path, base: str) -> str:
    rel = path.relative_to(ROOT).as_posix()
    return subprocess.run(["git", "show", f"{base}:{rel}"], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def places_of(section: Mapping[str, Any]) -> list[Place]:
    return [p for e in section["edits"] if e.get("op") == "relabel" for p in e["places"]]


def name_plan(plan: Path, version: str) -> None:
    data = json.loads(plan_file.PLAN_JSON.read_text(encoding="utf-8"))
    inside = plan.is_relative_to(plan_source.LAYOUT)
    data["file"] = plan.relative_to(plan_source.LAYOUT).as_posix() if inside else plan.name
    data["version"] = version
    plan_file.PLAN_JSON.write_text(layer_files.dumps(data), encoding="utf-8")
    if not inside:
        print(f"{plan} is not under {plan_source.LAYOUT}: set ANYRAIL_PLAN to it for any command you run by hand")


def schematic(*args: str | Path) -> list[str]:
    done = subprocess.run([pd.plugin() / "bin/schematic", *args], stdout=subprocess.PIPE, text=True)
    if done.returncode:
        raise SwapError(f"{done.stdout}schematic {args[0]} stopped")
    return done.stdout.splitlines()


def read_graphs(plan: Path, base: str) -> dict[str, list[str]]:
    """Writes parts.json and the plan graphs; {sheet: what the plugin says is new or gone}."""
    schematic("anyplan", plan, "--parts", plan_source.PARTS)
    graphs = {sheet: pd.DATA / rel for sheet, rel in levels.PLAN_GRAPHS.items()}
    changes = {}
    with tempfile.TemporaryDirectory() as tmp:
        for sheet, path in graphs.items():
            old = Path(tmp) / path.name
            old.write_text(at_base(path, base), encoding="utf-8")
            notes = schematic("plan", plan, path, "--z-range", *HEIGHTS[sheet], "--like", old)
            like = [n.removeprefix(f"like {old}: ") for n in notes if n.startswith(f"like {old}: ")]
            changes[sheet] = [n for n in like if n.startswith(("new: ", "no longer "))]
    schematic("anyplan", plan, "--cut", LEVEL_CUT_CM, "--stubs", *graphs.values())
    for path in graphs.values():
        graph = json.loads(path.read_text(encoding="utf-8"))
        kept = {k: v for k, v in graph.items() if k not in ("notes", "cuts")}
        path.write_text(json.dumps(kept, indent=1), encoding="utf-8")
    return changes


def describe(node: Mapping[str, Any]) -> str:
    hand = {1: "right-hand ", -1: "left-hand "}.get(node.get("hand") or 0, "")
    return f"{node['label']}, a {hand}{node['kind']} at {spot(node)}, height {node['z']:g} cm"


def carry_sheet(sheet: str, changes: Sequence[str], base: str) -> Sheet:
    """Carries one sheet's switch numbers."""
    path = pd.DATA / levels.PLAN_GRAPHS[sheet]
    old, new = json.loads(at_base(path, base)), json.loads(path.read_text(encoding="utf-8"))
    overrides = layer_files.path("plan_overrides")
    whole = json.loads(overrides.read_text(encoding="utf-8"))
    old_places = places_of(json.loads(at_base(overrides, base))[sheet])
    got = carry(old, old_places, new, places_of(whole[sheet]))
    if got.moved:
        overrides.write_text(layer_files.dumps(whole), encoding="utf-8")
        path.write_text(json.dumps(in_old_order(old, new, got.names), indent=1), encoding="utf-8")
    before = {name: old["nodes"][n] for n, name in found(old_places, old).items()}
    hand = []
    for name, ids in got.lost.items():
        was = f" (it was {describe(before[name])})" if name in before else ""
        may_be = "; ".join(describe(new["nodes"][n]) for n in ids) or "none"
        hand.append(
            f"{name}{was} has no place in the plan: set it in the `relabel` edit of plan_overrides.json, or delete "
            f"it there if the switch is gone. It may be: {may_be}"
        )
    hand += [f"{describe(new['nodes'][n])}: give it a place and a number in `relabel`" for n in got.unnumbered]
    # why: on a second run a switch carried by the first one is found at its place, not moved
    carried = {n for n in got.names if sum(name == got.names[n] for name in got.names.values()) > 1}
    open_ids = {n for n, name in got.names.items() if name in got.lost}.union(got.unnumbered)
    rest = [words for line in changes if not carried.intersection(words := line.split())]
    open_ids |= {w for words in rest if open_ids.intersection(words) for w in words if w.startswith("END:")}
    hand += [" ".join(got.names.get(w, w) for w in words) for words in rest if not open_ids.intersection(words)]
    if tracks := sum("track" in words and bool(open_ids.intersection(words)) for words in rest):
        hand.append(f"{tracks} new or gone tracks at those switches need no edit of their own: see {path.name}")
    if got.unnumbered:
        hand.append('put the newly numbered switches in the hand data: step 3 of "A new plan" in schematic-panels.md')
    return Sheet(got.moved, [p for p in old_places if place_name(p) in got.lost], hand)


def hand_files_naming(lost: Sequence[Place], pieces: Mapping[str, Mapping[str, str]], numbers: str) -> list[str]:
    """Each hand file with a permanent number that goes if the `lost` switches are gone. `pieces`, `numbers`: the last
    plan's switch_pieces.csv by number and the text of its permanent_numbers.csv."""
    nodes = piece_nodes(pieces)
    switches = {number for place in lost for number in nodes_at(place, nodes)}
    going = switches | {
        row["number"]
        for row in csv.DictReader(numbers.splitlines())
        if not row["retired"] and switches.intersection(NUMBER.findall(row["parts"]))
    }
    out = []
    for path in sorted([*pd.DATA.parent.glob("*.*"), *pd.DATA.glob("*.*")]):
        made = path in (permanent_numbers.NUMBERS, permanent_numbers.PIECES) or "_generated." in path.name
        if made or path.suffix not in (".csv", ".json") or ".columns." in path.name:
            continue
        if named := sorted(going.intersection(NUMBER.findall(path.read_text(encoding="utf-8")))):
            out.append(f"{path.relative_to(ROOT)} names these; take out those that are gone: {', '.join(named)}")
    return out


def run(cmd: Sequence[str], env: Mapping[str, str]) -> tuple[int, list[str]]:
    """Runs a command; (its exit code, its lines, for make panels the last step's)."""
    step: list[str] = []
    with subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
        for line in proc.stdout or ():
            print(line, end="", flush=True)
            if line.startswith("== "):
                step = []
            step.append(line.strip())
    return proc.returncode, step


def rebuild(numbers: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, list[str]]:
    """Runs the `numbers` command if there is one, then make panels; (the exit code, where it stopped, its lines)."""
    if numbers:
        code, lines = run(numbers, env)
        if code:
            return code, "build_permanent_numbers.py", lines
    code, lines = run(PANELS, env)
    if code and lines[:1] == ["== plan-lengths"]:
        # why: the lengths are found on the blocks that make panels has just written
        code, lines = run(["python3", "jmri/build/schematic/plan_lengths.py"], env)
        if code:
            return code, "plan_lengths.py", lines
        code, lines = run(PANELS, env)
    return code, lines[0].removeprefix("== ") if lines else "make panels", lines


def changed_folders() -> list[str]:
    status = subprocess.run(
        ["git", "status", "--porcelain", "-z", "--no-renames"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    folders = Counter(str(Path(entry[3:]).parent) for entry in status.split("\0") if entry)
    return [f"{folder}: {count}" for folder, count in sorted(folders.items())]


def show(title: str, lines: Sequence[str]) -> None:
    print(f"\n{title}")
    print("\n".join(f"- {line}" for line in lines or ["nothing"]))


def swap(plan: Path, version: str) -> int:
    base = subprocess.run(
        ["git", "merge-base", "HEAD", "origin/main"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()
    name_plan(plan, version)
    changes = read_graphs(plan, base)
    hand: list[str] = []
    moved: list[tuple[Place, Place]] = []
    lost: list[Place] = []
    for sheet, lines in changes.items():
        got = carry_sheet(sheet, lines, base)
        for name, (before, after) in got.moved.items():
            print(f"{name} moved {math.dist(before['cm'], after['cm']):.1f} cm: numbers carried over")
        moved += got.moved.values()
        lost += got.lost
        hand += got.hand
    pieces = {r["number"]: r for r in csv.DictReader(at_base(permanent_numbers.PIECES, base).splitlines())}
    if lost:
        hand += hand_files_naming(lost, pieces, at_base(permanent_numbers.NUMBERS, base))
    env = os.environ | {"ANYRAIL_PLAN": str(plan)}
    numbers: list[str] = []
    if moved:
        same = same_answers(moved, pieces, plan_switches.read(plan)[1])
        numbers = ["python3", "jmri/build/schematic/build_permanent_numbers.py", *same]
    code, stop, lines = rebuild(numbers, env)
    owner = []
    if code == 0:
        hand += [line for line in lines if "--restamp" in line]
        for script in ("jmri/build/anyrail/levels_svg.py", "jmri/layouts/hart/scripts/export_track_lengths.py"):
            code = code or subprocess.run([sys.executable, script], cwd=ROOT, env=env).returncode
    else:
        owner = [line for line in lines if "--retire N" in line]
        if owner and numbers:
            hand.append(f"add the owner's answers to this command and run it: {shlex.join(numbers)}")
        if stop.startswith("approved-"):
            owner.append(f"approve the panel or desks that {stop} names above")
        if not owner:
            hand.append(f"stopped at {stop}; its message is above")
    if lost:
        names = ", ".join(map(place_name, lost))
        owner.insert(0, f"say which switch of the new plan each of these is, or that it is gone: {names}")
    if json.loads(at_base(plan_file.PLAN_JSON, base))["version"] != version:
        was, now = (len(json.loads(t)) for t in (at_base(plan_source.PARTS, base), plan_source.PARTS.read_text()))
        hand.append(f"ADR-046: add the amendment for plan {version} ({now} parts; the last plan has {was})")
    show("Changed files, by folder:", changed_folders())
    show("Left to do by hand:", hand)
    show("For the owner:", owner)
    return code


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("plan", type=Path, help="the AnyRail .any file")
    ap.add_argument("version", help="its version, such as 5.6N")
    args = ap.parse_args(argv)
    if not args.plan.is_file() or not args.version:
        ap.error(
            f"give PLAN=<file.any> that exists and VERSION=<its version>, not {str(args.plan)!r}, {args.version!r}"
        )
    try:
        return swap(args.plan.resolve(), args.version)
    except (SwapError, pd.PluginMissing) as exc:
        print(f"plan_swap.py: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
