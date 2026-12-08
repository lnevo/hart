"""The main and upper device map read strictly: its columns, its rows and the rules its virtual names follow
(build_device_map.py writes it; hartlib.railroad_facts gives these names too)."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import NamedTuple

from . import level_devices
from .device_rows import DeviceRow, device_list
from .errors import FactsError
from .fact_rows import _level, master_at

NAME_LAYERS = ("turnout", "fb", "block", "occupancy", "mast", "head")
DEVICE_COLUMNS = (
    "level",
    "cp",
    "layer",
    "user_name",
    "system_name",
    "jmri_name",
    "node",
    "dcc",
    "comment",
    "trial_name",
    "notes",
    "blocks",
    "detector",
    "stop",
    "switch",
    "facing",
    "protects",
    "dir",
)
# The device maps' facts in columns of their own, so no code reads them out of the comment or
# notes, which stay as text for people (device_facts checks them):
#   blocks     occupancy rows: the blocks its detector serves, LIST separated (a throat and its yard track share one)
#   detector   occupancy rows: DETECTORS, whether the detector is in the field, planned on a node input, planned with
#              no input yet, or not planned at all
#   stop       block rows: "yes" for a Dispatcher System station (the "; stop" its JMRI comment carries)
#   switch, facing, protects   mast rows: the switch whose leg it stands at (none for an intermediate or a buffer stop
#              or anchor mast), the block it faces and the blocks it protects (LIST separated)
#   dir        mast rows: the way the mast looks, "east" or "west", set where the direction is known (mast_rule for a
#              home mast, mast_plan.intermediates for an APB one); the name's L/R or odd/even only labels it
DEVICE_FACTS = DEVICE_COLUMNS[11:]
MAST_DIRS = ("east", "west")
DETECTORS = ("wired", "planned", "not_wired", "none")
DEVICE_LAYERS = NAME_LAYERS  # the device map's layers are staging's


@dataclass
class DeviceMap:
    """The main and upper device map. `blocks`: block user name -> row; `occupancy`: block user name -> the
    occupancy row that serves it (its virtual sensor is the row's jmri_name, its planned detector the system_name)."""

    rows: list[DeviceRow] = field(default_factory=list)
    blocks: dict[str, DeviceRow] = field(default_factory=dict)
    path: Path | None = None

    def of(self, layer: str) -> list[DeviceRow]:
        return [r for r in self.rows if r.layer == layer]

    def by_user(self, layer: str) -> dict[str, DeviceRow]:
        return {r.user_name: r for r in self.of(layer)}

    @cached_property
    def occupancy(self) -> dict[str, DeviceRow]:
        """Block user name -> the occupancy row that serves it, by the row's own blocks column (read_device_map holds
        each occupancy row to the one block it is named for), so a reader finds a block's sensor row without
        building its name. Built once, from `rows` as they are then. FactsError on a block two occupancy rows
        serve, naming their lines."""
        out: dict[str, DeviceRow] = {}
        for r in self.of("occupancy"):
            for block in r.served:
                if block in out:
                    raise FactsError(
                        f"{self.path.name if self.path else 'the device map'}: occupancy "
                        f"{out[block].user_name} and {r.user_name} both serve block {block}"
                    )
                out[block] = r
        return out

    @property
    def turnouts(self) -> dict[str, DeviceRow]:
        """Switch number -> its turnout row (not the LCC alias), the number from its ID (turnout_switch), so an
        owner's name for the turnout does not move it."""
        return {
            turnout_switch(r) or r.user_name.removeprefix("Switch "): r
            for r in self.of("turnout")
            if r.role == "turnout"
        }

    @property
    def heads_by_system(self) -> dict[str, DeviceRow]:
        """Planned physical head (IH<packed>) -> its head row."""
        return {r.system_name: r for r in self.of("head")}


def _occupancy_facts(r: dict) -> list[str]:
    """Problems with an occupancy row's blocks and detector columns (device_facts)."""
    bad = []
    if not device_list(r.get("blocks", "")):
        bad.append("an occupancy row names no blocks")
    if r.get("detector") not in DETECTORS:
        bad.append(f"detector {r.get('detector')!r} is not one of {', '.join(DETECTORS)}")
    elif (r["detector"] in ("wired", "planned")) != bool(r["system_name"]):
        bad.append(
            f"a {r['detector']} detector {'needs' if r['detector'] in ('wired', 'planned') else 'has no'} "
            f"system name (it has {r['system_name']!r})"
        )
    return bad


def _mast_facts(r: dict) -> list[str]:
    """Problems with a mast row's facing, switch and dir columns (device_facts)."""
    bad = []
    if not r.get("facing"):
        bad.append("a mast row names no facing block")
    if r.get("switch") and not r["switch"].isdigit():
        bad.append(f"switch {r['switch']!r} is not a switch number")
    if r.get("dir") not in MAST_DIRS:
        bad.append(f"dir {r.get('dir')!r} is not one of {', '.join(MAST_DIRS)}")
    return bad


def device_facts(r: dict) -> list[str]:
    """Problems with a device map row's fact columns (DEVICE_FACTS): each only on its own layer; an occupancy row's
    blocks given and its detector one of DETECTORS, with a system name (the field or planned detector) exactly when it
    is wired or planned; stop "yes" or empty; a mast's facing block given, its switch a number or empty and its dir
    east or west."""
    bad, layer = [], r["layer"]
    own = {"occupancy": ("blocks", "detector"), "block": ("stop",), "mast": ("switch", "facing", "protects", "dir")}
    stray = [c for c in DEVICE_FACTS if r.get(c) and c not in own.get(layer, ())]
    if stray:
        bad.append(f"a {layer} row has {', '.join(stray)}")
    if layer == "occupancy":
        bad += _occupancy_facts(r)
    if layer == "block" and r.get("stop") not in ("", "yes"):
        bad.append(f"stop {r.get('stop')!r} is not yes or empty")
    if layer == "mast":
        bad += _mast_facts(r)
    return bad


def _check_occupancy(row: DeviceRow, where: str, block_ids: Mapping[tuple[str, str], str], level: str) -> None:
    """FactsError naming `where` on an occupancy row that is not its kind's detector: by the row's assignment, not
    its level, a field detector (swapped in by its row, ADR-028) is its wired M2S sensor; any other is a virtual
    stand-in with a planned M2S one or none. Either serves the one block it is the detector of (_detects, the block's
    ID from `block_ids`, {(level cell, block user name): id} of the block rows read so far, at `level`)."""
    if row.swapped:
        if not (row.jmri_name.startswith("M2S") and row.jmri_name == row.system_name) or row.detector != "wired":
            raise FactsError(
                f"{where}: occupancy {row.user_name} is a field detector: its jmri_name is its "
                "system_name, an M2S sensor, and its detector is wired"
            )
    elif (
        not level_devices.is_block_sensor(row.jmri_name)
        or not (row.system_name == "" or row.system_name.startswith("M2S"))
        or row.detector == "wired"
    ):
        raise FactsError(
            f"{where}: occupancy {row.user_name} has no virtual {level_devices.SENSOR_PREFIX} "
            "jmri_name, or plans a detector that is not an M2S sensor, or calls it wired"
        )
    if len(row.served) != 1 or not _detects(row, block_ids.get((level, row.served[0]))):
        raise FactsError(
            f"{where}: occupancy {row.user_name} serves {row.served}, not the one block it is the detector of"
        )


def read_device_map(path: Path) -> DeviceMap:
    """The main and upper rows of the device master at `path` (devices.device_map_lines). Stops on an unknown layer, a bad level, a (layer, user name) given twice (a turnout's LCC alias is its own
    row), a row whose fact columns do not hold (device_facts), an occupancy row whose jmri_name is not a virtual block
    sensor, whose planned detector is not M2S, or whose blocks are not the one block it is the detector of (by
    ID: det:<the block's id>, so a block the owner renamed keeps its detector); a field
    occupancy row (swapped in, ADR-028) is held instead to its wired M2S sensor. Each row carries its `id` and
    `assignment`."""
    out = DeviceMap(path=path)
    seen: dict[tuple[str, str], int] = {}
    from . import devices

    master = devices.load(path)  # device_map_lines numbers its rows by their place here, from 2
    block_ids: dict[tuple[str, str], str] = {}
    for line, r in (
        (n, {c: v.strip() for c, v in row.items()}) for n, row in devices.device_map_lines(("2", "3"), path)
    ):
        r["id"], r["assignment"] = master[line - 2].id, master[line - 2].assignment
        where = master_at(path, r["user_name"], r["level"], r["layer"])
        if r["layer"] not in DEVICE_LAYERS or not r["user_name"]:
            raise FactsError(f"{where}: layer is one of {', '.join(DEVICE_LAYERS)} and user_name is given")
        bad = device_facts(r)
        if bad:
            raise FactsError(f"{where}: {r['layer']} {r['user_name']}: " + "; ".join(bad))
        key = (r["layer"], r["user_name"])
        if key in seen:
            raise FactsError(f"{where}: two rows are both {r['layer']} {r['user_name']}")
        seen[key] = line
        cells = {k: v for k, v in r.items() if k != "level"}
        row = DeviceRow(line=line, level=_level(r["level"], where), **cells)  # str columns
        out.rows.append(row)
        if row.layer == "block":
            out.blocks[row.user_name] = row
            block_ids[(r["level"], row.user_name)] = row.id
        elif row.layer == "occupancy":
            _check_occupancy(row, where, block_ids, r["level"])
    out.occupancy  # noqa: B018  built here, so a block two rows serve stops the read
    return out


def _detects(occupancy: DeviceRow, block_id: str | None) -> bool:
    """Whether `occupancy` is the detector of the one block it serves, whose ID is `block_id`: by ID (det:<block id>,
    hartlib.device_ids) when both rows carry one, else by the name rule (level_devices.occupancy_user) for rows made
    without IDs."""
    if occupancy.id and block_id:
        return occupancy.id == f"det:{block_id}"
    return level_devices.occupancy_user(occupancy.served[0]) == occupancy.user_name


def turnout_switch(row: DeviceRow) -> str | None:
    """The switch number of a turnout row: from its ID (switch:<n>, or dcc:<n> for its LCC alias), so an owner's
    name does not move it; a row made without an ID by its user name ("Switch <n>",
    "DCC Switch <n>"). None when neither gives one."""
    m = re.fullmatch(r"(?:switch|dcc):(\d+)", row.id or "")
    if row.id:
        return m.group(1) if m else None
    m = re.fullmatch(r"(?:DCC )?Switch (\d+)", row.user_name)
    return m.group(1) if m else None


class _OwnerRows(NamedTuple):
    """The owner's rows of devices_field.csv that check_virtual_names sets apart, each by (level, id): `named`, the
    rows the owner names; `swapped`, the field devices swapped in by their row."""

    named: frozenset[tuple[int, str]]
    swapped: frozenset[tuple[int, str]]

    @staticmethod
    def _holds(r: DeviceRow, keys: frozenset[tuple[int, str]]) -> bool:
        """Whether the row, or the mast of a head row, is one of `keys`."""
        return bool(r.id) and (
            (r.level, r.id) in keys or (r.layer == "head" and (r.level, r.id.rsplit(":", 1)[0]) in keys)
        )

    def names(self, r: DeviceRow) -> bool:
        return self._holds(r, self.named)

    def swaps(self, r: DeviceRow) -> bool:
        """Whether `r` is a field device swapped in (its own assignment, or one of `swapped`): no virtual name."""
        return r.swapped or self._holds(r, self.swapped)


def _pairing_problems(rows: list[DeviceRow], blocks: list[DeviceRow], occ: list[DeviceRow]) -> list[str]:
    """Block or occupancy rows given twice (a dict or set of them would fold a second row away), and rows with no id
    among rows with ids."""
    bad = []
    for layer in ("block", "occupancy"):
        twice = sorted(n for n, k in Counter(r.user_name for r in rows if r.layer == layer).items() if k > 1)
        if twice:
            bad.append(f"{layer} rows given twice: {', '.join(twice)}")
    if any(r.id for r in blocks + occ):
        no_id = sorted(f"{r.layer} {r.user_name}" for r in blocks + occ if not r.id)
        if no_id:
            bad.append(f"rows with no id among rows with ids: {', '.join(no_id)}")
    return bad


def _detector_name_problem(b: DeviceRow, r: DeviceRow, owner: _OwnerRows) -> str | None:
    """What is wrong with the virtual name of `r`, the occupancy row of block `b`: an owner-named pair is held to
    the name's form, any other to the sensor numbered by the block."""
    if owner.names(b) or owner.names(r):
        if level_devices.is_block_sensor(r.jmri_name):
            return None
        return f"occupancy {r.user_name}: jmri_name {r.jmri_name!r} is no virtual block sensor"
    try:
        sensor = level_devices.block_sensor(b.user_name)
    except ValueError as exc:
        return f"block {b.user_name}: {exc}"
    if r.jmri_name != sensor:
        return f"occupancy {r.user_name}: jmri_name {r.jmri_name!r}, not {sensor} (from block {b.user_name})"
    return None


def _detector_problems(blocks: list[DeviceRow], occ: list[DeviceRow], owner: _OwnerRows) -> list[str]:
    """Each block's detector row, row by row: by its ID, else by the name rule."""
    bad = []
    want = {(f"det:{b.id}" if b.id else "name:" + level_devices.occupancy_user(b.user_name)): b for b in blocks}
    have = {(r.id if r.id else "name:" + r.user_name): r for r in occ}
    if set(want) != set(have):
        bad.append(
            f"blocks and occupancy rows differ: {sorted(k.removeprefix('name:') for k in set(want) ^ set(have))}"
        )
    for key, b in sorted(want.items()):
        r = have.get(key)
        if r is None or owner.swaps(r):
            continue
        problem = _detector_name_problem(b, r, owner)
        if problem:
            bad.append(problem)
    return bad


def _head_name_problem(r: DeviceRow, owner: _OwnerRows) -> str | None:
    """What is wrong with a head row's virtual name: an owner-named head (or mast) is held to the name's form, any
    other to the name its user name gives."""
    if owner.names(r):
        if level_devices.HEAD.fullmatch(r.jmri_name):
            return None
        return f"head {r.user_name}: jmri_name {r.jmri_name!r} is no virtual head name"
    try:
        want = level_devices.head_name(r.user_name)
    except ValueError as exc:
        return str(exc)
    return None if r.jmri_name == want else f"head {r.user_name}: jmri_name {r.jmri_name!r}, not {want}"


def _turnout_name_problem(r: DeviceRow) -> str | None:
    """What is wrong with a turnout row's virtual name, which comes from its switch number (turnout_switch)."""
    n = turnout_switch(r)
    if n is None or r.jmri_name != level_devices.TURNOUT_PREFIX + n:
        return f"turnout {r.user_name}: jmri_name {r.jmri_name!r}, not {level_devices.TURNOUT_PREFIX}<switch number>"
    return None


def _shared_name_problems(rows: list[DeviceRow]) -> list[str]:
    """The layers where a virtual name is empty or given twice (a turnout and its LCC alias share one)."""
    bad = []
    for layer in ("occupancy", "head", "mast", "turnout"):
        names = [r.jmri_name for r in rows if r.layer == layer and r.role != "lcc_alias"]
        if len(set(names)) != len(names) or not all(names):
            bad.append(f"{layer} rows: a virtual name is empty or given twice")
    return bad


def check_virtual_names(
    rows: Iterable[DeviceRow], owner_named: Collection[tuple[int, str]] = (), swapped: Collection[tuple[int, str]] = ()
) -> list[str]:
    """Problems with a device map's virtual names: every block has exactly one occupancy row, paired row by row (its
    detector by ID, det:<block id>; by the name rule between rows made without IDs, a test's; rows with and without
    IDs mixed are named), numbered by the block (hartlib.level_devices), every head's jmri_name comes from its user
    name, every turnout's from its switch number (turnout_switch: its ID's), and no two rows of a layer share a
    virtual name (but a turnout and its LCC alias, one JMRI turnout). By the (level, id) of the owner's rows in
    devices_field.csv: `owner_named`, the rows the owner names, whose virtual names stay the
    generated ones, so such a block, its detector, a mast's heads and a head are held to their virtual name's
    form only. A row whose assignment is field (DeviceRow.swapped: a field device swapped in by its row, ADR-028),
    or one of `swapped`'s (level, id), is held to no virtual-name rule."""
    rows = list(rows)
    owner = _OwnerRows(frozenset(owner_named), frozenset(swapped))
    blocks = [r for r in rows if r.layer == "block"]
    occ = [r for r in rows if r.layer == "occupancy"]
    bad = _pairing_problems(rows, blocks, occ) + _detector_problems(blocks, occ, owner)
    for r in rows:
        if owner.swaps(r):
            continue  # a field device the owner swapped in: no virtual name
        problem = None
        if r.layer == "head":
            problem = _head_name_problem(r, owner)
        elif r.layer == "turnout":
            problem = _turnout_name_problem(r)
        if problem:
            bad.append(problem)
    return bad + _shared_name_problems(rows)
