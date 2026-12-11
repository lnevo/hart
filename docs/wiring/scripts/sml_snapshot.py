#!/usr/bin/env hart-python
"""The stored snapshot of JMRI's resolved Signal Mast Logic: jmri/layouts/hart/data/schematic/sml_resolved.json.

  python3 docs/wiring/scripts/sml_snapshot.py extract RUN_DIR   write the snapshot from a signal twin run folder
  python3 docs/wiring/scripts/sml_snapshot.py --check           exit 1 when the snapshot's masts are not masts.csv's

The signal twin (make twin, wiring/pipelines/signal-twin.md) leaves in its run folder the pairs as JMRI resolved
them (jmri/settings/twin.jmri/sml_dump.json) and each pair's clear-case aspect (scenarios.json). The extractor keeps,
per pair: the source and destination masts, each turnout with the position the pair needs (N closed, R thrown), the
layout blocks in path order with the occupancy sensor's user name (the twin's IS:TWIN:<system name> read back
through the device master), and the aspect the source showed in the clear case (null when the twin has none). A pair
whose source or destination is not in masts.csv now is dropped and named under "dropped". The snapshot lists the
masts both masts.csv and the run hold (the run's twin/tables.xml), so --check sees a mast added, removed or
renamed since; the page builder (lcos_head_rules.py) reads only this file, never a twin run (owner ruling 7, archive/history/wiki/projects/lcos-mast-sheets.md).
No extraction time is written: the same run gives the same bytes.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal
from collections.abc import Iterable, Mapping

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices, level_masts  # noqa: E402
from hartlib.core import paths  # noqa: E402

OUT = level_masts.SML_SNAPSHOT
DUMP = Path("jmri/settings/twin.jmri/sml_dump.json")  # inside a twin run folder
SCENARIOS = Path("scenarios.json")
TWIN_TABLES = Path("twin/tables.xml")  # the tables the twin loaded (twin_tables.py)
TWIN_PREFIX = re.compile(r"^I[STLR]:TWIN:")  # twin_tables.py: I<type>:TWIN:<old system name>
RUN_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")
NEED = {2: "N", 4: "R"}  # JMRI turnout states: 2 closed, 4 thrown
REFRESH = "run make twin, then python3 docs/wiring/scripts/sml_snapshot.py extract <run folder>"


class SnapshotError(ValueError):
    """A twin run folder or a snapshot that cannot be read; the message names the file and what is wrong."""


@dataclass(frozen=True)
class Turnout:
    name: str
    need: Literal["N", "R"]


@dataclass(frozen=True)
class Block:
    name: str  # JMRI's layout block
    sensor: str  # its occupancy sensor's user name (BS ...), or the system name when the master has none


@dataclass(frozen=True)
class Pair:
    source: str
    dest: str
    enabled: bool
    turnouts: tuple[Turnout, ...]
    blocks: tuple[Block, ...]
    clear_aspect: str | None


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SnapshotError(f"{path}: cannot read it ({exc.strerror})") from exc
    except json.JSONDecodeError as exc:
        raise SnapshotError(f"{path}: not JSON ({exc})") from exc


def sensor_names(rows: Iterable[devices.MasterRow] | None = None) -> dict[str, str]:
    """{system name: user name} of every occupancy sensor in the device master (its system and JMRI names)."""
    out: dict[str, str] = {}
    for r in devices.load() if rows is None else rows:
        if r.layer == "occupancy" and r.user_name:
            for name in (r.system_name, r.jmri_name):
                if name:
                    out.setdefault(name, r.user_name)
    return out


def clear_aspects(scenarios: Mapping[str, Any]) -> dict[tuple[str, str], str]:
    """{(source, dest): aspect} of each clear case that passed."""
    out: dict[tuple[str, str], str] = {}
    for r in scenarios.get("results", []):
        if r.get("kind") == "clear" and r.get("status") == "pass" and r.get("aspect") and " -> " in r.get("pair", ""):
            source, dest = r["pair"].split(" -> ", 1)
            out[(source, dest)] = r["aspect"]
    return out


def pairs_of(
    dump: list[Mapping[str, Any]], aspects: Mapping[tuple[str, str], str], names: Mapping[str, str], masts: set[str]
) -> tuple[list[Pair], list[str], list[str]]:
    """(the pairs whose masts are both in `masts`, sorted; "source -> dest" of each dropped pair; each sensor system
    name the device master does not hold). SnapshotError on a turnout state that is neither closed nor thrown, or a
    block with no occupancy sensor (blocks are told apart by their sensors downstream)."""
    kept, dropped, unnamed = [], [], set()
    for p in dump:
        label = f"{p['source']} -> {p['dest']}"
        if p["source"] not in masts or p["dest"] not in masts:
            dropped.append(label)
            continue
        turnouts = []
        for t in p.get("turnouts", []):
            if "error" in t or "state" not in t:  # the dumper's getter failed for it
                raise SnapshotError(f"{label}: turnout {t.get('name', '?')}: {t.get('error', 'no state')}")
            if t["state"] not in NEED:
                raise SnapshotError(f"{label}: {t['name']} needs state {t['state']}, neither closed (2) nor thrown (4)")
            turnouts.append(Turnout(t["name"], NEED[t["state"]]))  # type: ignore[arg-type]
        blocks = []
        for b in p.get("blocks", []):
            if "name" not in b:
                raise SnapshotError(f"{label}: a block: {b.get('error', 'no name')}")
            system = TWIN_PREFIX.sub("", b.get("sensor") or "")
            if not system:
                raise SnapshotError(f"{label}: block {b['name']} has no occupancy sensor in the twin's dump")
            if system not in names:
                unnamed.add(system)
            blocks.append(Block(b["name"], names.get(system, system)))
        kept.append(
            Pair(
                p["source"],
                p["dest"],
                bool(p.get("enabled", True)),
                tuple(turnouts),
                tuple(blocks),
                aspects.get((p["source"], p["dest"])),
            )
        )
    kept.sort(key=lambda q: (q.source, q.dest))
    return kept, sorted(dropped), sorted(unnamed)


def shared_sensors(pairs: Iterable[Pair]) -> dict[str, list[str]]:
    """{sensor: [layout blocks]} of each sensor more than one layout block reports through."""
    seen: dict[str, set[str]] = {}
    for p in pairs:
        for b in p.blocks:
            seen.setdefault(b.sensor, set()).add(b.name)
    return {s: sorted(names) for s, names in sorted(seen.items()) if len(names) > 1}


def run_masts(run: Path, dump: list[Mapping[str, Any]]) -> set[str]:
    """The masts twin run folder `run` covered: every mast user name in the tables the twin loaded, or, without that
    file, each source and destination in the dump (which misses a mast with no pairs)."""
    tables = run / TWIN_TABLES
    if not tables.is_file():
        return {p[k] for p in dump for k in ("source", "dest")}
    try:
        root = ET.parse(tables).getroot()
    except (OSError, ET.ParseError) as exc:
        raise SnapshotError(f"{tables}: cannot read it ({exc})") from exc
    return {n for group in root.findall("signalmasts") for m in group if (n := m.findtext("userName"))}


def snapshot(run: Path, masts: Iterable[str], names: Mapping[str, str]) -> dict[str, Any]:
    """The snapshot of twin run folder `run` against the mast names `masts`."""
    dump = _read_json(run / DUMP)
    if not isinstance(dump, list):
        raise SnapshotError(f"{run / DUMP}: not a list of pairs")
    scen_path = run / SCENARIOS
    scen = _read_json(scen_path) if scen_path.is_file() else {}
    current = set(masts)
    pairs, dropped, unnamed = pairs_of(dump, clear_aspects(scen), names, current)
    covered = current & run_masts(run, dump)  # a mast added to masts.csv after the run stays out: --check sees it
    date = RUN_DATE.search(run.name)
    return {
        "about": "JMRI's resolved Signal Mast Logic from a signal twin run; written by docs/wiring/scripts/sml_snapshot.py. "
        "Turnout need: N closed, R thrown. Blocks in path order, each with its sensor's user name. "
        "clear_aspect: the source's aspect in the twin's clear case (null: none).",
        "run": {
            "folder": run.name,
            "date": date.group(1) if date else None,
            "clear_cases": "scenarios.json" if scen else None,
        },
        "masts": sorted(covered),
        "dropped": dropped,
        "unnamed_sensors": unnamed,
        "shared_sensors": shared_sensors(pairs),
        "pairs": [_pair_json(p) for p in pairs],
    }


def _pair_json(p: Pair) -> dict[str, Any]:
    out = asdict(p)
    if p.enabled:
        del out["enabled"]  # compact: only a disabled pair says so
    return out


def text(snap: Mapping[str, Any]) -> str:
    """The file's text: one pair a line, so a rerun's diff shows the pairs that changed."""
    head = {k: v for k, v in snap.items() if k != "pairs"}
    body = json.dumps(head, indent=1, ensure_ascii=False)[:-2]
    lines = [json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in snap["pairs"]]
    return body + ',\n "pairs": [\n  ' + ",\n  ".join(lines) + "\n ]\n}\n"


def load(path: Path = OUT) -> dict[str, Any]:
    snap = _read_json(path)
    if not isinstance(snap, dict) or not isinstance(snap.get("pairs"), list) or "masts" not in snap:
        raise SnapshotError(f"{path}: no pairs or masts list; {REFRESH}")
    return snap


def pairs(snap: Mapping[str, Any]) -> list[Pair]:
    """The snapshot's pairs as records."""
    return [
        Pair(
            p["source"],
            p["dest"],
            p.get("enabled", True),
            tuple(Turnout(t["name"], t["need"]) for t in p["turnouts"]),
            tuple(Block(b["name"], b["sensor"]) for b in p["blocks"]),
            p.get("clear_aspect"),
        )
        for p in snap["pairs"]
    ]


