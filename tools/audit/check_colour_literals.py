#!/usr/bin/env python3
"""Fail when a change adds colour literals (hex, rgb, rgba, hsl, hsla) where a token from www/css/ops.css belongs.

Counted per file, against the base commit (tools/audit/ratchet_base.py: CHECK_BASE, else the merge base with
origin/main; exit 2 when neither resolves). A file fails when its count rose and the total rose too. No ledger.

Where it looks: the values of CSS declarations in www/**/*.css, in the <style> blocks and style="" attributes of
www/**/*.html, and in the page generators (SCAN below). What it leaves out:

* token definitions (custom properties: `--name: #fff;`), which is where a colour belongs;
* rules inside `@media print`;
* a line with the word `colour-ok` in it (a signal lamp or other fixed colour; say which in the comment);
* www/scripts/share_card_recipes/ (fixed-look images), tests, and the Google verification file.

    python3 tools/audit/check_colour_literals.py      check (exit 1 on a rise, 2 when it cannot run)
"""
from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

import ratchet_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# What it reads, as git globs; the step's quiet_inputs in tools/pipeline/checks.toml are these.
SCAN_GLOBS = (
    "www/**/*.css", "www/**/*.html",
    "www/scripts/*.py", "www/scripts/*.js",  # page generators
    "tools/anyrail/levels_page.py", "tools/ops/build_pipeline_map.py", "tools/ops/pipeline_map_page.html",
    "tools/ops/pipeline_map_view*.js",
)
EXCLUDED = ("www/scripts/share_card_recipes/", "www/scripts/tests/", "www/google542f49f1175c633f.html")
MARKER = "colour-ok"
HINT = "use a token from www/css/ops.css (e.g. var(--status-danger)); a fixed lamp colour gets `colour-ok` on its line"

LITERAL = re.compile(r"(?<![\w&/])#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(")
COMMENT = re.compile(r"/\*.*?\*/", re.S)
TOKEN_DEF = re.compile(r"--[\w-]+\s*:[^;{}]*;?")
DECL_VALUE = re.compile(r"[\w-]+\s*:\s*([^;{}]+)")
STYLE_BLOCK = re.compile(r"<style[^>]*>(.*?)</style>", re.S)
STYLE_ATTR = re.compile(r"""\sstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""")


class CheckError(Exception):
    """The check cannot run: git failed."""


class Problem(NamedTuple):  # a NamedTuple, not a dataclass: tests load this file by path
    path: str
    was: int
    now: int


def in_scope(path: str) -> bool:
    return not path.startswith(EXCLUDED) and "node_modules" not in path.split("/")[:-1]


def tracked(root: Path | None = None) -> list[str]:
    root = root or ROOT
    try:
        done = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
                               *(f":(glob){g}" for g in SCAN_GLOBS)],
                              cwd=root, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise CheckError(f"git ls-files could not run: {e}") from e
    if done.returncode != 0:
        raise CheckError(f"git ls-files failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    return sorted({p for p in done.stdout.split("\0") if p and in_scope(p)})


def drop_print(css: str) -> str:
    """css without its `@media print { ... }` blocks (braces matched)."""
    out, at = [], 0
    for m in re.finditer(r"@media[^{]*\bprint\b[^{]*\{", css):
        if m.start() < at:
            continue
        depth, i = 1, m.end()
        while i < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[at:m.start()])
        at = i
    out.append(css[at:])
    return "".join(out)


def count_css(css: str) -> int:
    """Literals in the values of css declarations, outside token definitions, print rules and marked lines."""
    css = "\n".join(line for line in css.split("\n") if MARKER not in line)
    css = TOKEN_DEF.sub("", drop_print(COMMENT.sub("", css)))
    return sum(len(LITERAL.findall(v)) for v in DECL_VALUE.findall(css))


def count_text(path: str, text: str) -> int:
    if path.endswith(".css"):
        return count_css(text)
    if path.endswith(".html"):
        blocks = sum(count_css(b) for b in STYLE_BLOCK.findall(text))
        attrs = sum(count_css(a or b) for a, b in STYLE_ATTR.findall(STYLE_BLOCK.sub("", text)))
        return blocks + attrs
    # a generator: its CSS sits in strings, so count the whole text
    return count_css(text) if "{" in text else 0


def measure(root: Path | None = None) -> dict[str, int]:
    root = root or ROOT
    out = {}
    for p in tracked(root):
        f = root / p
        if f.is_file():
            out[p] = count_text(p, f.read_text(encoding="utf-8", errors="replace"))
    return out


def at_base(root: Path, base: str, now: Mapping[str, int]) -> dict[str, int]:
    source = ratchet_base.sources(root, base)
    found = ratchet_base.texts(root, base, (source.get(p, p) for p in now))
    return {p: count_text(p, t) for p in now if (t := found.get(source.get(p, p))) is not None}


def problems(now: Mapping[str, int], base: Mapping[str, int]) -> list[Problem]:
    return [Problem(p, was, n) for p, (was, n) in ratchet_base.rises(now, base).items()]


def main(argv: list[str]) -> int:
    if argv:
        print(__doc__)
        return 2
    try:
        base = ratchet_base.resolve(ROOT)
        now = measure()
        left = problems(now, at_base(ROOT, base, now))
    except (CheckError, ratchet_base.BaseError) as e:
        print(f"check_colour_literals: {e}", file=sys.stderr)
        return 2
    if left:
        print(f"check_colour_literals: {len(left)} file(s) gained colour literals since {base[:12]}: {HINT}")
        for p in left:
            print(f"  {p.path}: {p.was} -> {p.now}")
        return 1
    print(f"check_colour_literals: no file gained colour literals since {base[:12]} ({sum(now.values())} left in "
          f"{sum(1 for n in now.values() if n)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
