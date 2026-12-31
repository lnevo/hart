"""The blocks' JMRI numbers: block_numbering.csv's one reader and the rule that numbers the main and upper blocks.

    numbering = block_numbering.read(names=names)      # the main and upper rows, their ids named by `names`
    block_numbering.bean_names(blocks, numbering)       # {block: (IB:C3:<nnnn>, ILB<1000 + n>)}
    block_numbering.lower_level_numbers()                   # the level 1 rows: {device ID: n of IB:AUTO:<nnnn>, ILB<n>}

Each main and upper block is a JMRI block IB:C3:<nnnn> (level_devices.BLOCK_PREFIX) and a layout block
ILB<LAYOUT_BLOCK_FIRST - 1 + nnnn>, numbered once over both levels in block_sort order: OS blocks first, then the
rest, each by the number at the end of its name. Blocks added after the cut-over take the next numbers at the end
(append), so no main or upper system name shifts. A renamed block gets the sort place of the name it replaces
(numbered_as, a name no block has now), an appended one comes last in append_order, and a retired one (a block gone
from the levels, such as the main and upper helix pieces joined into one lower level block per helix track) keeps its
number taken, unused, so no block after it is renumbered. A live block is given by its device ID, its name the name
store's, so a rename changes no row; a retired block has no ID any more, so its row gives the name it had (retired).
A level 1 row gives a lower level part's id and its number, nothing else but notes.

The owner keeps today's numbers until those levels are wired for good: build_device_map.py copies
them into the block rows' jmri_name and layout_block, hartlib.layout.tables_build.master_beans names the beans from them, and
the Layout Editor build (le_tables.check_level_blocks) holds the drawn blocks to the numbering.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Iterable, Mapping

from . import level_devices
from . import paths
from . import permanent_numbers
from ..core.errors import FactsError, HartlibError
from ..core.files import open_text

PATH = paths.LAYOUT_DATA / "schematic" / "block_numbering.csv"
COLUMNS = ["id", "numbered_as", "append_order", "retired", "number", "notes"]
LEVELS = level_devices.LEVELS  # main and upper


class NumberingError(HartlibError, ValueError):
    """block_numbering.csv cannot be read, is not in its shape or does not fit the blocks; the message says where."""


@dataclass(frozen=True)
class Numbering:
    """block_numbering.csv by block name: {block: the name whose sort place it takes}, the appended blocks in
    append order and the retired blocks' old names; `source`, the file they were read from, for messages."""

    numbered_as: Mapping[str, str]
    appended: tuple[str, ...]
    retired: tuple[str, ...]
    source: Path = field(default=PATH, compare=False)


def _rows(path: Path) -> tuple[list[tuple[int, dict[str, str]]], dict[str, int]]:
    """The file's main, upper and retired rows with their line numbers, and its level 1 rows (the ones with a number)
    as {device ID: number}."""
    try:
        with open_text(path) as fh:
            rows = list(csv.DictReader(fh))
    except OSError as exc:
        raise NumberingError(f"{path.name}: cannot read it ({exc.strerror})") from exc
    if not rows or list(rows[0]) != COLUMNS:
        raise NumberingError(f"{path.name}: expected the columns {', '.join(COLUMNS)}")
    others: list[tuple[int, dict[str, str]]] = []
    numbers: dict[str, int] = {}
    try:
        filled = permanent_numbers.filled_rows(path, enumerate(rows, 2))
    except FactsError as exc:
        raise NumberingError(str(exc)) from exc
    for n, raw in filled:
        r = {c: (raw[c] or "").strip() for c in COLUMNS}
        ident, number = r["id"], r["number"]
        if not number:
            others.append((n, r))
            continue
        if not ident or r["numbered_as"] or r["append_order"] or r["retired"]:
            raise NumberingError(
                f"{path.name} line {n}: a row with a number is a level 1 block's: give its id and no numbered_as, "
                "append_order or retired"
            )
        if not (number.isascii() and number.isdigit() and int(number)):
            raise NumberingError(f"{path.name} line {n} ({ident}): number {number!r} is not a whole number from 1 up")
        if ident in numbers:
            raise NumberingError(f"{path.name} line {n}: block {ident} is listed twice")
        if int(number) in numbers.values():
            raise NumberingError(f"{path.name} line {n} ({ident}): number {int(number)} is another block's")
        numbers[ident] = int(number)
    return others, numbers


def lower_level_numbers(path: Path = PATH) -> dict[str, int]:
    """{device ID: n} of the level 1 rows: the block is IB:AUTO:<nnnn> and ILB<n>. NumberingError on a bad row."""
    return _rows(Path(path))[1]


