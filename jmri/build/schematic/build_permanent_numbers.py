#!/usr/bin/env hart-python
"""Give every switch, mast and block its permanent number, and carry the numbers to a new AnyRail plan (ADR-033,
amendment of 2026-12-29).

    python3 jmri/build/schematic/build_permanent_numbers.py                       # write both files
    python3 jmri/build/schematic/build_permanent_numbers.py --check               # exit 1 if one is stale
    python3 jmri/build/schematic/build_permanent_numbers.py --same N0012=30400    # N0012 is the plan's piece 30400
    python3 jmri/build/schematic/build_permanent_numbers.py --retire N0012        # N0012 is gone

Writes permanent_numbers.csv and switch_pieces.csv (hartlib.layout.permanent_numbers), and gives the last device list
and the two block length files the IDs of now. A switch is recognised by
plan_switches.match. The rest follow from the switches: a crossover is its halves, a block the switch legs and track
ends round it, a home mast its switch and leg, an intermediate mast its block, a hidden mast its block's track end.
A number that is not recognised is retired, unless its device is, or was at the last build, wired or in the owner's
file: then nothing is written and each such number is listed with what looks most like it."""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("jmri/build/schematic")
import build_main_route as main_route
import direction_breaks
import le_common as lc
import plan_source
import plan_switches
import publish_draft as pd
from hartlib.core import paths
from hartlib.core.errors import HartlibError
from hartlib.core.files import write_atomic
from hartlib.layout import block_lengths, device_ids, devices, layer_files, wiring
from hartlib.layout import permanent_numbers as pn
from hartlib.layout.permanent_numbers import device_of
from hartlib.layout.relabel_places import relabel_map
from hartlib.layout.track_names import run_of
from map_error import MapError
from mast_rule import TAU
from plan_switches import Reach, Switch, Switches

SWITCH = re.compile(r"switch:(\d+[A-Z]?)")
LEG = re.compile(r"(\d+[A-Z]?)([A-D])")
STRAND = re.compile(r"(\w+)-(\w+)(?:#(\d+)|:(\d+)/(\d+))?")
OS = re.compile(r"os:(\d+[A-Z]?)(?::A-(\w+)|:([A-D]))?")
HOME_MAST = re.compile(r"mast:(\d+[A-Z]?)(?::A-(\w+))?:([A-D]):(?:east|west)")
BLOCK_MAST = re.compile(r"mast:(.+):(?:east|west)")


class NumberError(HartlibError, ValueError):
    """A device whose number cannot be given, or one the owner must answer for."""


class Device(NamedTuple):
    layer: str
    role: str
    id: str


class Answers(NamedTuple):
    same: Mapping[str, str] = {}  # {number: the element or device ID that is it}
    retire: Collection[str] = ()


class Outcome(NamedTuple):
    numbers: dict[str, pn.Numbered]
    pieces: dict[str, dict[str, str]]


class Register:
    """The numbers as they are carried to a plan, one kind of device at a time."""

    def __init__(
        self, numbers: Mapping[str, pn.Numbered], held: Collection[str], answers: Answers, version: str
    ) -> None:
        self.numbers = dict(numbers)
        self.held, self.answers, self.version = held, answers, version

    def settle(
        self,
        kind: str,
        now: Mapping[str, tuple[str, str]],
        found: Mapping[str, str],
        looks_like: Mapping[str, tuple[str, str]],
    ) -> dict[str, str]:
        """{key: number} of the plan's devices of one kind. `now`: {key: (parts, device ID)}; `found`: {key: number}
        of the recognised ones; `looks_like`: {number not found: (key, how it differs)}."""
        live = {n for n, row in self.numbers.items() if row.kind == kind and not row.retired}
        said = {key: n for n, key in self.answers.same.items() if n in live and key in now}
        found = {k: n for k, n in found.items() if n not in said.values()} | said
        questions = []
        for number in sorted(live - set(found.values())):
            row = self.numbers[number]
            if (row.held or device_of(row.id) in self.held) and number not in self.answers.retire:
                key, how = looks_like.get(number, ("", ""))
                hint = f"{now[key][1]} ({key}) looks like it, {how}: --same {number}={key}, or " if key else ""
                questions.append(
                    f"{number} ({row.id}) is not recognised in plan {self.version}. {hint}--retire {number}"
                )
            self.numbers[number] = row._replace(retired=self.version)
        if questions:
            raise NumberError("wired or owner-set devices to settle:\n  " + "\n  ".join(questions))
        out = dict(found)
        serial = max((int(n[1:]) for n in self.numbers), default=0)
        for key in now:
            if key not in out:
                serial += 1
                out[key] = f"N{serial:04d}"
            last_id = self.numbers[out[key]].id if out[key] in self.numbers else now[key][1]
            held = "yes" if device_of(last_id) in self.held else ""
            self.numbers[out[key]] = pn.Numbered(out[key], kind, *now[key], held, "")
        return out

    def by_parts(self, kind: str, parts: Mapping[str, str]) -> dict[str, str]:
        """settle() for a kind known by its parts. `parts`: {device ID: parts}."""
        ids = {p: i for i, p in parts.items()}
        if twice := sorted(i for i, p in parts.items() if ids[p] != i):
            raise NumberError(f"{kind}: {', '.join(twice)} have the parts of another device")
        live = [r for r in self.numbers.values() if r.kind == kind and not r.retired]
        found = {ids[r.parts]: r.number for r in live if r.parts in ids}
        left = [i for i in parts if i not in found]
        looks_like = {}
        for r in live:
            shared = {i: len(set(parts[i].split()) & set(r.parts.split())) for i in left}
            if r.number not in found.values() and any(shared.values()):
                looks_like[r.number] = (max(left, key=shared.__getitem__), "with some of the same track")
        return self.settle(kind, {i: (p, i) for i, p in parts.items()}, found, looks_like)


