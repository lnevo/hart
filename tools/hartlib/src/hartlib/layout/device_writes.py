"""Device master: device-map rows and every write (wiki/decisions/ADR-033-generated-then-owner.md)."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from . import device_schema as schema
from . import names, places
from .device_describe import assignment_of, describe
from .device_merge import check_field, check_generated, merge, unmerge
from .device_read import as_typed, field_rows, generated_rows, load, parse
from .device_rows import row_cells
from .device_schema import (
    COLUMNS,
    FIELD_FILE,
    GENERATED_FILE,
    ONE_FILE,
    OUT_OF_MAPS,
    ROLES,
    DevicesError,
    Files,
    check_rows,
    key_of,
    name_key,
    places_of,
    row_rank,
)
from .railroad_facts import DEVICE_COLUMNS, NAME_LAYERS, MasterRow

if TYPE_CHECKING:
    from . import device_changes as device_changes_mod

# the columns an old-form device-map row shares with the master; its comment is built, the rest of the master is left out
_SHARED = tuple(c for c in DEVICE_COLUMNS if c not in ("comment",))

_NODE_TEXT = re.compile(r"Node: \d+")


# ---------------------------------------------------------------- device-map rows and master rows


def _carries_dcc(r: Mapping[str, str]) -> bool:
    return r["role"] == "turnout" and r["assignment"] == "field"


def comment_of(row: MasterRow | Mapping[str, str]) -> str:
    """The JMRI comment of a master row: jmri_comment, else wiring, with the DCC group put in as the JMRI comment has
    it for a field turnout (hartlib.layout.names.jmri_comment). The one place a reader gets a row's comment."""
    r = row_cells(row)
    return r["jmri_comment"] or (names.jmri_comment(r["wiring"], r["dcc"]) if _carries_dcc(r) else r["wiring"])


def device_map_row(row: MasterRow | Mapping[str, str]) -> dict[str, str]:
    """The old-form device-map row of a master row: its comment is comment_of's."""
    r = row_cells(row)
    return {c: (comment_of(r) if c == "comment" else r[c]) for c in DEVICE_COLUMNS}


def master_row(
    old: Mapping[str, str], writer: str, prior: Mapping[str, str] | None = None, description: str | None = None
) -> dict[str, str]:
    """The master row of an old-form device-map row with its `role` (the writer states what each row is: no role is
    read off a name, hand-off row 8) and its `id` (hartlib.layout.device_ids), which the old form does not hold. `prior` is the row it replaces, whose description a hand-kept row keeps.
    DevicesError on a layer a device map does not hold, a row with no role or one not in ROLES, or a comment that
    cannot be split back by device_map_row."""
    if not set(DEVICE_COLUMNS) <= set(old):
        raise DevicesError(
            f"device-map row {old.get('user_name')!r} misses columns {sorted(set(DEVICE_COLUMNS) - set(old))}"
        )
    if old["layer"] not in NAME_LAYERS:
        raise DevicesError(f"layer {old['layer']!r}: a device map has no {old['layer']} rows")
    role = str(old.get("role") or "")
    if role not in ROLES:
        raise DevicesError(
            f"{old['level']} {old['layer']} {old['user_name']!r}: {writer or 'a hand-kept row'} gives "
            f"it role {role!r}, not one of {', '.join(ROLES)}"
        )
    r = dict.fromkeys(COLUMNS, "")
    r.update({c: str(old[c]) for c in _SHARED})
    r["role"] = role
    r["id"] = str(old.get("id") or "")  # the writer's (hartlib.layout.device_ids); a device map has no id column
    r["assignment"] = assignment_of(old["jmri_name"])
    r["written_by"] = writer
    comment = old["comment"]
    if _NODE_TEXT.match(comment):
        r["wiring"] = names.split_dcc(comment)[0] if _carries_dcc(r) else comment
    else:
        r["jmri_comment"] = comment
    r["description"] = description or (prior["description"] if prior and not writer else "") or describe(r)
    if device_map_row(r) != {c: str(old[c]) for c in DEVICE_COLUMNS}:
        raise DevicesError(
            f"{r['level']} {r['layer']} {r['user_name']}: the comment {comment!r} does not survive "
            f"the split into wiring, dcc and jmri_comment"
        )
    return r


# ---------------------------------------------------------------- writing


def replace_rows(
    rows: Iterable[Mapping[str, str]], writer: str, new: Iterable[Mapping[str, str]]
) -> list[dict[str, str]]:
    """`rows` with the rows `writer` holds replaced by `new` (master rows with written_by == writer), sorted into the
    master's order (stable). DevicesError when the writer is not in WRITERS, a new row names another writer or
    would take an id or a name (key_of, name_key) a row held by someone else has (another writer's, or a Store's
    level-less device), or the result breaks check_rows. A row the field file names may not go: merge refuses the
    pair (move the field row to the new id or remove it), so the owner's cells are never dropped silently."""
    old_rows, new_rows = [dict(r) for r in rows], [dict(r) for r in new]
    _writes_only_its_own(writer, new_rows, [r for r in old_rows if r["written_by"] != writer])
    out = [r for r in old_rows if r["written_by"] != writer] + new_rows
    out.sort(key=row_rank)
    check_rows(out, f"the master after {writer}'s write")
    return out


