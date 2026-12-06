#!/usr/bin/env python3
"""Fail when a .py, .js or .sh file over its line limit is longer than at the base commit.

LIMITS gives each kind its limit: .py and .js 800 lines, .sh 500. A file f passes when lines(f) <= max(limit, lines
of f at the base), f at the base being its rename source when git pairs one (tools/audit/ratchet_base.py), and for a
CPython file the larger of its text and that text as check_ruff --fix writes it. A file over its limit may shrink
or stay, never grow. A file at 90 percent of its limit or more gets a WARNING line, which does not fail.

    python3 tools/audit/check_py_sizes.py      check (exit 1 on a problem, 2 when it cannot run)

Lines are newlines, as `wc -l` counts them, plus a last line with no newline. Untracked files that git does not
ignore are measured too, so a new file over its limit fails before it is staged.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

import check_ruff  # noqa: E402
import ratchet_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# The line limit of each kind of file the check covers, by suffix. Shell is lower: check.sh grew from 47 to 526 lines
# in 14 days, and at 800 no shell file in the repo would have a row (tools/audit size sweep, 2026-11-25).
LIMITS = {".py": 800, ".js": 800, ".sh": 500}
# What it reads, as git globs (then in_scope); the step's quiet_inputs in tools/pipeline/checks.toml are these
# (tools/audit/tests/test_manifest_scans.py)
SCAN_GLOBS = tuple(f"**/*{suffix}" for suffix in LIMITS)
# Code this repo does not grow: vendored or submodule code, the archive (the third-party STRR speed-match scripts
# are there) and parked features (docs/parked/UNPARK.md). The same set ruff.toml leaves out. No vendored or minified
# .js is tracked outside them (2026-11-25: the longest .js lines are hand-written data in www/exam/run.js).
EXCLUDED = ("archive/", "external/", "reference/", "tools/cats/src-repo/", "jmri/layouts/hart/parked/")
WARN_SHARE = 0.9


class SizeError(Exception):
    """The check cannot run: git failed."""


class Problem(NamedTuple):  # a NamedTuple, not a dataclass: tests load this file by path
    path: str
    text: str


def limit_of(path: str) -> int | None:
    """The line limit of `path`'s kind, or None for a kind the check does not cover."""
    return LIMITS.get(Path(path).suffix)


def line_limit(path: str) -> int:
    limit = limit_of(path)
    if limit is None:
        raise SizeError(f"{path}: not a {kinds()} file this check covers")
    return limit


def warn_at(limit: int) -> int:
    return int(limit * WARN_SHARE)


def in_scope(path: str) -> bool:
    """A kind LIMITS covers, outside EXCLUDED and outside node_modules (an npm install's untracked vendor code, which
    .gitignore does not leave out)."""
    return limit_of(path) is not None and not path.startswith(EXCLUDED) and "node_modules" not in path.split("/")[:-1]


def tracked(root: Path | None = None) -> list[str]:
    root = root or ROOT
    try:
        done = subprocess.run(
            [
                "git",
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                "--",
                *(f":(glob){g}" for g in SCAN_GLOBS),
            ],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise SizeError(f"git ls-files could not run: {e}") from e
    if done.returncode != 0:
        raise SizeError(f"git ls-files failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    return sorted({p for p in done.stdout.split("\0") if p and in_scope(p)})


def count_lines(path: Path) -> int:
    lines: int = ratchet_base.line_count(path.read_text(encoding="utf-8", errors="replace"))
    return lines


def measure(root: Path | None = None) -> dict[str, int]:
    """Lines of every in-scope file git lists (tracked, or new and not ignored) that exists on disk."""
    root = root or ROOT
    return {p: count_lines(root / p) for p in tracked(root) if (root / p).is_file()}


def kinds() -> str:
    return ", ".join(LIMITS)


def at_base(root: Path, base: str, now: Mapping[str, int]) -> dict[str, int]:
    over = [p for p, n in now.items() if n > line_limit(p)]
    if not over:
        return {}
    source = ratchet_base.sources(root, base)
    found = ratchet_base.texts(root, base, (source.get(p, p) for p in over))
    out = {}
    for p in over:
        text = found.get(source.get(p, p))
        if text is not None:
            out[p] = ratchet_base.line_count(text)
    grew = [p for p in out if now[p] > out[p] and (root / check_ruff.CONFIG).is_file()]
    try:
        for p in check_ruff.format_scope(root, [str(root / p) for p in grew]) if grew else []:
            out[p] = max(out[p], ratchet_base.line_count(check_ruff.fixed_text(root, p, found[source.get(p, p)])))
    except (check_ruff.RuffSetupError, check_ruff.RuffError) as e:
        raise SizeError(f"cannot measure the base of {', '.join(grew)} as check_ruff --fix writes it: {e}") from e
    return out


def problems(now: Mapping[str, int], base: Mapping[str, int]) -> list[Problem]:
    out = []
    for path, lines in sorted(now.items()):
        limit = line_limit(path)
        was = base.get(path)
        if lines <= max(limit, was or 0):
            continue
        if was is None or was <= limit:
            out.append(Problem(path, f"{lines} lines, over its {limit}-line limit: split it"))
        else:
            out.append(
                Problem(
                    path,
                    f"grew from {was} to {lines} lines; a file over its {limit}-line limit may "
                    f"shrink or stay, never grow: split it",
                )
            )
    return out


def warnings(now: Mapping[str, int]) -> list[Problem]:
    out = []
    for path, lines in sorted(now.items()):
        limit = line_limit(path)
        if warn_at(limit) <= lines <= limit:
            out.append(
                Problem(
                    path,
                    f"{lines} lines, at {lines * 100 // limit} percent of its {limit}-line limit; "
                    f"over {limit} it fails: split it first",
                )
            )
    return out


def limits_text() -> str:
    return ", ".join(f"{suffix} {limit}" for suffix, limit in LIMITS.items())


def main(argv: list[str]) -> int:
    argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0]).parse_args(argv)
    try:
        base = ratchet_base.resolve(ROOT)
        now = measure()
        left = problems(now, at_base(ROOT, base, now))
    except (SizeError, ratchet_base.BaseError) as e:
        print(f"check_py_sizes: {e}", file=sys.stderr)
        return 2
    for w in warnings(now):
        print(f"check_py_sizes: WARNING: {w.path}: {w.text}")
    if left:
        print(f"check_py_sizes: {len(left)} problem(s) with files over their line limit ({limits_text()}):")
        for p in left:
            print(f"  {p.path}: {p.text}")
        return 1
    over = sum(1 for p, n in now.items() if n > line_limit(p))
    print(f"check_py_sizes: no file over its line limit ({limits_text()}) grew since {base[:12]} ({over} over)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