class Plan:
    """The switches of a plan by their switch numbers, to read a device ID's ends (hartlib.layout.device_ids)."""

    def __init__(self, switches: Switches, labels: Mapping[str, str]) -> None:
        self.switches, self.labels = switches, labels
        self.numbers: dict[str, str] = {}

    def reaches(self, end: str, reach: Reach) -> bool:
        if leg := LEG.fullmatch(end):
            return (self.labels.get(reach.to), reach.leg) == leg.groups()
        return bool(reach.to) == (end == "helix")

    def switch(self, label: str, port: str = "", end: str = "") -> str:
        """The element of the switch `label`; `port` and `end`: the one of its halves whose leg reaches that end."""
        hits = [
            e
            for e, s in self.switches.items()
            if self.labels.get(e) == label and (not port or port in s.legs and self.reaches(end, s.legs[port]))
        ]
        if len(hits) != 1:
            raise NumberError(
                f"{len(hits)} plan switches are {label}{f' with {port} to {end}' if port else ''}, not one"
            )
        return hits[0]

    def switch_ids(self) -> dict[str, str]:
        """{element: device ID}: switch:31, and for a crossover's half the tail its OS block has, switch:7:A-13C."""
        shared = Counter(self.labels.values())
        out = {}
        for e, s in self.switches.items():
            label = self.labels.get(e, "")
            tail = ""
            if shared[label] > 1:
                to = s.legs["A"]
                tail = f":A-{self.labels[to.to]}{to.leg}" if to.to in self.labels else ":A-helix" if to.to else ":A-end"
            out[e] = f"switch:{label}{tail}" if label else ""
        return out

    def leg(self, element: str, port: str) -> str:
        return f"{self.numbers[element]}.{port}"

    def bounds(self, strand: str, pieces: Mapping[str, int]) -> set[str]:
        """What a block's strand lies between: switch legs, "end", "helix", and a cut in the track between two blocks
        as the leg with the lower number and the cut's place counted from it (N0012.C+1)."""
        m, near = strand_ends(strand)
        element = self.switch(near[1], near[2], m[2])
        a, far = self.leg(element, near[2]), self.switches[element].legs[near[2]]
        b = self.leg(far.to, far.leg) if LEG.fullmatch(m[2]) else m[2]
        k, count = int(m[3] or m[4] or 1), int(m[5] or pieces[f"{m[1]}-{m[2]}"] or 1)
        forward = not b.startswith("N") or a < b

        def cut(j: int) -> str:
            return f"{a if forward else b}+{j if forward else count - j}"

        return {a if k == 1 else cut(k - 1), b if k == count else cut(k)}

    def block(self, device_id: str, pieces: Mapping[str, int]) -> str:
        if os_block := OS.fullmatch(device_id):
            label, end, corner = os_block.groups()
            element = self.switch(label, "A" if end else "", end or "")
            return " ".join(self.leg(element, port) for port in corner or self.switches[element].legs)
        around: set[str] = set()
        for strand in device_id.removeprefix("block:").split("+"):
            around ^= self.bounds(strand, pieces)
        return " ".join(sorted(around))

    def mast(self, d: Device, blocks: Mapping[str, str]) -> str:
        if home := HOME_MAST.fullmatch(d.id):
            label, end, port = home.groups()
            return self.leg(self.switch(label, "A" if end else "", end or ""), port)
        block = BLOCK_MAST.fullmatch(d.id)
        if not block or block[1] not in blocks:
            raise NumberError(f"mast {d.id}: no block of that ID")
        return f"{blocks[block[1]]} {'end' if d.role == 'hidden' else '1'}"

    def elements(self) -> dict[str, str]:
        return {n: e for e, n in self.numbers.items()}

    def moved_block(self, old: Plan, device_id: str, pieces: Mapping[str, int]) -> str:
        """The ID in this plan of a block of the `old` one; "" when a switch leg it ends at is gone or leads elsewhere."""
        if os_block := OS.fullmatch(device_id):
            label, end, corner = os_block.groups()
            element = self.elements().get(old.switch(label, "A" if end else "", end or ""), "")
            now = self.switch_ids().get(element, "").replace("switch:", "os:")
            return f"{now}:{corner}" if now and corner else now
        strands = [self._moved_strand(old, s, pieces) for s in device_id.removeprefix("block:").split("+")]
        return "block:" + "+".join(sorted(strands)) if all(strands) else ""

    def _moved_strand(self, old: Plan, strand: str, pieces: Mapping[str, int]) -> str:
        m, near = strand_ends(strand)
        number, port = old.switch(near[1], near[2], m[2]), near[2]
        reach, element = old.switches[number].legs[port], self.elements().get(number, "")
        now = self.switches[element].legs.get(port) if element else None
        if not now or (self.numbers.get(now.to, ""), now.leg) != (reach.to, reach.leg):
            return ""
        a = f"{self.labels[element]}{port}"
        b = f"{self.labels[now.to]}{now.leg}" if LEG.fullmatch(m[2]) else m[2]
        run = run_of(a, b)
        k, count = int(m[3] or m[4] or 1), int(m[5] or pieces[f"{m[1]}-{m[2]}"] or 1)
        if not run.startswith(f"{a}-"):
            k = count + 1 - k
        return f"{run}#{k}" if m[3] else f"{run}:{k}/{count}" if m[4] else run

    def moved_mast(self, mast: pn.Numbered, blocks: Mapping[str, pn.Numbered], rails: Mapping[str, int]) -> str:
        """The ID in this plan of a numbered mast, "" when its switch or block is gone. A home mast faces a train that
        comes to its switch and a hidden one a train that leaves it, by the switch's sign in `rails` (switch_rails); an
        intermediate, or a mast at a switch `rails` lacks, faces as it did."""
        place, _, at = mast.parts.partition(" ")
        if at and blocks[place].retired:
            return ""
        number, _, port = next(p for p in (blocks[place].parts if at else place).split() if "." in p).partition(".")
        element = self.elements().get(number, "")
        way, rail = mast.id.rsplit(":", 1)[1], rails.get(element)
        if rail and at != "1":
            way = "east" if TAU[port] * rail == (1 if at else -1) else "west"
        if at:
            return device_ids.block_mast_id(blocks[place].id, way)
        return f"{self.switch_ids()[element].replace('switch:', 'mast:')}:{port}:{way}" if element else ""


