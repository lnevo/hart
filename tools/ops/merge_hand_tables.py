#!/usr/bin/env python3
"""merge_hand_tables.py

The git merge driver for tools/audit/hand_tables.csv: a three-way merge by (file, table).

    merge_hand_tables.py BASE OURS THEIRS [PATH]          merge the rows into OURS (git passes %O %A %B %P)

tools/ops/merge_pipeline_map.py --install sets it in git config with the pipeline map's driver (make wt and the
session-start hook run that install). Each side is read with hartlib.hand_tables.read_listed, so a side that fails the
loader (a row listed twice, a missing reason) is not merged by key.

For each (file, table): what one side left alone takes the other side's row, the same change on both sides is taken
once, an add or a delete on one side is kept. When both sides changed the same row, each cell merges on its own:
a cell one side left alone takes the other side's value; two different `entries` keep the higher count (the cap
that holds for either side's code; check_hand_tables.py --update lowers it once the merged code has fewer); two
different reasons are joined with "; " (a reason that holds the other whole, as a word-break prefix or all its "; "
parts, is kept alone; a part both carry is written once). Two different statuses, or one side deleting a row the
other changed, are a conflict: the row gets git-style markers around both versions and the driver exits 1, so git
stops the merge there. The output is sorted by file and table, as write_listed writes it.

Exit codes: 0 merged, 1 conflict left in OURS, 2 the inputs cannot be merged by key (or hartlib does not load): OURS
then holds git's own line merge (git merge-file), with markers where the lines clash; when that merge is clean,
stderr says the file has no markers and may not load.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

# A branch whose hartlib is missing or broken must still leave a visible conflict, so the import failure is kept
# and main() falls back to the line merge (a traceback here would exit 1 with OURS untouched and no markers).
IMPORT_ERROR: str | None = None
_SRC = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()]
try:
    if not _SRC:
        raise ImportError(f"no tools/hartlib/src above {__file__}")
    sys.path[:0] = _SRC[:1]
    from hartlib.hand_tables import LISTED_COLUMNS, HandTablesError, Listed, read_listed  # noqa: E402
except Exception as _err:  # noqa: BLE001
    IMPORT_ERROR = f"hartlib could not be loaded: {type(_err).__name__}: {_err}"

    class HandTablesError(Exception):  # type: ignore[no-redef]
        """Stands in so the module still defines its names; main() never merges by key without hartlib."""

Key = tuple[str, str]
CHECK = "python3 tools/audit/check_hand_tables.py"


class MergeError(Exception):
    """The inputs cannot be merged by key (exit 2)."""


class Conflict:
    """Two changes to one row the driver will not pick between; ours or theirs is None when that side deleted it."""

    def __init__(self, key: Key, ours: Listed | None, theirs: Listed | None, why: str) -> None:
        self.key, self.ours, self.theirs, self.why = key, ours, theirs, why


def load_side(path: Path, side: str) -> dict[Key, Listed]:
    """One side's rows by (file, table). An empty file (git's base for a file both sides added) has none."""
    try:
        if not path.read_text(encoding="utf-8").strip():
            return {}
        return read_listed(path)
    except (OSError, UnicodeDecodeError, HandTablesError) as err:
        raise MergeError(f"{side} ({path}): {err}") from err


def three_way(base: object, ours: object, theirs: object) -> tuple[bool, object]:
    """(True, the merged value) when at most one side changed it, else (False, None)."""
    if ours == theirs or theirs == base:
        return True, ours
    if ours == base:
        return True, theirs
    return False, None


def reason_parts(reason: str) -> list[str]:
    return [part.strip() for part in reason.split(";") if part.strip()]


def holds(longer: str, shorter: str) -> bool:
    """longer holds shorter whole: the same text, shorter extended at a word break, or all of shorter's "; " parts."""
    if longer == shorter or (longer.startswith(shorter) and not longer[len(shorter)].isalnum()):
        return True
    return set(reason_parts(shorter)) <= set(reason_parts(longer))


def join_reasons(ours: str, theirs: str) -> str:
    """Both sides' reasons: one kept alone when it holds the other whole, else ours' parts then theirs' new parts
    (so a base reason both sides extended is not repeated)."""
    if holds(ours, theirs):
        return ours
    if holds(theirs, ours):
        return theirs
    mine = reason_parts(ours)
    return "; ".join(mine + [part for part in reason_parts(theirs) if part not in mine])


def merge_row(base: Listed | None, ours: Listed, theirs: Listed) -> Listed | str:
    """Both sides' versions of one row, merged cell by cell; a str says why they conflict."""
    def cell(name: str) -> tuple[bool, object]:
        return three_way(getattr(base, name) if base else None, getattr(ours, name), getattr(theirs, name))

    ok, status = cell("status")
    if not ok:
        return f"status {ours.status} on ours, {theirs.status} on theirs"
    ok, entries = cell("entries")
    if not ok:
        entries = max(ours.entries, theirs.entries)
    ok, reason = cell("reason")
    if not ok:
        reason = join_reasons(ours.reason, theirs.reason)
    return Listed(ours.file, ours.table, int(str(entries)), str(status), str(reason))


