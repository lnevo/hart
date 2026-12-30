#!/usr/bin/env hart-python
"""Write speedmatch/routes.json from route_blocks.csv, the name store, switches.csv and tables.xml.

    python3 jmri/layouts/hart/scripts/speedmatch/build_routes.py          # rewrite routes.json
    python3 jmri/layouts/hart/scripts/speedmatch/build_routes.py --check  # exit 1 if it is stale

route_blocks.csv (route_blocks.columns.csv describes it) gives each route's blocks in running order, each by its
permanent number, read as its lower level device ID. Each block's name is the name store's
(hartlib.layout.devices.user_names, the owner's name in devices_field.csv else the generated one), and its sensor the
<occupancysensor> tables.xml gives that name. A switch's step on the route, the leg the route leaves by and the position
it needs, follows from the blocks either side and the switch's legs in switches.csv. analyze.py reads routes.json with
the standard library only, because the Pi's speed-match live publisher has neither hartlib nor tables.xml.

After a block or sensor rename (devices_field.csv or PanelPro, then make tables-pull), --check
fails here: rebuild, and convert speed-match logs recorded before the rename, as
rename_extension_tracks.py did for the 2026-11-13 extension tracks. A block the device master no
longer has (a new export dropped it) stops: give the block's new number in route_blocks.csv.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths as core_paths  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402
from hartlib.layout import devices, fact_rows, levels, paths, permanent_numbers, railroad_facts, tables  # noqa: E402
from hartlib.layout.switch_rows import SwitchRow  # noqa: E402

ROUTES_CSV = HERE / "route_blocks.csv"
OUT = HERE / "routes.json"
COLUMNS = ("route", "block", "mark", "fit")
GUARD_ONLY = "guard_only"  # the rows of the blocks on no route
FITS = ("", "pinned", "located")
STEP_KEYS = ("switch", "leave", "set", "sensor", "fit")
LEVEL = levels.LOWER_TEXT  # the speed-match routes run on the lower level


class BuildError(ValueError):
    pass


class RouteBlock(NamedTuple):
    """A block of a route: its device ID, and its mark and fit as route_blocks.csv gives them."""

    id: str
    mark: str = ""
    fit: str = ""


Routes = Mapping[str, list[RouteBlock]]
Names = Mapping[tuple[str, str], str]


def read_routes(path: Path = ROUTES_CSV) -> dict[str, list[RouteBlock]]:
    """{route: its blocks in running order}, the blocks on no route under GUARD_ONLY."""
    out: dict[str, list[RouteBlock]] = {}
    try:
        for _line, r in permanent_numbers.filled_rows(path, fact_rows.read_rows(path, COLUMNS)):
            out.setdefault(r["route"], []).append(RouteBlock(r["block"], r["mark"], r["fit"]))
    except FactsError as e:
        raise BuildError(str(e)) from e
    return out


def marked(route: str, blocks: list[RouteBlock], mark: str) -> int:
    """The place on the route of its one block with this mark."""
    at = [i for i, b in enumerate(blocks) if b.mark == mark]
    if len(at) != 1:
        raise BuildError(f"{route} has {len(at)} blocks marked {mark} in route_blocks.csv; a route has one")
    return at[0]


def block_sensors(root) -> dict[str, str]:
    """Block user name -> its occupancy sensor user name (the full <block>)."""
    out = {}
    for b in tables.blocks(root):
        name, sensor = tables.user_name(b), tables.text(b, "occupancysensor")
        if name and sensor:
            out[name] = sensor
    return out


def step(route: str, before: str, block: RouteBlock, after: str, row: SwitchRow, sensor: str) -> dict[str, Any]:
    """The route's step over one switch: its number, the plan leg it leaves by, the position it needs, its OS sensor
    and its fit. The route has the switch's points on one side and one of its legs on the other."""
    legs = {row.closed_id: "closed", row.thrown_id: "thrown"}
    if (before in legs) == (after in legs):
        raise BuildError(
            f"{route}: the blocks either side of {block.id} ({before}, {after}) are not one leg and the points of "
            f"Switch {row.switch} in switches.csv"
        )
    position = legs[after if after in legs else before]
    leave = "points" if before in legs else "straight" if position == "closed" else "diverging"
    return dict(zip(STEP_KEYS, (row.switch, leave, position, sensor, block.fit)))


def route_steps(
    route: str, blocks: list[RouteBlock], switches: Mapping[str, SwitchRow], sensors: Mapping[str, str]
) -> list[dict[str, Any]]:
    """The route's switches in running order from its start mark. `switches`: OS block ID -> its row; `sensors`: block
    ID -> sensor. Stops on a fit that is not a known one or not on a switch, a switch the route needs both ways, and
    located switches without a pinned one before and after them."""
    first = marked(route, blocks, "start")
    ring = blocks[first:] + blocks[:first]
    out: list[dict[str, Any]] = []
    for i, b in enumerate(ring):
        if b.fit not in FITS or (b.fit and b.id not in switches):
            raise BuildError(f"{route}: {b.id} has fit {b.fit!r}; a switch's OS block has pinned, located or none")
        if b.id in switches:
            after = ring[(i + 1) % len(ring)].id
            out.append(step(route, ring[i - 1].id, b, after, switches[b.id], sensors[b.id]))
    needs: dict[int, str] = {}
    for s in out:
        if needs.setdefault(s["switch"], s["set"]) != s["set"]:
            raise BuildError(f"{route} needs Switch {s['switch']} both closed and thrown")
    located = [i for i, s in enumerate(out) if s["fit"] == "located"]
    if ring[0].fit != "pinned" or (located and not any(s["fit"] == "pinned" for s in out[located[-1] :])):
        raise BuildError(f"{route}: its start switch is pinned, and so is a switch after its located ones")
    return out