def strand_ends(strand: str) -> tuple[re.Match[str], re.Match[str]]:
    m = STRAND.fullmatch(strand)
    near = LEG.fullmatch(m[1]) if m else None
    if not m or not near:
        raise NumberError(f"the block strand {strand!r} is not between two track ends")
    return m, near


def pieces_of(block_ids: Iterable[str]) -> Counter[str]:
    """{track: how many pieces it is cut in} of the blocks whose strands are numbered with #."""
    pieces: Counter[str] = Counter()
    for strand in (s for i in block_ids for s in i.removeprefix("block:").split("+")):
        track, _, k = strand.partition("#")
        pieces[track] = max(pieces[track], int(k or 1))
    return pieces


def switch_rails(nodes: Mapping[str, Mapping[str, Any]]) -> dict[str, int]:
    """{element: +1 or -1} of the plan's switches, the sign direction_breaks.solve gives each: its leg's side times it
    is +1 for a train that leaves by the leg eastward."""
    at = {(*node["xy"], node["z"]): element for element, node in nodes.items()}
    rails = {}
    for sheet, graph in (("lower", main_route.LOWER_LEVEL_GRAPH), ("main_upper", main_route.GRAPH)):
        g, node_ref = main_route.prepared({}, sheet, graph)
        opts = layer_files.merged(pd.DATA, main=False)[sheet] | {"main_route": None}
        if sheet == "main_upper":
            opts["main_route"] = main_route.route(main_route.Plan(g, node_ref), main_route.read_lines(sheet))
        for n, rail in direction_breaks.solve(sheet, g, opts, direction_breaks.read(sheet)).items():
            node = g["nodes"][n]
            if element := at.get((*node["xy"], node["z"])):
                rails[element] = rail
    return rails


