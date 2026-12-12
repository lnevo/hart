#!/usr/bin/env hart-python
"""The Factory size ceiling: wiki/projects/repo-trim.md, criterion 12."""

from __future__ import annotations

import argparse
import csv
import datetime
import io
import re
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/audit")
import domains  # noqa: E402
import ratchet_base  # noqa: E402
import trim_score  # noqa: E402

REASONS = "factory/audit/factory_ceiling.csv"
MANIFEST = "factory/pipeline/map/domains.toml"
COLUMNS = ["date", "pr_or_branch", "lines_added", "reason"]
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
COUNT = re.compile(r"[0-9]+")
TOP = 10


class CeilingError(Exception):
    pass


def factory_lines(f: trim_score.Facts) -> dict[str, int]:
    return {p: n for p, n in f.lines.items() if f.owner[p] == trim_score.FACTORY and not trim_score.is_test(p)}


def base_facts(root: Path, base: str, head: trim_score.Facts) -> trim_score.Facts:
    # why: a file the change leaves alone has the same text at base, so only changed files are read from git
    changed = set(ratchet_base.changed(root, base))
    paths = {p for p in head.lines if p not in changed} | {p for p in changed if p.endswith(".py")}
    texts = ratchet_base.texts(root, base, [MANIFEST, *sorted(paths & changed)])
    if texts[MANIFEST] is None:
        raise CeilingError(f"{MANIFEST} is not in the base commit {base[:12]}")
    man = domains.parse(texts[MANIFEST], Path(MANIFEST).name, f"{MANIFEST} at {base[:12]}")
    f = trim_score.Facts(root, head.cache, [], man)
    for p in sorted(paths):
        text = texts[p] if p in changed else None
        if p in changed and text is None:
            continue
        f.tracked.append(p)
        f.lines[p] = trim_score.count_lines(text) if text is not None else head.lines[p]
        f.owner[p] = man.owner(p) or domains.NO_DOMAIN
    return f


def valid_date(text: str) -> bool:
    if not DATE.fullmatch(text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def read_rows(text: str, where: str) -> list[tuple[str, ...]]:
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if header != COLUMNS:
        raise CeilingError(f"{where}: the header is {header}, not {','.join(COLUMNS)}")
    rows = []
    for n, row in enumerate(reader, start=2):
        if not row:
            continue
        if len(row) != len(COLUMNS):
            raise CeilingError(f"{where} line {n}: {len(row)} fields, not {len(COLUMNS)}")
        if not valid_date(row[0]):
            raise CeilingError(f"{where} line {n}: the date {row[0]!r} is not a real YYYY-MM-DD date")
        if not row[1].strip() or not row[3].strip():
            raise CeilingError(f"{where} line {n}: a row needs a PR or branch and a reason")
        if not COUNT.fullmatch(row[2]) or int(row[2]) == 0:
            raise CeilingError(f"{where} line {n}: lines_added must be a whole number above 0, not {row[2]!r}")
        rows.append(tuple(row))
    return rows


def new_rows(root: Path, base: str) -> list[tuple[str, ...]]:
    try:
        head_text = (root / REASONS).read_text(encoding="utf-8")
    except OSError as err:
        raise CeilingError(f"cannot read {REASONS}: {err.strerror}") from err
    head = read_rows(head_text, REASONS)
    base_text = ratchet_base.texts(root, base, [REASONS])[REASONS]
    was = read_rows(base_text, f"{REASONS} at {base[:12]}") if base_text is not None else []
    gone = [r for r in was if r not in head]
    if gone:
        raise CeilingError(f"{REASONS}: a row of the base commit was changed or removed: {','.join(gone[0])}")
    return [r for r in head if r not in was]


def how_to_add(delta: int) -> str:
    return (
        f"To raise the ceiling, add a row to {REASONS} ({','.join(COLUMNS)}), lines_added at least {delta:,}, e.g.\n"
        f'  {datetime.date.today().isoformat()},agent/claude/<topic>,{delta},"why Factory needs these lines and what was not cut instead"\n'
        "Or cut Factory lines elsewhere in the same change."
    )


def run(root: Path) -> int:
    head = trim_score.load(root, trim_score.CACHE)
    base = ratchet_base.resolve(root)
    was, now = factory_lines(base_facts(root, base, head)), factory_lines(head)
    delta = sum(now.values()) - sum(was.values())
    print(f"Factory non-test Python lines: base {sum(was.values()):,} ({base[:12]}), head {sum(now.values()):,}, "
          f"delta {delta:+,}")  # fmt: skip
    grew = sorted(((now.get(p, 0) - was.get(p, 0), p) for p in now.keys() | was.keys()), reverse=True)
    grew = [(d, p) for d, p in grew if d > 0][:TOP]
    if grew:
        print("grew most:\n" + "".join(f"  {d:+,} {p}\n" for d, p in grew), end="")
    rows = new_rows(root, base)
    if delta <= 0:
        return 0
    given = sum(int(r[2]) for r in rows)
    if rows and given >= delta:
        print("".join(f"reason ({r[1]}, {int(r[2]):,} lines): {r[3]}\n" for r in rows), end="")
        return 0
    if rows:
        print(f"FAIL: the rows this change adds to {REASONS} give {given:,} lines, the change adds {delta:,}.")
    else:
        print(f"FAIL: Factory grows by {delta:,} lines and this change adds no row to {REASONS}.")
    print(how_to_add(delta))
    return 1


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        return run(root)
    except (CeilingError, ratchet_base.BaseError, domains.DomainsError, OSError, ValueError) as err:
        print(f"check_factory_ceiling: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
