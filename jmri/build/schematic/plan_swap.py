#!/usr/bin/env hart-python
"""Swap the AnyRail plan the railroad is built from (wiki/pipelines/schematic-panels.md, "A new plan").

    make plan-swap PLAN=<file.any> VERSION=5.6N

Names the plan in plan.json, reads its track graphs, carries the switch numbers and permanent numbers to the switches
that moved, runs `make panels`, and lists what is left to do by hand and by the owner. Safe to run again after a stop: the earlier
plan is always the one on main."""

from __future__ import annotations

import argparse
import copy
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
from hartlib.layout import block_lengths, devices, layer_files, levels, permanent_numbers, plan_file
from hartlib.layout.relabel_places import PLACE_CM, PX_PER_CM, nodes_at
from plan_switches import Switch, Switches

ROOT = hartlib.root.REPO_ROOT
NUMBERED = (  # what build_permanent_numbers.py carries from its last run
    *(permanent_numbers.NUMBERS, permanent_numbers.PIECES, devices.Files.here().master),
    *(block_lengths.PLAN, block_lengths.MEASURED),
)
PANELS = ["make", "panels"]
LEVEL_CUT_CM = "-5"  # the two levels part here
HEIGHTS = {"lower": ("-100", LEVEL_CUT_CM), "main_upper": (LEVEL_CUT_CM, "100")}
MAY_BE = 3  # how many switches of the same kind and hand are named for a lost one
NUMBER = re.compile(r"\bN\d{4}")

Graph = Mapping[str, Any]
Place = dict[str, Any]


class SwapError(Exception):
    pass


class Pieces(NamedTuple):
    """The switches of both plans, each plan whole, with the GUIDs AnyRail keeps on them."""

    old: Switches  # by permanent number
    new: Switches  # by AnyRail element
    nodes: Mapping[str, Mapping[str, Any]]  # the new plan's, by element, as in a plan graph

    def at_places(self, places: Iterable[Place]) -> dict[str, Switch]:
        """{switch: its piece} of the old plan's places."""
        nodes = piece_nodes(self.old)
        return {place_name(p): self.old[ids[0]] for p in places if len(ids := nodes_at(p, nodes)) == 1}

    def at_nodes(self, graph: Graph) -> dict[str, Switch]:
        """{node id: its piece} of a graph of the new plan."""
        at = {(*d["xy"], d["z"]): self.new[element] for element, d in self.nodes.items()}
        switches = {n: d for n, d in graph["nodes"].items() if d["kind"] != "end"}
        return {n: at[key] for n, d in switches.items() if (key := (*d["xy"], d["z"])) in at}


class Carried(NamedTuple):
    moved: dict[str, tuple[Place, Place]]  # {switch: (its place in the old plan, in the new one)}
    lost: dict[str, list[str]]  # {switch with no place in the plan: the ids of the switches it may be}
    unnumbered: list[str]  # the ids of the new plan's switches with no number
    names: dict[str, str]  # {a switch's id in either graph: its name}
    reset: dict[str, Place | None]  # {switch: the place a run or a hand gave it, now changed; None for a missing one}
    stayed: dict[str, Place]  # {switch: its place}: the unmoved ones no GUID was found for


class Sheet(NamedTuple):
    moved: dict[str, tuple[Place, Place]]  # Carried.moved
    stayed: dict[str, Place]  # Carried.stayed
    lost: list[Place]  # the last plan's places of the switches with none in the new one
    hand: list[str]  # the hand edits left


def place_name(place: Place) -> str:
    return f"Switch {place['label']}{place.get('alias', '')}"


def spot(node: Mapping[str, Any]) -> list[float]:
    return [round(c / PX_PER_CM, 1) for c in node["xy"]]


def differ(a: Place, b: Place) -> bool:
    return (a["cm"], a["z"]) != (b["cm"], b["z"])