def _switch(row: Mapping[str, str]) -> Switch:
    legs = {}
    for leg in pn.LEGS:
        if row[f"{leg}_cm"]:
            to, _, far = row[f"{leg}_to"].partition(".")
            legs[leg.upper()] = Reach(to if far else "", far, float(row[f"{leg}_cm"]))
    x, y, z = (float(row[c]) for c in "xyz")
    return Switch(row["guid"], row["element"], row["kind"], row["hand"], x, y, z, legs)


def _piece_row(number: str, s: Switch, numbers: Mapping[str, str]) -> dict[str, str]:
    row = dict.fromkeys(pn.PIECE_COLUMNS, "")
    row |= dict(number=number, guid=s.guid, element=s.element, kind=s.kind, hand=s.hand)
    row |= {"x": str(s.x), "y": str(s.y), "z": str(s.z)}
    for leg, r in s.legs.items():
        row[f"{leg.lower()}_to"] = f"{numbers[r.to]}.{r.leg}" if r.to else "end"
        row[f"{leg.lower()}_cm"] = str(r.cm)
    return row


def carry(
    before: Outcome,
    switches: Switches,
    labels: Mapping[str, str],
    listed: Iterable[Device] | None,
    held: Collection[str],
    version: str,
    answers: Answers = Answers(),
    rails: Mapping[str, int] = {},
) -> Outcome:
    """The numbers `before`, carried to a plan's `switches`, whose switch numbers are `labels` ({element: number}), and
    its `listed` devices; with None, the numbered blocks and masts as this plan has them, turned by `rails`
    (switch_rails). `held`: the last IDs that are wired or in the owner's file (device_of)."""
    register, plan = Register(before.numbers, held, answers, version), Plan(switches, labels)
    old = {n: _switch(row) for n, row in before.pieces.items()}
    m = plan_switches.match(old, switches)
    looks_like = {n: (e, f"moved {plan_switches.apart(old[n], switches[e]):.0f} cm") for n, e in m.looks_like.items()}
    ids = plan.switch_ids()
    plan.numbers = register.settle("switch", {e: ("", ids[e]) for e in switches}, m.found, looks_like)
    halves = defaultdict(list)
    for e in switches:
        halves[device_of(ids[e])].append(plan.numbers[e])
    register.by_parts("crossover", {i: " ".join(sorted(ns)) for i, ns in halves.items() if i and len(ns) > 1})
    live = [r for r in before.numbers.values() if not r.retired]
    if listed is None:
        last = Plan(old, {n: SWITCH.match(before.numbers[n].id)[1] for n in old if before.numbers[n].id})
        last_ids = [r.id for r in live if r.kind == "block"]
        now_ids = [plan.moved_block(last, i, pieces_of(last_ids)) for i in last_ids]
        block_ids = [i for i in (*now_ids, *answers.same.values()) if i.startswith(("block:", "os:"))]
    else:
        listed = list(listed)
        block_ids = [d.id for d in listed if d.layer == "block"]
    pieces = pieces_of(block_ids)
    blocks = register.by_parts("block", {i: plan.block(i, pieces) for i in block_ids})
    if listed is None:
        moved = {plan.moved_mast(r, register.numbers, rails): r.parts for r in live if r.kind == "mast"}
        masts = {i: parts for i, parts in moved.items() if i}
    else:
        masts = {d.id: plan.mast(d, blocks) for d in listed if d.layer == "mast"}
    register.by_parts("mast", masts)
    return Outcome(
        register.numbers, {plan.numbers[e]: _piece_row(plan.numbers[e], s, plan.numbers) for e, s in switches.items()}
    )