def _writes_only_its_own(writer: str, new: Sequence[Mapping[str, str]], others: Iterable[Mapping[str, str]]) -> None:
    """DevicesError when `writer` is not in WRITERS, a row of `new` names another writer, or takes the key of a row of
    `others` (another writer's, or a Store's level-less device)."""
    if writer not in schema.WRITERS:
        raise DevicesError(f"writer {writer!r} is not one of {', '.join(schema.WRITERS)}")
    foreign = [r for r in new if r["written_by"] != writer]
    if foreign:
        raise DevicesError(
            f"{writer} would write {len(foreign)} row(s) held by someone else, first "
            f"{foreign[0]['level']} {foreign[0]['layer']} {foreign[0]['user_name']!r} "
            f"(written_by {foreign[0]['written_by']!r})"
        )
    held = {k(r): r["written_by"] for r in others for k in (key_of, name_key)}  # by id and by name
    clash = [(r, held.get(name_key(r), held.get(key_of(r)))) for r in new if name_key(r) in held or key_of(r) in held]
    if clash:
        raise DevicesError(
            f"{writer} would rewrite row(s) it does not hold: "
            + ", ".join(
                f"{r['user_name']!r} ({r['layer']}, level {r['level']}, id {r['id']!r}; held by {by or FIELD_FILE})"
                for r, by in clash[:5]
            )
        )


def _text(columns: Iterable[str], rows: Iterable[Mapping[str, str]], table: places.Table) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(columns), lineterminator="\n")
    w.writeheader()
    w.writerows(table.with_ids(rows))  # cp cells as place ids (hartlib.layout.places)
    return buf.getvalue()


def master_text(rows: Iterable[Mapping[str, str]], files: Files | Path | str | None = None) -> str:
    """A master file's text of `rows`, cp cells as the ids of the lists beside `files` (places_of; the repo's when
    None), the lists it is read back by."""
    return _text(COLUMNS, rows, places_of(files))


def write_one_file(rows: Iterable[Mapping[str, str]], files: Files | Path | str | None = None) -> Path:
    """Write `rows` as a one-file master: a test's or a check's copy with no field file beside it, which holds every
    cell; the path written. The repo's pair is written by write_generated and write_field alone."""
    f = Files.of(files)
    if f.field is not None:
        raise DevicesError(f"{f.master.name} has a field file beside it; write the pair (write_generated, write_field)")
    path = f.master
    path.write_text(master_text(rows, f), encoding="utf-8")
    return path


def write_generated(rows: Iterable[Mapping[str, str]], files: Files | Path | str | None = None) -> Path:
    """Write `rows` (generated rows: field cells empty) as the generated file, once it checks on its own and merged
    with the field file; the path written. With write_field, the one writer of the pair's text."""
    f = Files.of(files)
    rows = [dict(r) for r in rows]
    check_generated(rows, f.master.name)
    merge(rows, field_rows(f), (f.master.name, f.field.name if f.field else FIELD_FILE))
    f.master.write_text(master_text(rows, f), encoding="utf-8")
    return f.master


def write_field(rows: Iterable[Mapping[str, str]], files: Files | Path | str | None = None) -> Path:
    """Write `rows` as the field file, once it checks on its own and merged with the generated file; the path
    written. DevicesError (nothing written) otherwise."""
    f = Files.of(files)
    if f.field is None:
        raise DevicesError(f"{f.master.name} has no field file beside it to write")
    rows = [dict(r) for r in rows]
    check_field(rows, f.field.name)
    merge(generated_rows(f), rows, (f.master.name, f.field.name))
    f.field.write_text(master_text(as_typed(rows, f), f), encoding="utf-8")
    return f.field


def device_map_rows(rows: Iterable[Mapping[str, str]], levels: tuple[str, ...]) -> list[dict[str, str]]:
    """The old-form rows of a device map: those of `levels` outside OUT_OF_MAPS, in master order."""
    return [device_map_row(r) for r in rows if r["level"] in levels and r["role"] not in OUT_OF_MAPS]


def texts(rows: Sequence[Mapping[str, str]], files: Files | None = None) -> dict[Path, str]:
    """{path: text} of the generated file from merged rows `rows` (unmerge: the field file's cells left out)."""
    f = files or Files.here()
    return {f.master: master_text(unmerge(rows, field_rows(f)) if f.field is not None else rows, f)}