def found(places: Sequence[Place], graph: Graph) -> dict[str, str]:
    """{node id: switch} of the places with one switch."""
    hits = {place_name(p): nodes_at(p, graph["nodes"]) for p in places}
    return {ids[0]: name for name, ids in hits.items() if len(ids) == 1}


def nearest(node: Mapping[str, Any], ids: Iterable[str], nodes: Mapping[str, Mapping[str, Any]]) -> list[str]:
    at = [*spot(node), node["z"]]
    return sorted(ids, key=lambda n: math.dist(at, [*spot(nodes[n]), nodes[n]["z"]]))[:MAY_BE]


def homes(old_at: Switches, new_at: Switches, pieces: Pieces) -> dict[str, str]:
    """{switch: the key in `new_at` of its AnyRail piece}, by GUID, kind and hand. `old_at`: {switch: its piece in the
    old plan}; `new_at`: the new plan's pieces, by any key. A GUID that is missing, or on two pieces of a plan, gives none."""
    copies = [Counter(map(plan_switches.piece, plan.values())) for plan in (pieces.old, pieces.new)]
    node_of = {plan_switches.piece(s): n for n, s in new_at.items()}
    sure = {
        name: node_of[key]
        for name, s in old_at.items()
        if s.guid and (key := plan_switches.piece(s)) in node_of and all(c[key] == 1 for c in copies)
    }
    return {name: n for name, n in sure.items() if plan_switches.same_type(old_at[name], new_at[n])}


def may_be_same(was: Switch | None, now: Switch | None, pieces: Pieces) -> bool:
    """Whether the piece `now` at a switch's place may be that switch, whose piece was `was`: no GUID shows that it is
    another switch of the old plan, or that the switch stands elsewhere in the new one."""
    a, b = (plan_switches.piece(s) if s and s.guid else None for s in (was, now))
    old, new = ({plan_switches.piece(s) for s in plan.values() if s.guid} for plan in (pieces.old, pieces.new))
    return a == b or (a not in new and b not in old)


def carry(old: Graph, old_places: Sequence[Place], new: Graph, places: list[Place], pieces: Pieces) -> Carried:
    """Puts each of `old_places` whose AnyRail GUID the new plan has at that switch, whatever place it has in `places`.
    Any other of `places` keeps the switch it stands at, unless that one is taken or a GUID shows that it is another's.
    `moved` has the switches an earlier run carried too."""
    at = {name: n for n, name in found(old_places, old).items()}
    own = {place_name(p): p for p in old_places}
    old_at, new_at = pieces.at_places(old_places), pieces.at_nodes(new)
    home = homes(old_at, new_at, pieces)
    now = {n: name for name, n in home.items()}  # {node id in the new graph: switch}
    left = {place_name(p): p for p in places}
    reset: dict[str, Place | None] = {}
    lost = []
    for i, (name, place) in enumerate(own.items()):
        if name not in home:
            continue
        if nodes_at(place, new["nodes"]) != [home[name]]:
            node = new["nodes"][home[name]]
            place = place | {"cm": spot(node), "z": round(node["z"], 1)}
        last = left.get(name)
        if last is None:
            reset[name] = None
            places.insert(i, dict(place))
        elif differ(last, place):
            if differ(last, own[name]):
                reset[name] = dict(last)
            last.update(cm=place["cm"], z=place["z"])
    others = [name for name in left if name not in home]
    for name in sorted(others, key=lambda n: n not in own or differ(own[n], left[n])):
        ids = nodes_at(left[name], new["nodes"])
        free = len(ids) == 1 and ids[0] not in now
        if free and (name not in own or may_be_same(old_at.get(name), new_at.get(ids[0]), pieces)):
            now[ids[0]] = name
        else:
            lost.append(name)

    unnumbered = [n for n, d in new["nodes"].items() if d["kind"] != "end" and n not in now]
    may_be: dict[str, list[str]] = {name: [] for name in lost}
    for name in [n for n in lost if n in at]:
        gone = old["nodes"][at[name]]
        alike = [n for n in unnumbered if all(new["nodes"][n][k] == gone[k] for k in ("kind", "hand"))]
        may_be[name] = nearest(gone, alike, new["nodes"])
    carried = {name: p for p in places if (name := place_name(p)) in own and name not in lost}
    names = {n: name for name, n in at.items() if name not in carried} | now
    names |= {at[name]: name for name in carried if name in at}
    moved = {name: (own[name], p) for name, p in carried.items() if differ(own[name], p)}
    stayed = {name: p for name, p in carried.items() if name not in moved and name not in home}
    return Carried(moved, may_be, unnumbered, names, reset, stayed)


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


