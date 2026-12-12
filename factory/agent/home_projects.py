#!/usr/bin/env hart-python
"""make home-projects: write wiki/home.md's Active projects line from the project pages (clean-merges, CM-5b)."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.find_root(__file__)
hartlib.root.use("factory/repo", root=ROOT)
import orient_pages  # noqa: E402

HOME = Path("wiki/home.md")
PROJECTS = Path("wiki/projects")
ACTIVE = "**Active projects:**"
SEP = " · "
FIX = "make home-projects"
H1 = re.compile(r"^#\s+(.+?)\s*$")
DATED = re.compile(r"^(.*?)\s*\((\d{4}-\d{2}-\d{2})\)$")


class HomeError(Exception):
    pass


def title(slug: str, text: str) -> tuple[str, str]:
    for line in text.splitlines():
        if m := H1.match(line):
            if d := DATED.match(m.group(1)):
                return d.group(1), d.group(2)
            return m.group(1), ""
    return slug, ""


def links(root: Path = ROOT) -> list[str]:
    found = []
    for path in sorted((root / PROJECTS).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if orient_pages.parse_page(path.name, text).status != "active":
            continue
        name, day = title(path.stem, text)
        found.append((day or "9999-99-99", path.stem, f"[{name}](projects/{path.name})"))
    return [link for _, _, link in sorted(found)]


def line(root: Path = ROOT) -> str:
    return f"{ACTIVE} {SEP.join(links(root)) or 'none'}"


def rewritten(text: str, new: str) -> str:
    lines = text.splitlines(keepends=True)
    for i, old in enumerate(lines):
        if old.startswith(ACTIVE):
            body = old.rstrip("\r\n")
            tail = body[len(body.rstrip()) :]  # why: two trailing spaces are a Markdown line break; keep them
            lines[i] = new + tail + old[len(body) :]
            return "".join(lines)
    raise HomeError(f"{HOME} has no line starting {ACTIVE}")


def write(root: Path = ROOT) -> bool:
    home = root / HOME
    if not home.is_file():
        return False
    old = home.read_text(encoding="utf-8")
    new = rewritten(old, line(root))
    if new != old:
        home.write_text(new, encoding="utf-8")
    return new != old


def check(root: Path = ROOT) -> list[str]:
    home = root / HOME
    try:
        text = home.read_text(encoding="utf-8")
        want = rewritten(text, line(root))
    except (OSError, HomeError) as err:
        return [f"{HOME}: {err}"]
    if want == text:
        return []
    have = next(ln.rstrip() for ln in text.splitlines() if ln.startswith(ACTIVE))
    return [
        f"{HOME}'s Active projects line does not match the wiki/projects pages whose Status is active: run {FIX}",
        f"  have: {have}",
        f"  want: {line(root)}",
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="fail when the line is out of date; write nothing")
    args = ap.parse_args(argv)
    if args.check:
        problems = check(ROOT)
        for p in problems:
            print(p, file=sys.stderr)
        return 1 if problems else 0
    try:
        changed = write(ROOT)
    except HomeError as err:
        print(f"home-projects: {err}", file=sys.stderr)
        return 2
    print(f"{HOME}: Active projects line " + ("rewritten" if changed else "already current"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
