#!/usr/bin/env hart-python
from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

import ratchet_base  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SCAN_GLOBS = (
    "www/**",
    "jmri/build/anyrail/levels_page.py",
    "factory/repo/*pipeline_map*",
)
# why: www/admin/admin-tokens.css is the one file holding the Headquarters pages' colour values (named tokens, light and dark); the pages are scanned
EXCLUDED = (
    "www/scripts/share_card_recipes/",
    "www/scripts/tests/",
    "www/google542f49f1175c633f.html",
    "www/admin/admin-tokens.css",
    # why: temporary hand-made pages, owner will remove them
    "www/agents/",
    "www/option/",
    "www/grades/",
)
MARKER = "colour-ok"
HINT = "use a token from www/css/ops.css (e.g. var(--status-danger)); a fixed lamp colour gets `colour-ok` on its line"

LITERAL = re.compile(r"(?<![\w&/])#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(")
COMMENT = re.compile(r"/\*.*?\*/", re.S)
TOKEN_DEF = re.compile(r"--[\w-]+\s*:[^;{}]*;?")
DECL_VALUE = re.compile(r"[\w-]+\s*:\s*([^;{}]+)")
STYLE_BLOCK = re.compile(r"<style[^>]*>(.*?)</style>", re.S)
SVG_ATTR = re.compile(r"""\b(?:fill|stroke|stop-color|flood-color|lighting-color)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
STYLE_ATTR = re.compile(r"""\sstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""")


class CheckError(Exception):
    pass


class Problem(NamedTuple):
    path: str
    was: int
    now: int


def in_scope(path: str) -> bool:
    return (
        path.endswith((".css", ".html", ".py", ".js"))
        and not path.startswith(EXCLUDED)
        and "node_modules" not in path.split("/")[:-1]
    )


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
        raise CheckError(f"git ls-files could not run: {e}") from e
    if done.returncode != 0:
        raise CheckError(f"git ls-files failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    return sorted({p for p in done.stdout.split("\0") if p and in_scope(p)})


def drop_print(css: str) -> str:
    out, at = [], 0
    for m in re.finditer(r"@media[^{]*\bprint\b[^{]*\{", css):
        if m.start() < at:
            continue
        depth, i = 1, m.end()
        while i < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[at : m.start()])
        at = i
    out.append(css[at:])
    return "".join(out)


def count_css(css: str) -> int:
    css = "\n".join(line for line in css.split("\n") if MARKER not in line)
    css = TOKEN_DEF.sub("", drop_print(COMMENT.sub("", css)))
    return sum(len(LITERAL.findall(v)) for v in DECL_VALUE.findall(css))


def count_svg_attrs(text: str) -> int:
    kept = "\n".join(line for line in text.split("\n") if MARKER not in line)
    return sum(len(LITERAL.findall(a or b)) for a, b in SVG_ATTR.findall(kept))


def count_text(path: str, text: str) -> int:
    if path.endswith(".css"):
        return count_css(text)
    if path.endswith(".html"):
        blocks = sum(count_css(b) for b in STYLE_BLOCK.findall(text))
        attrs = sum(count_css(a or b) for a, b in STYLE_ATTR.findall(STYLE_BLOCK.sub("", text)))
        return blocks + attrs + count_svg_attrs(text)
    return (count_css(text) if "{" in text else 0) + count_svg_attrs(text)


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
        print("usage: " + Path(__file__).name + " (no arguments)", file=sys.stderr)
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
    print(
        f"check_colour_literals: no file gained colour literals since {base[:12]} ({sum(now.values())} left in "
        f"{sum(1 for n in now.values() if n)} files)"
    )
    return 0


def run_step(argv: list[str]) -> int:
    import check_token_contrast  # why: a script of this folder, run here so one step holds both checks

    return int(max(main(argv), check_token_contrast.main(argv)))


if __name__ == "__main__":
    sys.exit(run_step(sys.argv[1:]))