def read(path: Path = PATH, names: Mapping[tuple[str, str], str] | None = None) -> Numbering:
    """The main and upper rows, by block name. A row gives a block's id and exactly one of numbered_as or
    append_order, or no id and the retired block's name in retired; blocks are listed once, append_order counts 1, 2,
    3 ... without a gap, and a name a block is numbered as is not itself a listed block. Each id is named by `names`
    ({(level, id): user name}, default hartlib.layout.devices.user_names(), the repo's), on level 2 or 3. NumberingError on
    any problem, an id neither level has included."""
    path = Path(path)
    rows, lower_level = _rows(path)
    if names is None and (lower_level or any(r["id"] for _n, r in rows)):
        from . import devices  # the device master reads this module's callers' outputs: import on use

        names = devices.user_names()
    lookup = names or {}
    wrong = sorted(i for i in lower_level if any((lv, i) in lookup for lv in LEVELS))
    if wrong:
        raise NumberingError(f"{path.name}: {', '.join(wrong)}: a main or upper block gives no number")
    numbered, appended, retired, seen = {}, {}, [], set()
    for n, r in rows:
        ident, as_, order, gone = r["id"], r["numbered_as"], r["append_order"], r["retired"]
        if bool(ident) == bool(gone):
            raise NumberingError(f"{path.name} line {n}: give a block's id, or a retired block's old name in retired")
        name = gone or next((lookup[(lv, ident)] for lv in LEVELS if (lv, ident) in lookup), "")
        if not name:
            raise NumberingError(
                f"{path.name} line {n}: {ident} is no main or upper device of the device master (a "
                "new export dropped it: give the block's new id)"
            )
        if name in seen:
            raise NumberingError(f"{path.name} line {n}: block {name!r} is listed twice")
        seen.add(name)
        if gone and (as_ or order):
            raise NumberingError(
                f"{path.name} line {n} ({name}): a retired block holds its number; no numbered_as or append_order"
            )
        if not gone and bool(as_) == bool(order):
            raise NumberingError(f"{path.name} line {n} ({name}): give exactly one of numbered_as, append_order")
        if gone:
            retired.append(name)
        elif as_:
            numbered[name] = as_
        elif not order.isdigit():
            raise NumberingError(f"{path.name} line {n} ({name}): append_order {order!r} is not a whole number")
        else:
            appended[int(order)] = name
    if sorted(appended) != list(range(1, len(appended) + 1)):
        raise NumberingError(
            f"{path.name}: append_order must count 1, 2, 3 ... without a gap or repeat, got {sorted(appended)}"
        )
    clash = sorted(set(numbered.values()) & seen)
    if clash:
        raise NumberingError(f"{path.name}: {', '.join(clash)} is both a block and the name another is numbered as")
    return Numbering(numbered, tuple(appended[k] for k in sorted(appended)), tuple(retired), path)


def block_sort(name: str) -> tuple[int, int, str]:
    """A main or upper block's sort key: OS blocks first, then by the number at the end of the name."""
    kind = 0 if name.startswith("OS ") else 1
    tail = name.split(" ")[-1].split("+")[0]
    digits = "".join(c for c in tail if c.isdigit())
    return (kind, int(digits or 0), name)


def order(blocks: Iterable[str], numbering: Numbering, require_listed: bool = False) -> list[str]:
    """The blocks in the order their system names are numbered: by block_sort (a block in numbered_as in the place of
    the name it replaces), then the appended ones. Give it the retired blocks too to keep their numbers taken. With
    require_listed (a build), a block block_numbering.csv names that is not among `blocks` stops it
    (NumberingError): the row is stale."""
    blocks = set(blocks)
    listed = set(numbering.numbered_as) | set(numbering.appended) | set(numbering.retired)
    missing = sorted(listed - blocks) if require_listed else []
    if missing:
        raise NumberingError(
            f"{numbering.source.name} names {', '.join(missing)}, which the main and upper levels "
            "no longer "
            "have; take the row out or rename it"
        )
    tail = [b for b in numbering.appended if b in blocks]
    return sorted(blocks - set(tail), key=lambda b: block_sort(numbering.numbered_as.get(b, b))) + tail


def block_name(n: int) -> str:
    """The JMRI block system name of the n-th main or upper block (from 1): IB:C3:0001."""
    return f"{level_devices.BLOCK_PREFIX}{n:04d}"


def layout_block_name(n: int) -> str:
    """The layout block system name of the n-th main or upper block (from 1): ILB1001."""
    return f"ILB{level_devices.LAYOUT_BLOCK_FIRST + n - 1}"


def bean_names(blocks: Iterable[str], numbering: Numbering) -> dict[str, tuple[str, str]]:
    """{block: (jmri_name, layout_block)} of every main and upper block in `blocks`, numbered in order() over them
    and the retired blocks (whose numbers stay taken). NumberingError on a retired block among `blocks` (drawn
    again: take its retired row out) or a row block_numbering.csv holds for a block not among them."""
    blocks = set(blocks)
    again = sorted(blocks & set(numbering.retired))
    if again:
        raise NumberingError(
            f"retired blocks drawn again: {', '.join(again)}; take them out of {numbering.source.name}'s retired rows"
        )
    return {
        b: (block_name(i), layout_block_name(i))
        for i, b in enumerate(order(blocks | set(numbering.retired), numbering, require_listed=True), 1)
        if b in blocks
    }