def lower_switches() -> dict[str, SwitchRow]:
    """OS block ID -> its row of switches.csv."""
    rows = railroad_facts.read_switch_rows(railroad_facts.Sources.under().switches)
    return {r.os_id: r for r in rows if r.by_os}


def build(
    root, listed: Routes, names: Names | None = None, switches: Mapping[str, SwitchRow] | None = None
) -> dict[str, Any]:
    """routes.json's data: each route's [sensor, block name] pairs, its block IDs, its mid block's sensor and its
    steps, and the sensors of the blocks on no route. `listed` is read_routes(); `names` is {(level, id): user name}
    (default the name store's, hartlib.layout.devices.user_names), `switches` lower_switches(). Stops on an ID the device
    master does not have and on a block with no occupancy sensor in tables.xml (`root`)."""
    names = devices.user_names() if names is None else names
    switches = lower_switches() if switches is None else switches
    ids = {b.id for blocks in listed.values() for b in blocks}
    gone = sorted(i for i in ids if (LEVEL, i) not in names)
    if gone:
        raise BuildError(
            "speed-match route block(s) the device master does not have on the lower level: %s (a new "
            "export dropped them: give each block's new number in route_blocks.csv)" % ", ".join(gone)
        )
    by_name = block_sensors(root)
    missing = sorted(names[(LEVEL, i)] for i in ids if names[(LEVEL, i)] not in by_name)
    if missing:
        raise BuildError(
            "speed-match route block(s) with no occupancy sensor in %s: %s"
            % (core_paths.rel(paths.TABLES_XML), ", ".join(missing))
        )
    name = {i: names[(LEVEL, i)] for i in ids}
    sensors = {i: by_name[name[i]] for i in ids}
    routes = {r: blocks for r, blocks in listed.items() if r != GUARD_ONLY}
    return {
        "_comment": "Generated by build_routes.py from route_blocks.csv, the name store, switches.csv and tables.xml; "
        "do not edit. Each route is [block sensor, block] in running order; ids are the blocks' IDs; steps are its "
        "switches from its start; guard_only are the sensors on no route that a runner listens to only as guards.",
        "routes": {r: [[sensors[b.id], name[b.id]] for b in blocks] for r, blocks in routes.items()},
        "ids": {r: [b.id for b in blocks] for r, blocks in routes.items()},
        "mid": {r: sensors[blocks[marked(r, blocks, "mid")].id] for r, blocks in routes.items()},
        "steps": {r: route_steps(r, blocks, switches, sensors) for r, blocks in routes.items()},
        GUARD_ONLY: [sensors[b.id] for b in listed.get(GUARD_ONLY, [])],
    }


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _lists(by_route: Mapping[str, Iterable[object]]) -> str:
    return ",\n".join(
        f"  {_dump(r)}: [\n" + ",\n".join(f"   {_dump(i)}" for i in items) + "\n  ]" for r, items in by_route.items()
    )


def render(data: dict[str, Any]) -> str:
    """JSON with one [sensor, block] pair, one block ID and one step per line, so a rename is a one-line diff."""
    mid = ",\n".join(f"  {_dump(r)}: {_dump(s)}" for r, s in data["mid"].items())
    return (
        f'{{\n "_comment": {_dump(data["_comment"])},\n "routes": {{\n{_lists(data["routes"])}\n }},\n'
        f' "ids": {{\n{_lists(data["ids"])}\n }},\n "mid": {{\n{mid}\n }},\n'
        f' "steps": {{\n{_lists(data["steps"])}\n }},\n "{GUARD_ONLY}": {_dump(data[GUARD_ONLY])}\n}}\n'
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if routes.json is stale; write nothing")
    args = ap.parse_args(argv)
    try:
        text = render(build(tables.read(paths.TABLES_XML), read_routes()))
    except (BuildError, FactsError) as e:
        raise SystemExit(str(e)) from e
    current = OUT.read_text(encoding="utf-8") if OUT.is_file() else None
    if not args.check:
        paths.exit_if_overridden(Path(__file__).name)
    if args.check:
        if current != text:
            print(
                f"{core_paths.rel(OUT)} is stale; run {core_paths.rel(Path(__file__))} "
                "(and convert speed-match logs recorded before a rename)"
            )
            return 1
        print(f"{core_paths.rel(OUT)} is current")
        return 0
    if current != text:
        OUT.write_text(text, encoding="utf-8")
        print(f"wrote {core_paths.rel(OUT)}")
    else:
        print(f"{core_paths.rel(OUT)} unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
