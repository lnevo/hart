"""Staging's part bean numbers; never import build_device_map at load (wiki/pipelines/schematic-panels.md)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import NamedTuple

from map_error import MapError
from device_map_rows import WRITER
from device_map_schematic import builder
from device_map_staging_switches import STAGING_LEVEL
from hartlib.layout import block_numbering, devices, railroad

natural = railroad.natural


class Beans(NamedTuple):
    """The two bean names of a block this script numbers (a part, or a block the owner names no beans for)."""

    jmri_name: str  # IB:AUTO:<nnnn>
    layout_block: str  # ILB<n>


class NameMemory(NamedTuple):
    """What part_bean_names keeps its numbers by (staging_part_names): {device ID: the beans block_numbering.csv
    gives it}, and every bean name taken elsewhere."""

    mine: dict[str, Beans]
    taken: set[str]


PART_BLOCK_FIRST = 52  # a new staging part's number: the first above staging's last JMRI block (IB:AUTO:0051)


def _beans(n: int) -> Beans:
    return Beans(f"IB:AUTO:{n:04d}", f"ILB{n}")


def part_bean_names(
    parts: Iterable[str], prior: Mapping[str, tuple[str, str]], taken: Iterable[str]
) -> dict[str, Beans]:
    """{part: (jmri_name, layout_block)} of staging's parts, each a JMRI block of its own on its block's occupancy sensor:
    the names its row has (`prior`: {part: (jmri_name, layout_block)}), else, in name order, the next number n from
    PART_BLOCK_FIRST up with neither IB:AUTO:<nnnn> nor ILB<n> in `taken` (every other bean's names), so a name never
    shifts. MapError on a row with one of the two names only, or a name another bean has."""
    out: dict[str, Beans] = {}
    bad: list[str] = []
    used = set(taken)
    parts = sorted(parts, key=natural)
    for p in parts:
        if p not in prior:
            continue
        jn, lb = prior[p]
        if bool(jn) != bool(lb):
            bad.append(f"{p}: its row has a jmri_name or a layout_block, not both")
        elif jn:
            clash = [x for x in (jn, lb) if x in used]
            if clash:
                bad.append(
                    f"{p}: its row has {'jmri_name' if clash[0] == jn else 'layout_block'} {clash[0]}, which "
                    "another bean has"
                )
            out[p] = Beans(jn, lb)
            used |= {jn, lb}
    if bad:
        raise MapError("; ".join(bad))
    n = PART_BLOCK_FIRST
    for p in parts:
        if p in out:
            continue
        while used & set(_beans(n)):
            n += 1
        out[p] = _beans(n)
        used |= set(out[p])
    return out


BEAN_NAME = re.compile(r"\bIB:AUTO:\d{4}\b|\bILB\d+\b")


def taken_bean_names(master: Iterable[Mapping[str, str]]) -> set[str]:
    """Every name a bean has but the ones this script numbers (staging's generated block rows: its parts', and a
    block's with no field row): the master's other rows (system_name, jmri_name, layout_block; a field row's are the
    owner's), and the template's and the parked snapshot's block and layout block names
    (hartlib.layout.tables_build.TEMPLATE, hartlib.layout.parked.PARKED_XML), so a new number is free everywhere."""
    from hartlib.layout import parked
    from hartlib.layout import tables_build

    out = {
        r[c]
        for r in master
        if not (r["level"] == STAGING_LEVEL and r["layer"] == "block" and r["written_by"] == WRITER)
        for c in ("system_name", "jmri_name", "layout_block")
        if r[c]
    }
    for path in (tables_build.TEMPLATE, parked.PARKED_XML):
        out |= set(BEAN_NAME.findall(path.read_text(encoding="utf-8")))
    return out


def staging_part_names(files: devices.Files | None = None) -> NameMemory:
    """({block ID: Beans} of block_numbering.csv's level 1 rows (block_numbering.staging_numbers), every other bean's
    names): what part_bean_names numbers by, every name taken (taken_bean_names) so a new number is free. MapError
    on a bad row."""
    f = files or builder().device_files()
    try:
        mine = {i: _beans(n) for i, n in block_numbering.staging_numbers().items()}
    except block_numbering.NumberingError as exc:
        raise MapError(str(exc)) from exc
    # both files as written, not their merge: a field row the owner just removed leaves a generated row that no
    # longer merges, and this build is what writes it again
    return NameMemory(mine, taken_bean_names(list(devices.generated_rows(f)) + list(devices.field_rows(f))))


def check_numbers_kept(rows: Iterable[Mapping[str, str]], names: NameMemory) -> None:
    """MapError when a part of staging's `rows` has no level 1 row in block_numbering.csv, naming the row to add, or
    a level 1 row names no block numbered here (a part, or a block the owner gives no bean names: a virtual row)."""
    file = block_numbering.PATH.name
    numbered = {r["id"]: r for r in rows if r["layer"] == "block" and r["assignment"] == "virtual"}
    orphaned = sorted(names.mine.keys() - numbered.keys(), key=natural)
    bad = [
        f"{i} has no number in {file}; "
        + (
            "if its id changed, move its old row's id to the new id"
            if orphaned
            else f"add its row: id {i}, number {numbered[i]['layout_block'].removeprefix('ILB')}"
        )
        for i in sorted(numbered.keys() - names.mine.keys(), key=natural)
        if numbered[i]["part_of"]
    ]
    bad += [
        f"{file} numbers {i}, which is no staging block the builder numbers; take the row out or give its new id"
        for i in orphaned
    ]
    if bad:
        raise MapError("staging parts: " + "; ".join(bad))