def outputs_after_rows(
    writer: str,
    new: Iterable[Mapping[str, str]],
    files: Files | None = None,
    warn: Callable[[str], None] | None = None,
) -> dict[Path, str]:
    """{path: text} of the generated file once `writer` has written `new`, its rows as readers will see them (merged
    form, written_by set to it), in place of the rows it holds (replace_rows on the merged view). The writer's rows
    go in with the field file's cells left empty (unmerge); every other writer's generated row is kept as written.
    Once the result has merged back, the write's new and gone IDs and its renames against the last generated file go
    to `warn` (default: stderr; hartlib.layout.device_changes, decisions 3, 5 and 6 of the naming-layers hand-off); a --check
    run, which writes nothing, passes device_changes.check_only(warn) to mark each line. The caller writes the texts (or compares
    them for --check); nothing is written here. DevicesError when the writer would touch a row it does not hold,
    override a field cell, drop an ID the field file holds owner's cells for (device_changes.stop lists it and the new
    IDs that may be its device's), or the result does not merge back to what the writer gave."""
    from . import device_changes  # it reads hartlib.layout.devices

    out, changes = _after_rows(writer, new, files)
    if changes is not None:
        device_changes.say(writer, changes, warn)
    return out


def _after_rows(
    writer: str, new: Iterable[Mapping[str, str]], files: Files | None
) -> tuple[dict[Path, str], device_changes_mod.Changes | None]:
    """(outputs_after_rows' texts, the write's device_changes.Changes, None for a one-file copy), nothing said."""
    from . import device_changes  # it reads hartlib.layout.devices

    f = files or Files.here()
    if f.field is None:  # a one-file copy: it holds every cell
        return texts(replace_rows([r.cells() for r in load(f)], writer, new), f), None
    # The old merged view is not read: after an owner's edit (a field row removed or renamed) it may not merge any
    # more, and this write is what makes the pair whole again.
    new = [dict(r) for r in new]
    field = field_rows(f)
    last = generated_rows(f)
    keep = [dict(g) for g in last if g["written_by"] != writer]
    _writes_only_its_own(writer, new, keep + [r for r in field if not r["level"]])
    out = keep + unmerge(new, field, writer)
    out.sort(key=row_rank)
    changes = device_changes.stop(last, out, field)
    back = merge(out, field, (f.master.name, f.field.name))
    mine = {key_of(r): dict(r) for r in back if r["written_by"] == writer}
    if mine != {key_of(r): r for r in new}:
        raise DevicesError(f"{writer}: the rows written do not merge back to what it gave")
    return {f.master: master_text(out, f)}, changes


def outputs_after(
    writer: str,
    old_rows: Iterable[Mapping[str, str]],
    files: Files | None = None,
    master_rows: Iterable[Mapping[str, str]] = (),
    warn: Callable[[str], None] | None = None,
) -> dict[Path, str]:
    """outputs_after_rows for `old_rows`, old-form device-map rows each with the role its writer gives it (master_row
    gives each its master form), and `master_rows`, rows already in the master's form (a builder's lower level rows,
    built on the owner's field rows, or rows the device maps leave out). What a reader of the master sees for these rows
    is what the writer gave; DevicesError when it is not. `warn`: where the write's ID changes and renames go, once it
    has read back (outputs_after_rows)."""
    from . import device_changes  # it reads hartlib.layout.devices

    f = files or Files.here()
    old_rows = list(old_rows)
    master_rows = [dict(r) for r in master_rows]
    new = [master_row(o, writer) for o in old_rows]
    out, changes = _after_rows(writer, new + master_rows, f)
    want = {(str(o["level"]), o["layer"], o["user_name"]): {c: str(o[c]) for c in DEVICE_COLUMNS} for o in old_rows}
    whole = {(r["level"], r["layer"], r["user_name"]): r for r in master_rows}
    back = {name_key(r): r.cells() for r in parse(out[f.master], f.master.name, f) if r.written_by == writer}
    held = {k: device_map_row(r) for k, r in back.items() if k not in whole}
    if held != want or any(back.get(k) != r for k, r in whole.items()):
        raise DevicesError(f"{writer}: the rows written do not read back as given")
    if changes is not None:
        device_changes.say(writer, changes, warn)
    return out


def one_file_copy(path: Path, files: Files | Path | str | None = None) -> Path:
    """Write the merged view of the master (or of `files`) to `path` as a one-file master (no field file beside it:
    it holds every cell), for a test or a check that edits a copy row by row; the path written."""
    path = Path(path)
    if path.name == GENERATED_FILE:
        raise DevicesError(f"{path}: a one-file copy takes another name ({ONE_FILE}); {GENERATED_FILE} is half a pair")
    path.write_text(master_text([r.cells() for r in load(files)], path), encoding="utf-8")
    return path


def pair_copy(data: Path, files: Files | Path | str | None = None) -> Files:
    """Copy the master's two files and its dictionary (or `files`') into the folder `data` as they are; their
    Files there."""
    src, data = Files.of(files), Path(data)
    data.mkdir(parents=True, exist_ok=True)
    out = Files.under(data)
    for a, b in ((src.master, out.master), (src.field, out.field), (src.dictionary, out.dictionary)):
        if a is not None and b is not None:
            b.write_bytes(a.read_bytes())
    return out


def stale_message(path: Path, files: Files, script: str) -> str:
    """What a --check says of a stale `path`: the writer to run."""
    return f"{path.name} is stale: run python3 {script}"


def write_all(files: Files, content: Mapping[Path, str]) -> list[Path]:
    """Write the changed ones of `content`; the paths written."""
    done = []
    for p, text in content.items():
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
            done.append(p)
    return done