def merge_rows(base: dict[Key, Listed], ours: dict[Key, Listed], theirs: dict[Key, Listed]
               ) -> tuple[dict[Key, Listed | Conflict], list[Key]]:
    """The merged rows (a Conflict where the driver will not pick) and the keys whose cells it merged."""
    out: dict[Key, Listed | Conflict] = {}
    joined: list[Key] = []
    for key in sorted({*base, *ours, *theirs}):
        b, o, t = base.get(key), ours.get(key), theirs.get(key)
        ok, value = three_way(b, o, t)
        if ok:
            if value is not None:
                assert isinstance(value, Listed)
                out[key] = value
            continue
        if o is None or t is None:
            out[key] = Conflict(key, o, t, "deleted on " + ("ours" if o is None else "theirs") +
                                ", changed on " + ("theirs" if o is None else "ours"))
            continue
        merged = merge_row(b, o, t)
        if isinstance(merged, str):
            out[key] = Conflict(key, o, t, merged)
        else:
            out[key] = merged
            joined.append(key)
    return out, joined


def row_line(r: Listed) -> str:
    """One row as hartlib.hand_tables.write_listed writes it."""
    cells = [r.file, r.table, str(r.entries), r.status, r.reason]
    return ",".join(f'"{c}"' if any(ch in c for ch in ',"\n') else c for c in (c.replace('"', '""') for c in cells))


def render(rows: dict[Key, Listed | Conflict]) -> str:
    lines = [",".join(LISTED_COLUMNS)]
    for key in sorted(rows):
        r = rows[key]
        if isinstance(r, Listed):
            lines.append(row_line(r))
            continue
        where = f"{key[0]} {key[1]}"
        lines.append(f"<<<<<<< ours: {where}" + (" (deleted)" if r.ours is None else ""))
        lines += [row_line(r.ours)] if r.ours else []
        lines.append("=======")
        lines += [row_line(r.theirs)] if r.theirs else []
        lines.append(f">>>>>>> theirs: {where}" + (" (deleted)" if r.theirs is None else ""))
    return "\n".join(lines) + "\n"


def merge(base_path: Path, ours_path: Path, theirs_path: Path, name: str) -> int:
    base, ours, theirs = (load_side(p, side) for p, side in
                          ((base_path, "base"), (ours_path, "ours"), (theirs_path, "theirs")))
    rows, joined = merge_rows(base, ours, theirs)
    ours_path.write_text(render(rows), encoding="utf-8")
    conflicts = [r for r in rows.values() if isinstance(r, Conflict)]
    if conflicts:
        print(f"{name}: {len(conflicts)} row(s) the driver will not pick for you:", file=sys.stderr)
        for c in conflicts:
            print(f"  {c.key[0]} {c.key[1]}: {c.why}", file=sys.stderr)
        print(f"Edit the <<<<<<< blocks in {name}, check it with {CHECK}, and git add it.", file=sys.stderr)
        return 1
    print(f"{name}: merged by file and table ({len(rows)} rows); {CHECK} checks it", file=sys.stderr)
    if joined:
        print(f"{name}: {len(joined)} row(s) changed on both sides, kept with the higher count and both reasons "
              f"(--update lowers a count the merged code no longer reaches): "
              f"{'; '.join(f'{f} {t}' for f, t in joined)}", file=sys.stderr)
    return 0


def line_merge(base: Path, ours: Path, theirs: Path, name: str, why: str) -> int:
    """The driver could not merge by key: leave git's own line merge in OURS, so the clash shows as conflict
    markers. Always exits 2."""
    print(f"merge_hand_tables: {name}: {why}\nFalling back to git's line merge.", file=sys.stderr)
    try:
        done = subprocess.run(["git", "merge-file", "-L", "ours", "-L", "base", "-L", "theirs", str(ours), str(base),
                               str(theirs)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"merge_hand_tables: git merge-file could not run either ({err}); {name} still holds ours only: "
              f"merge it by hand", file=sys.stderr)
        return 2
    if done.returncode < 0 or done.returncode > 127:
        print(f"merge_hand_tables: git merge-file failed ({done.stderr.strip()}); {name} still holds ours only: "
              f"merge it by hand", file=sys.stderr)
    elif done.returncode == 0:
        print(f"merge_hand_tables: {name} merged line by line with no conflict markers, but it may not load: "
              f"check it with {CHECK} before you git add it", file=sys.stderr)
    else:
        print(f"merge_hand_tables: {name} holds conflict markers from the line merge", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[2])
    ap.add_argument("files", nargs="+", metavar="BASE OURS THEIRS [PATH]")
    args = ap.parse_args(argv)
    if len(args.files) not in (3, 4):
        ap.error("give BASE OURS THEIRS and optionally PATH (git: %O %A %B %P)")
    base, ours, theirs = (Path(f) for f in args.files[:3])
    name = args.files[3] if len(args.files) == 4 else str(ours)
    missing = [str(p) for p in (base, ours, theirs) if not p.is_file()]
    if missing:
        print(f"merge_hand_tables: no such file: {', '.join(missing)}", file=sys.stderr)
        return 2
    if IMPORT_ERROR:
        return line_merge(base, ours, theirs, name, IMPORT_ERROR)
    try:
        return merge(base, ours, theirs, name)
    except MergeError as err:
        return line_merge(base, ours, theirs, name, str(err))
    except Exception as err:  # a bug here must still leave a visible conflict, not ours alone
        return line_merge(base, ours, theirs, name, f"internal error: {type(err).__name__}: {err}")


if __name__ == "__main__":
    sys.exit(main())