def old_switches(text: str) -> dict[str, Switch]:
    """{permanent number: its switch, without its legs} of the text of switch_pieces.csv."""
    rows = {r["number"]: r for r in csv.DictReader(text.splitlines())}
    return {
        number: Switch(r["guid"], r["element"], r["kind"], r["hand"], *(float(r[c]) for c in "xyz"), legs={})
        for number, r in rows.items()
    }


def piece_nodes(switches: Switches) -> dict[str, dict[str, Any]]:
    """`switches` as in a plan graph."""
    return {n: {"kind": s.kind, "xy": [s.x * PX_PER_CM, s.y * PX_PER_CM], "z": s.z} for n, s in switches.items()}


def same_answers(moved: Iterable[tuple[Place, Place]], pieces: Pieces, last: Switches) -> dict[str, str]:
    """The `--same` answers of build_permanent_numbers.py for the moved switches, and for those the last run left at
    another place, or as another piece, than the new plan has. `last`: that run's switches by permanent number."""
    old_nodes = piece_nodes(pieces.old)
    answers = {
        number: element
        for number, element in homes(pieces.old, pieces.new, pieces).items()
        if (was := last.get(number))
        and (plan_switches.apart(was, now := pieces.new[element]) > PLACE_CM or was.guid != now.guid)
    }
    for before, after in moved:
        numbers, elements = nodes_at(before, old_nodes), nodes_at(after, pieces.nodes)
        if len(numbers) != 1 or len(elements) != 1:
            raise SwapError(f"{place_name(after)}: numbers {numbers} and plan pieces {elements}, not one of each")
        answers[numbers[0]] = elements[0]
    return answers


def replaced(
    stayed: Mapping[str, Place], pieces: Pieces, last: Switches, answers: Mapping[str, str]
) -> dict[str, tuple[str, str]]:
    """{switch: (its number, the element)} of the `stayed` ones that are a new piece of the same type at the same place.
    `answers`, `last`: what same_answers gave and took; a number it answered, or one the last run retired, is left out."""
    old_nodes = piece_nodes(pieces.old)
    old, new = ({s.guid for s in plan.values()} for plan in (pieces.old, pieces.new))
    out = {}
    for name, place in stayed.items():
        numbers, elements = nodes_at(place, old_nodes), nodes_at(place, pieces.nodes)
        if len(numbers) != 1 or len(elements) != 1:
            continue
        number, element = numbers[0], elements[0]
        was, now = pieces.old[number], pieces.new[element]
        fresh = was.guid and now.guid and was.guid not in new and now.guid not in old
        answered = number in answers or element in answers.values()
        if fresh and plan_switches.same_type(was, now) and number in last and not answered:
            out[name] = number, element
    return out


def returned(pieces: Pieces, numbers: Mapping[str, permanent_numbers.Numbered]) -> list[str]:
    """The switches of the last plan that an earlier run retired in `numbers` and the new plan has again."""
    return [n for n in homes(pieces.old, pieces.new, pieces) if n in numbers and numbers[n].retired]


