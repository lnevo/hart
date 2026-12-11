#!/usr/bin/env hart-python
"""Changed-line coverage of the commits since --base, information only: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
SKIP = ("external/", "reference/", "archive/", "jmri/layouts/hart/parked/")
HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
MAX_RANGES = 12


class FileCoverage(NamedTuple):
    path: str
    lines: frozenset[int]
    covered: frozenset[int]
    note: str


def changed_lines(diff: str) -> dict[str, set[int]]:
    out: dict[str, set[int]] = {}
    path = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = line[4:]
            path = name[2:] if name.startswith("b/") else None
            continue
        m = HUNK.match(line)
        if m and path is not None:
            start, count = int(m.group(1)), int(m.group(2) or 1)
            out.setdefault(path, set()).update(range(start, start + count))
    return {p: lines for p, lines in out.items() if lines}


def wanted(path: str) -> bool:
    name = Path(path).name
    return (
        name.endswith(".py")
        and not name.startswith("test_")
        and not path.startswith(SKIP)
        and "/tests/" not in f"/{path}"
    )


def git_diff(base: str, root: Path = ROOT) -> str:
    return subprocess.run(
        ["git", "diff", "-U0", "--no-renames", "--no-color", "--diff-filter=AM", base, "HEAD", "--", "*.py"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def ranges(lines: Iterable[int]) -> str:
    parts: list[str] = []
    run: list[int] = []
    for n in sorted(lines):
        if run and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            parts.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
        run = [n]
    if run:
        parts.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
    return ", ".join(parts[:MAX_RANGES]) + (", ..." if len(parts) > MAX_RANGES else "")


def measure(data_dir: Path, changed: dict[str, set[int]], root: Path = ROOT) -> list[FileCoverage]:
    with contextlib.chdir(root):  # why: the data holds paths relative to the root (relative_files)
        return _measure(data_dir.resolve(), changed, root)


def _measure(data_dir: Path, changed: dict[str, set[int]], root: Path) -> list[FileCoverage]:
    import coverage  # why: only the CI job that reports coverage installs it

    cov = coverage.Coverage(data_file=str(data_dir / ".coverage"), config_file=str(data_dir / "coveragerc"))
    cov.combine([str(data_dir)], keep=True)
    data = cov.get_data()
    out = []
    for rel, lines in sorted(changed.items()):
        try:
            _, statements, _, missing, _ = cov.analysis2(rel)
        except Exception as exc:  # why: coverage raises NotPython or NoSource for a Jython file or one it cannot read
            out.append(FileCoverage(rel, frozenset(), frozenset(), f"not measured ({type(exc).__name__})"))
            continue
        run_lines = frozenset(lines & set(statements))
        note = "" if data.lines(rel) or data.lines(str(root / rel)) else "no test ran it"
        out.append(FileCoverage(rel, run_lines, run_lines - frozenset(missing), note))
    return out


def table(files: Sequence[FileCoverage]) -> tuple[str, str]:
    counted = [f for f in files if f.lines]
    total = sum(len(f.lines) for f in counted)
    hit = sum(len(f.covered) for f in counted)
    share = f"{100 * hit / total:.0f}%" if total else "n/a"
    headline = f"{hit} of {total} changed executable lines ran under the unit tests ({share})"
    rows = [
        "## Changed-line coverage (information, not a gate)",
        "",
        headline + ".",
        "",
        "| File | Changed lines that run | Covered | Not covered |",
        "|---|---:|---:|---|",
    ]
    for f in files:
        left = ranges(f.lines - f.covered) if f.lines else ""
        rows.append(f"| `{f.path}` | {len(f.lines)} | {len(f.covered)} | {f.note or left or '-'} |")
    if not files:
        rows.append("| (no changed CPython file outside the tests) | 0 | 0 | - |")
    return headline, "\n".join(rows) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, required=True, help="the folder random_order.py --coverage wrote")
    ap.add_argument("--base", default="HEAD^1", help="the commit the change is compared with")
    args = ap.parse_args(argv)
    if not (args.data / "coveragerc").is_file():
        print(f"changed coverage: no coverage data in {args.data}", file=sys.stderr)
        return 2
    changed = {p: lines for p, lines in changed_lines(git_diff(args.base)).items() if wanted(p)}
    headline, text = table(measure(args.data, changed))
    print(text, end="")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)
        print(f"::notice title=changed-line coverage::{headline}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