def stale(snap: Mapping[str, Any], masts: Iterable[str]) -> list[str]:
    """What makes the snapshot stale against the mast names `masts`: each mast added or removed since (a rename is
    both), and a pair naming a mast masts.csv no longer has. Empty when it is current."""
    now, then = set(masts), set(snap.get("masts", []))
    out = [f"{m} is in masts.csv, not in the snapshot" for m in sorted(now - then)]
    out += [f"{m} is in the snapshot, no longer in masts.csv" for m in sorted(then - now)]
    out += [
        f"pair {p['source']} -> {p['dest']} names a mast masts.csv no longer has"
        for p in snap.get("pairs", [])
        if (p["source"] not in now or p["dest"] not in now) and p["source"] in then and p["dest"] in then
    ]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd")
    ex = sub.add_parser("extract", help="write the snapshot from a signal twin run folder")
    ex.add_argument("run", type=Path, help="the run folder, .cache/hart/twin/<date-time>")
    ap.add_argument("--check", action="store_true", help="exit 1 when the snapshot no longer matches masts.csv")
    ap.add_argument("--out", type=Path, default=OUT, help=argparse.SUPPRESS)
    ap.add_argument("--masts", type=Path, default=level_masts.PATH, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    me = Path(__file__).name
    try:
        masts = level_masts.names(args.masts)
        if args.check:
            found = stale(load(args.out), masts)
            for line in found:
                print(f"{paths.rel(args.out)}: {line}")
            if found:
                print(f"{me}: the snapshot is stale; {REFRESH}", file=sys.stderr)
            return 1 if found else 0
        if args.cmd != "extract":
            ap.error("give extract RUN_DIR or --check")
        snap = snapshot(args.run, masts, sensor_names())
    except (SnapshotError, ValueError, OSError) as exc:
        print(f"{me}: {exc}", file=sys.stderr)
        return 1
    args.out.write_text(text(snap), encoding="utf-8")
    print(
        f"wrote {paths.rel(args.out)}: {len(snap['pairs'])} pairs from run {snap['run']['folder']}"
        + (f", {len(snap['dropped'])} dropped (masts no longer in masts.csv)" if snap["dropped"] else "")
    )
    for s in snap["unnamed_sensors"]:
        print(f"{me}: warning: sensor {s} is in no device master row; kept by its system name", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