def at_base(path: Path, base: str) -> str:
    rel = path.relative_to(ROOT).as_posix()
    return subprocess.run(["git", "show", f"{base}:{rel}"], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def places_of(section: Mapping[str, Any]) -> list[Place]:
    (places,) = (e["places"] for e in section["edits"] if e.get("op") == "relabel")
    return places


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


def carry_sheet(sheet: str, changes: Sequence[str], base: str, pieces: Pieces) -> Sheet:
    """Carries one sheet's switch numbers."""
    path = pd.DATA / levels.PLAN_GRAPHS[sheet]
    old, new = json.loads(at_base(path, base)), json.loads(path.read_text(encoding="utf-8"))
    overrides = layer_files.path("plan_overrides")
    whole = json.loads(overrides.read_text(encoding="utf-8"))
    old_places = places_of(json.loads(at_base(overrides, base))[sheet])
    as_read = copy.deepcopy(whole)
    got = carry(old, old_places, new, places_of(whole[sheet]), pieces)
    if whole != as_read:
        overrides.write_text(layer_files.dumps(whole), encoding="utf-8")
    for name, last in got.reset.items():
        had = f"its place was {last['cm']} at height {last['z']:g} cm" if last else "it had no place"
        print(f"{name}: {had} in {overrides.name}; it is now at its AnyRail piece")
    if got.moved:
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
    return Sheet(got.moved, got.stayed, [p for p in old_places if place_name(p) in got.lost], hand)


def hand_files_naming(lost: Sequence[Place], switches_before: Switches, numbers: str) -> list[str]:
    """Each hand file with a permanent number that goes if the `lost` switches are gone. `switches_before`: the last
    plan's, by number; `numbers`: the text of its permanent_numbers.csv."""
    nodes = piece_nodes(switches_before)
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
    pieces = Pieces(old_switches(at_base(permanent_numbers.PIECES, base)), *plan_switches.read(plan))
    known = permanent_numbers.read()
    if back := [f"{n} ({known[n].id})" for n in returned(pieces, known)]:
        files = shlex.join(p.relative_to(ROOT).as_posix() for p in NUMBERED)
        raise SwapError(
            f"an earlier run retired {', '.join(back)}, and this plan has these switches again. Nothing is written. "
            f"Run this, then the same command again:\n\n  git restore --source={base} -- {files}\n\n"
            "Give the owner's --same and --retire answers since then again, and put back by hand the rows taken out of "
            "the hand files for these switches"
        )
    name_plan(plan, version)
    changes = read_graphs(plan, base)
    hand: list[str] = []
    moved: list[tuple[Place, Place]] = []
    stayed: dict[str, Place] = {}
    lost: list[Place] = []
    for sheet, lines in changes.items():
        got = carry_sheet(sheet, lines, base, pieces)
        for name, (before, after) in got.moved.items():
            print(f"{name} moved {math.dist(before['cm'], after['cm']):.1f} cm: numbers carried over")
        moved += got.moved.values()
        stayed |= got.stayed
        lost += got.lost
        hand += got.hand
    if lost:
        hand += hand_files_naming(lost, pieces.old, at_base(permanent_numbers.NUMBERS, base))
    env = os.environ | {"ANYRAIL_PLAN": str(plan)}
    numbers: list[str] = []
    last = old_switches(permanent_numbers.PIECES.read_text(encoding="utf-8"))
    same = same_answers(moved, pieces, last)
    for name, (number, element) in replaced(stayed, pieces, last, same).items():
        same[number] = element
        print(f"{name} is a new piece at the same place: it kept its number {number}")
    if same:
        flags = [f"--same={number}={element}" for number, element in same.items()]
        numbers = ["python3", "jmri/build/schematic/build_permanent_numbers.py", *flags]
    code, stop, lines = rebuild(numbers, env)
    owner = []
    if code == 0:
        hand += [line for line in lines if "--restamp" in line]
        to_run = ["jmri/build/anyrail/levels_svg.py", "jmri/layouts/hart/scripts/export_track_lengths.py"]
        while to_run and code == 0:
            script = to_run.pop(0)
            code = subprocess.run([sys.executable, script], cwd=ROOT, env=env).returncode
        if code:
            skipped = "".join(f"; {s} was not run" for s in to_run)
            hand.append(f"stopped at {script}; its message is above{skipped}")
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
