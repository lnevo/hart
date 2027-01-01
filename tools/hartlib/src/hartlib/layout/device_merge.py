"""Device master: each file's own rules and the merged view (wiki/decisions/ADR-033-generated-then-owner.md)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from . import device_schema as schema
from .device_row_checks import check_rows
from .device_schema import (
    COLUMNS,
    FIELD_COLUMNS,
    FIELD_FILE,
    FIELD_HELD,
    GENERATED_FILE,
    KEY,
    LAYERS,
    LEVELS,
    LIST,
    OCCUPANCY_MARK,
    OCCUPANCY_TEXT,
    DevicesError,
    key_of,
    key_text,
    row_rank,
    row_text,
)


def _field_cell_problems(r: Mapping[str, str], at: str) -> list[str]:
    bad = []
    if r["written_by"]:
        bad.append(
            f"{at}: written_by {r['written_by']!r}; a field row has no writer (the builders write {GENERATED_FILE})"
        )
    if not r["level"]:
        return bad
    extra = [c for c in COLUMNS if c not in KEY + FIELD_HELD + FIELD_COLUMNS and r[c]]
    if extra:
        bad.append(
            f"{at}: {', '.join(extra)} set; a field row holds only its key ({', '.join(KEY)}), "
            f"layer and {', '.join(FIELD_COLUMNS)} (the builders make the rest)"
        )
    if not r["id"].strip():
        bad.append(
            f"{at}: id is empty; a field row is keyed by its device's id on its level (the id of its "
            f"row in {GENERATED_FILE}, hartlib.layout.device_ids)"
        )
    return bad


def check_field(rows: Iterable[Mapping[str, str]], name: str = FIELD_FILE) -> None:
    """The field file's own rules: no writer; a keyed row (one with a level) holds its key (level, id), its layer
    and FIELD_COLUMNS cells only; a key once; rows in level and layer order. A level-less row (a Store's device) is a
    full row, which check_rows holds on the merged view. DevicesError listing every problem."""
    bad, seen, ranks = [], set(), []
    for r in rows:
        k = key_of(r)
        at = f"{name}: {row_text(r)}"
        bad += _field_cell_problems(r, at)
        if k in seen:
            bad.append(f"{at}: the key is twice in the file ({key_text(k)})")
        seen.add(k)
        if r["layer"] not in LAYERS or (r["level"] and r["level"] not in LEVELS):
            bad.append(f"{at}: level is one of {', '.join(LEVELS)} or empty, layer one of {', '.join(LAYERS)}")
        elif not r["written_by"]:  # a writer's row is refused above, and has no place here
            ranks.append((row_rank(r), row_text(r)))
    for (a, ka), (b, kb) in zip(ranks, ranks[1:]):
        if b < a:
            bad.append(f"{name}: {kb} is out of order (level, then layer); it follows {ka}")
            break
    if bad:
        raise DevicesError("; ".join(bad))


def check_generated(rows: Iterable[Mapping[str, str]], name: str = GENERATED_FILE) -> None:
    """The generated file's own rules: every row has a level and a writer of WRITERS (a Store's level-less device is
    the field file's). DevicesError listing every problem."""
    bad = []
    for r in rows:
        at = f"{name}: {row_text(r)}"
        if not r["level"]:
            bad.append(f"{at}: a level-less device (a Store's) is kept in {FIELD_FILE}")
        elif r["written_by"] not in schema.WRITERS:
            bad.append(
                f"{at}: written_by {r['written_by']!r} is not one of {', '.join(schema.WRITERS)} (the owner's "
                f"cells go in {FIELD_FILE})"
            )
    if bad:
        raise DevicesError("; ".join(bad))


def is_templated(field_cell: str, generated_cell: str) -> bool:
    """Whether `generated_cell` is the field text `field_cell` with its OCCUPANCY_MARK filled in."""
    head, _, tail = field_cell.partition(OCCUPANCY_MARK)
    return bool(re.fullmatch(re.escape(head) + OCCUPANCY_TEXT + re.escape(tail), generated_cell))


def fill_occupancy(text: str, occupancy: str) -> str:
    """A field jmri_comment with its OCCUPANCY_MARK filled with `occupancy` (the detector's wiring.csv text)."""
    return text.replace(OCCUPANCY_MARK, occupancy, 1)


def merge(
    generated: Iterable[Mapping[str, str]],
    field: Iterable[Mapping[str, str]],
    names: tuple[str, str] = (GENERATED_FILE, FIELD_FILE),
    comments: bool = True,
) -> tuple[Mapping[str, str], ...]:
    """The one view every reader gets: each generated row with its field row's cells over it (a non-empty field cell
    replaces the generated one; an empty one means no override), then the field file's level-less rows (a Store's
    devices), in the master's order (row_rank), checked (check_rows). Rows are matched by KEY (level, id), so a field
    user_name is the owner's name over the generated one. A field jmri_comment with OCCUPANCY_MARK is the builder's to
    fill: the generated cell stands, and must be the field text with the mark filled in. DevicesError on a field cell
    outside FIELD_COLUMNS, a field row whose id no generated row has (the plan no longer has that device: the owner
    moves its cells to the device's new id or drops them, decision 3 of the naming-layers hand-off), a field row of
    another layer than its id's row, a templated comment the generated cell does not follow, or a merged row that
    breaks check_rows; with `comments` False (load_names), a stale templated comment keeps its generated cell."""
    gname, fname = names
    field, generated = list(field), list(generated)
    check_field(field, fname)
    keyed = {key_of(r): r for r in field if r["level"]}
    out, bad, used = [], [], set()
    for g in generated:
        k = key_of(g)
        f = keyed.get(k)
        if f is None:
            out.append(g)
            continue
        used.add(k)
        if f["layer"] != g["layer"]:
            bad.append(f"{fname}: {row_text(f)}: id {k[1]!r} is a {g['layer']} row in {gname}, not {f['layer']}")
            continue
        row = dict(g)
        for c in FIELD_COLUMNS:
            v = f[c]
            if not v:
                continue
            if c == "jmri_comment" and OCCUPANCY_MARK in v:
                if comments and not is_templated(v, g[c]):
                    bad.append(
                        f"{fname}: {row_text(f)}: jmri_comment {v!r} needs its {OCCUPANCY_MARK} filled from "
                        f"wiring.csv, but {gname} has {g[c]!r} (run make panels)"
                    )
                continue
            row[c] = v
        out.append(MappingProxyType(row))
    bad += [gone_text(f, gname, fname) for k, f in keyed.items() if k not in used]
    if bad:
        raise DevicesError("; ".join(bad))
    out = follow_renames(out, generated)
    out += [r for r in field if not r["level"]]
    out.sort(key=row_rank)
    rows = tuple(out)
    check_rows(rows, f"{gname} with {fname}")
    return rows


# The generated columns that name another row's block by its user name: a rename in the field file reaches them in
# the merged view at once, before a builder writes them again.
BLOCK_REFS = ("part_of", "blocks", "facing", "protects")


@dataclass(frozen=True)
class _Renames:
    by_level: Mapping[str, Mapping[str, str]]
    on_level: Mapping[str, frozenset[str]]

    @classmethod
    def of(cls, rows: Iterable[Mapping[str, str]], generated: Iterable[Mapping[str, str]]) -> _Renames:
        new = {(r["level"], r["id"]): r["user_name"] for r in rows if r["level"] and r["layer"] == "block"}
        by_level: dict[str, dict[str, str]] = {}
        for g in generated:
            if g["level"] and g["layer"] == "block":
                now = new.get((g["level"], g["id"]))
                if now is not None and now != g["user_name"]:
                    by_level.setdefault(g["level"], {})[g["user_name"]] = now
        on_level: dict[str, set[str]] = {}
        for (level, _id), name in new.items():
            on_level.setdefault(level, set()).add(name)
        return cls(by_level, {level: frozenset(names) for level, names in on_level.items()})

    def follow(self, level: str, block: str) -> str:
        mine = self.by_level.get(level, {})
        if block in mine:
            return mine[block]
        if any(block in names for names in self.on_level.values()):  # some block still has the name
            return block
        hits = [now for renamed in self.by_level.values() for old, now in renamed.items() if old == block]
        return hits[0] if len(hits) == 1 else block


def follow_renames(rows: list[Mapping[str, str]], generated: Iterable[Mapping[str, str]]) -> list[Mapping[str, str]]:
    """`rows` (merged) with each block named in BLOCK_REFS by the name the merged view gives it: where the owner's
    name (a field user_name) replaced a block's generated name, a part's part_of, a detector's blocks and a mast's
    facing and protects that name the block follow it. A reference names a block on its own level first; one that
    names no block of its level (a main or upper mast facing a helix block of another level) follows the block's
    rename on the one other level whose block had that name, by the block's id, unless another level still has a
    block of that name. So a rename leaves the view consistent (no part of a block that is no row) and a reader takes
    the new name everywhere. Rows with no rename to follow are returned as they are."""
    renames = _Renames.of(rows, generated)
    if not renames.by_level:
        return rows
    out = []
    for r in rows:
        cells = {c: LIST.join(renames.follow(r["level"], b) for b in r[c].split(LIST)) for c in BLOCK_REFS if r[c]}
        changed = {c: v for c, v in cells.items() if v != r[c]}
        out.append(MappingProxyType({**r, **changed}) if changed else r)
    return out


def gone_text(f: Mapping[str, str], gname: str = GENERATED_FILE, fname: str = FIELD_FILE) -> str:
    """What merge says of field row `f` whose id no generated row has (decision 3: stop and list it)."""
    return (
        f"{fname}: {row_text(f)}: id {f['id']!r} has no row in {gname} (the plan no longer has it): give the "
        "row its device's number (its new id when it has none), or remove the row"
    )


def redundant(generated: Iterable[Mapping[str, str]], field: Iterable[Mapping[str, str]]) -> list[str]:
    """Warnings: each field cell equal to the generated cell it overrides (the value would be in two places). A
    user_name is left out: the generated file names every row, so the owner's name is in both on purpose."""
    keyed = {key_of(r): r for r in field if r["level"]}
    out = []
    for g in generated:
        f = keyed.get(key_of(g))
        if f is not None:
            out += [
                f"{FIELD_FILE}: {row_text(g)}: {c} {f[c]!r} is the generated value too (redundant)"
                for c in FIELD_COLUMNS
                if c != "user_name" and f[c] and f[c] == g[c]
            ]
    return out


def _without_field_cells(r: Mapping[str, str], f: Mapping[str, str], writer: str, bad: list[str]) -> dict[str, str]:
    row = dict(r)
    for c in FIELD_COLUMNS:
        v = f[c]
        if not v:
            continue
        if c == "user_name":  # kept: the builder gives the owner's name, as readers see it
            if row[c] != v:
                bad.append(
                    f"{writer} names id {row['id']!r} (level {row['level']}, {row['layer']}) "
                    f"{row[c]!r}, but {FIELD_FILE} names it {v!r}: {writer} does not take the owner's "
                    "name for this device; remove the field row's user_name to keep the generated one"
                )
        elif c == "jmri_comment" and OCCUPANCY_MARK in v:
            if not is_templated(v, row[c]):
                bad.append(
                    f"{writer} gives {row_text(r)} jmri_comment {row[c]!r}, which is not "
                    f"{FIELD_FILE}'s {v!r} with its {OCCUPANCY_MARK} filled"
                )
        elif row[c] != v:
            bad.append(f"{writer} gives {row_text(r)} {c} {row[c]!r}, but {FIELD_FILE} holds {v!r}")
        else:
            row[c] = ""
    return row


def unmerge(
    rows: Iterable[Mapping[str, str]], field: Iterable[Mapping[str, str]], writer: str = "the builder"
) -> list[dict[str, str]]:
    """The generated form of merged rows `rows` (a builder's rows, as readers will see them), matched to the field
    file by KEY (level, id): each row's cells the field file gives are left empty, so the owner's value lives in one
    place; a templated comment (OCCUPANCY_MARK) stays, as the builder fills it, and so does the user_name (the
    generated file names every row). Level-less rows (the field file's own) are left out. DevicesError when a row
    gives a field cell a value other than the field file's (the builder would override the owner; for a user_name,
    the builder does not take the owner's name for that device)."""
    keyed = {key_of(r): r for r in field if r["level"]}
    out: list[dict[str, str]] = []
    bad: list[str] = []
    for r in rows:
        if not r["level"]:
            continue
        f = keyed.get(key_of(r))
        out.append(dict(r) if f is None else _without_field_cells(r, f, writer, bad))
    if bad:
        raise DevicesError("; ".join(bad))
    return out
