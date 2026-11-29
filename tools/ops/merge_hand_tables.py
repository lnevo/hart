#!/usr/bin/env python3
"""merge_hand_tables.py

The git merge driver for tools/audit/hand_tables.csv: a three-way merge by (file, table).

    merge_hand_tables.py BASE OURS THEIRS [PATH]          merge the rows into OURS (git passes %O %A %B %P)

tools/ops/merge_pipeline_map.py --install sets it in git config (make wt and the session-start hook run it). Each side
is read with hartlib.hand_tables.read_listed; a side the loader refuses (a row listed twice) is not merged by key.

Per (file, table), what one side left alone takes the other's row, and an add or a delete on one side is kept. A row
both sides changed merges cell by cell: two counts keep the higher (check_hand_tables.py --update lowers it later);
two reasons join with "; " (one that holds the other whole, as a word-break prefix or all its parts, stands alone, and
a part both carry is written once). Two statuses, or a delete against a change, get git-style markers and exit 1.

Exit 2: the inputs cannot be merged by key, or hartlib does not load; OURS holds git merge-file's line merge, and
stderr says when it has no markers. The output is sorted by file and table, as write_listed writes it.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

try:  # hartlib that does not load must still leave a visible conflict: main() falls back to the line merge
    sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                    if (p / "tools/hartlib/src").is_dir()][:1]
    from hartlib.hand_tables import LISTED_COLUMNS, HandTablesError, Listed, read_listed  # noqa: E402
    IMPORT_ERROR = ""
except Exception as _err:  # noqa: BLE001
    IMPORT_ERROR = f"hartlib could not be loaded: {type(_err).__name__}: {_err}"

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
        return read_listed(path) if path.read_text(encoding="utf-8").strip() else {}
    except (OSError, UnicodeDecodeError, HandTablesError) as err:
        raise MergeError(f"{side} ({path}): {err}") from err


def three_way(base: object, ours: object, theirs: object) -> tuple[bool, object]:
    """(True, the merged value) when at most one side changed it, else (False, None)."""
    if ours == theirs or theirs == base:
        return True, ours
    if ours == base:
        return True, theirs
    return False, None


def join_reasons(ours: str, theirs: str) -> str:
    """One reason alone when it holds the other whole (a word-break prefix, or all its "; " parts); else ours' parts
    then theirs' new ones, so a base reason both sides extended is written once."""
    parts = [[part.strip() for part in r.split(";") if part.strip()] for r in (ours, theirs)]
    for whole, other, pw, po in ((ours, theirs, *parts), (theirs, ours, *parts[::-1])):
        if (whole.startswith(other) and not whole[len(other):len(other) + 1].isalnum()) or set(po) <= set(pw):
            return whole
    return "; ".join(parts[0] + [part for part in parts[1] if part not in parts[0]])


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
            gone, kept = ("ours", "theirs") if o is None else ("theirs", "ours")
            out[key] = Conflict(key, o, t, f"deleted on {gone}, changed on {kept}")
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
        lines.append(f"<<<<<<< ours: {(where := f'{key[0]} {key[1]}')}" + (" (deleted)" if r.ours is None else ""))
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
        print(f"{name}: {len(conflicts)} row(s) the driver will not pick for you:",
              *(f"  {c.key[0]} {c.key[1]}: {c.why}" for c in conflicts), sep="\n", file=sys.stderr)
        print(f"Edit the <<<<<<< blocks in {name}, check it with {CHECK}, and git add it.", file=sys.stderr)
        return 1
    print(f"{name}: merged by file and table ({len(rows)} rows); {CHECK} checks it", file=sys.stderr)
    if joined:
        print(f"{name}: {len(joined)} row(s) changed on both sides, kept with the higher count and both reasons "
              f"(--update lowers a count the merged code no longer reaches): "
              f"{'; '.join(f'{f} {t}' for f, t in joined)}", file=sys.stderr)
    return 0


def line_merge(base: Path, ours: Path, theirs: Path, name: str, why: str) -> int:
    """The driver could not merge by key: leave git's own line merge in OURS, so the clash shows. Always exits 2."""
    try:
        done = subprocess.run(["git", "merge-file", "-L", "ours", "-L", "base", "-L", "theirs", str(ours), str(base),
                               str(theirs)], capture_output=True, text=True, timeout=60)
        rc, err = done.returncode, done.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        rc, err = -1, str(exc)
    if rc < 0 or rc > 127:
        say = f"git merge-file failed ({err}); {name} still holds ours only: merge it by hand"
    else:
        say = (f"{name} has no conflict markers but may not load: check it with {CHECK} before git add" if rc == 0
               else f"{name} holds the line merge's conflict markers")
    print(f"merge_hand_tables: {name}: {why}\nFalling back to git's line merge: {say}", file=sys.stderr)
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
    try:
        if IMPORT_ERROR:
            raise MergeError(IMPORT_ERROR)
        return merge(base, ours, theirs, name)
    except MergeError as err:
        return line_merge(base, ours, theirs, name, str(err))
    except Exception as err:  # a bug here must still leave a visible conflict, not ours alone
        return line_merge(base, ours, theirs, name, f"internal error: {type(err).__name__}: {err}")


if __name__ == "__main__":
    sys.exit(main())
