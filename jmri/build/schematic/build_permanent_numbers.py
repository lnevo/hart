#!/usr/bin/env hart-python
"""Give every switch, mast and block its permanent number, and carry the numbers to a new AnyRail plan (ADR-033,
amendment of 2026-12-29).

    python3 jmri/build/schematic/build_permanent_numbers.py                       # write both files
    python3 jmri/build/schematic/build_permanent_numbers.py --check               # exit 1 if one is stale
    python3 jmri/build/schematic/build_permanent_numbers.py --same N0012=30400    # N0012 is the plan's piece 30400
    python3 jmri/build/schematic/build_permanent_numbers.py --retire N0012        # N0012 is gone

Writes permanent_numbers.csv and switch_pieces.csv (hartlib.layout.permanent_numbers). A switch is recognised by
plan_switches.match. The rest follow from the switches: a crossover is its halves, a block the switch legs and track
ends round it, a home mast its switch and leg, an intermediate mast its block, a hidden mast its block's track end.
A number that is not recognised is retired, unless its device is, or was at the last build, wired or in the owner's
file: then nothing is written and each such number is listed with what looks most like it."""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("jmri/build/schematic")
import le_common as lc
import plan_source
import plan_switches
from hartlib.core import paths
from hartlib.core.errors import HartlibError
from hartlib.core.files import write_atomic
from hartlib.layout import devices, layer_files, wiring
from hartlib.layout import permanent_numbers as pn
from hartlib.layout.relabel_places import relabel_map
from plan_switches import Reach, Switch, Switches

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


def device_of(device_id: str) -> str:
    """The switch, block or mast an ID belongs to: a feedback's or alias's switch, a detector's block, a head's mast."""
    plain = re.sub(r"^(?:fb|dcc|switch):(\d+).*", r"switch:\1", device_id.removeprefix("det:"))
    return re.sub(r":(?:top|bottom|single)$", "", plain) if plain.startswith("mast:") else plain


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
            ids = {now[key][1]} | ({self.numbers[out[key]].id} if out[key] in self.numbers else set())
            held = "yes" if any(device_of(i) in self.held for i in ids) else ""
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
        m = STRAND.fullmatch(strand)
        near = LEG.fullmatch(m[1]) if m else None
        if not m or not near:
            raise NumberError(f"the block strand {strand!r} is not between two track ends")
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
    listed: Iterable[Device],
    held: Collection[str],
    version: str,
    answers: Answers = Answers(),
) -> Outcome:
    """The numbers `before`, carried to a plan's `switches`, whose switch numbers are `labels` ({element: number}), and
    its `listed` devices. `held`: the IDs that are wired or in the owner's file (device_of)."""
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
    listed = list(listed)
    block_ids = [d.id for d in listed if d.layer == "block"]
    pieces: Counter[str] = Counter()
    for strand in (s for i in block_ids for s in i.removeprefix("block:").split("+")):
        track, _, k = strand.partition("#")
        pieces[track] = max(pieces[track], int(k or 1))
    blocks = register.by_parts("block", {i: plan.block(i, pieces) for i in block_ids})
    register.by_parts("mast", {d.id: plan.mast(d, blocks) for d in listed if d.layer == "mast"})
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
    args = ap.parse_args(argv)
    if not plan_source.PLAN.exists():
        print(f"no plan file {plan_source.PLAN} (set ANYRAIL_PLAN): the permanent numbers are left as they are")
        return 0
    answers = Answers(dict(s.split("=", 1) for s in args.same), args.retire)
    try:
        switches, nodes = plan_switches.read(plan_source.PLAN)
        listed = [Device(r["layer"], r["role"], r["id"]) for r in devices.generated_rows()]
        version = plan_source.plan_version(plan_source.PLAN)
        before = Outcome(pn.read(), pn.read_pieces())
        after = carry(before, switches, plan_labels(nodes), listed, held_devices(), version, answers)
    except (HartlibError, lc.BuildError) as exc:
        print(f"build_permanent_numbers.py: {exc}", file=sys.stderr)
        return 2
    texts = {pn.NUMBERS: pn.text(after.numbers), pn.PIECES: pn.pieces_text(after.pieces)}
    stale = [p for p, text in texts.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    for path in stale:
        print(f"{paths.rel(path)} {'is stale' if args.check else 'written'}")
        if not args.check:
            write_atomic(path, texts[path])
    if not stale:
        print("permanent numbers are current")
    return 1 if args.check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