def plan_labels(nodes: Mapping[str, Mapping[str, object]]) -> dict[str, str]:
    """{element: switch number} from the `relabel` places of plan_overrides.json, on a plan read whole."""
    element = {str(node["label"]): e for e, node in nodes.items()}
    return {
        element[label]: number
        for sheet in layer_files.sheets("plan_overrides")
        for label, number in relabel_map(layer_files.read("plan_overrides", sheet), nodes).items()
    }


def held_devices() -> set[str]:
    wired = {w.row_id for w in wiring.read(levels=()) if w.status == "wired"}
    return {device_of(i) for i in wired | {i for _level, i in devices.field_index()}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if a file is stale")
    ap.add_argument("--same", action="append", default=[], metavar="NUMBER=PIECE", help="the piece or device it is now")
    ap.add_argument("--retire", action="append", default=[], metavar="NUMBER", help="the device is gone")
    ap.add_argument("--new-devices", action="store_true", help="number what the built device list has new")
    args = ap.parse_args(argv)
    if not plan_source.PLAN.exists():
        print(f"no plan file {plan_source.PLAN} (set ANYRAIL_PLAN): the permanent numbers are left as they are")
        return 0
    answers = Answers(dict(s.split("=", 1) for s in args.same), args.retire)
    stale: list[Path] = []
    try:
        switches, nodes = plan_switches.read(plan_source.PLAN)
        version, labels = plan_source.plan_version(plan_source.PLAN), plan_labels(nodes)
        # why: the main route that gives the directions is read through the numbers, so they are written before it
        for turn in (False,) if args.new_devices else (False, True):
            generated = devices.generated_rows()
            listed = [Device(r["layer"], r["role"], r["id"]) for r in generated] if args.new_devices else None
            rails = switch_rails(nodes) if turn else {}
            before = Outcome(pn.read(), pn.read_pieces())
            after = carry(before, switches, labels, listed, held_devices(), version, answers, rails)
            texts = {pn.NUMBERS: pn.text(after.numbers), pn.PIECES: pn.pieces_text(after.pieces)}
            if not args.new_devices:
                rows = moved_rows(generated, before.numbers, after.numbers)
                texts[devices.Files.here().master] = devices.master_text(rows)
                for path in (block_lengths.PLAN, block_lengths.MEASURED):
                    texts[path] = moved_lengths(path, before.numbers, after.numbers)
            stale += write_stale(texts, args.check)
            if args.check and stale:
                return 1
    except (HartlibError, lc.BuildError, main_route.RouteError, MapError) as exc:
        print(f"build_permanent_numbers.py: {exc}", file=sys.stderr)
        return 2
    if not stale:
        print("permanent numbers are current")
    return 0


def moved_rows(
    rows: Iterable[Mapping[str, str]], before: Mapping[str, pn.Numbered], after: Mapping[str, pn.Numbered]
) -> list[Mapping[str, str]]:
    """The last build's device rows with the IDs `after` gives their numbers, less those of a number now retired."""
    numbers = {r.id: n for n, r in before.items() if not r.retired}
    out = []
    for r in rows:
        number, position = pn.number_of(r["id"], numbers)
        if not number:
            out.append(r)
        elif not after[number].retired:
            role = "lcc_alias" if r["id"].startswith("dcc:") else r["role"]  # why: the role may be an owner's cell
            out.append({**r, "id": pn.device_id(after[number], r["layer"], role, position)})
    return out


def moved_lengths(path: Path, before: Mapping[str, pn.Numbered], after: Mapping[str, pn.Numbered]) -> str:
    """A block length file's text with the IDs `after` gives its blocks, less the rows of those now retired."""
    now = {r.id: after[n] for n, r in before.items() if not r.retired}
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        kept = (r for r in reader if r["id"] not in now or not now[r["id"]].retired)
        rows = [{**r, "id": now[r["id"]].id if r["id"] in now else r["id"]} for r in kept]
    return pn.csv_text(reader.fieldnames or (), rows)


def write_stale(texts: Mapping[Path, str], check: bool) -> list[Path]:
    stale = [p for p, text in texts.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    for path in stale:
        print(f"{paths.rel(path)} {'is stale' if check else 'written'}")
        if not check:
            write_atomic(path, texts[path])
    return stale


if __name__ == "__main__":
    sys.exit(main())
