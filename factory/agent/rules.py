#!/usr/bin/env hart-python
"""make rules: the active rulings that apply to files or a domain (wiki/projects/repo-trim.md, D1 and D2)."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit", "factory/pipeline")
import check_rulings as CR  # noqa: E402
import manifest_base  # noqa: E402
import portal_inputs  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def matches(glob: str, files: Sequence[str], where: CR.Domains) -> bool:
    rx = manifest_base.glob_regex(glob)
    for f in files:
        if rx.fullmatch(f):
            return True
        # why: FILE= may name a folder; a glob that matches a tracked file below it applies to the folder
        below = f + "/"
        if any(p.startswith(below) and rx.fullmatch(p) for p in where.tracked):
            return True
    return False


def applies(row: dict, files: Sequence[str], domain: str | None, where: CR.Domains) -> bool:
    scope = row.get("scope")
    if scope in CR.WIDE:
        return True
    hit = any(matches(g, files, where) for g in CR.globs(row)) if files else False
    return hit or (domain is not None and any(domain in where.of(g) for g in CR.globs(row)))


def checkouts(root: Path) -> list[str]:
    found = [os.path.realpath(root)]
    try:
        common = portal_inputs.git_lines(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    except (portal_inputs.ChangedFilesError, OSError):
        common = []
    found += [os.path.realpath(Path(c).parent) for c in common[:1]]
    # why: a worktree sits inside the main checkout, so the longer root must claim its paths first
    return sorted(set(found), key=len, reverse=True)


def relative(raw: str, cwd: Path, bases: Sequence[str]) -> str | None:
    path = Path(raw.strip())
    full = os.path.realpath(path if path.is_absolute() else cwd / path)
    for base in bases:
        if full == base or full.startswith(base + os.sep):
            return Path(os.path.relpath(full, base)).as_posix()
    return None


def files_in(raw: Sequence[str], root: Path, cwd: Path, where: CR.Domains) -> list[str]:
    bases, out = checkouts(root), []
    for item in (f for f in raw if f.strip()):
        rel = relative(item, cwd, bases)
        if rel is None or rel == ".":
            print(f"make rules: FILE {item} is outside the repo or is its root; skipped", file=sys.stderr)
            continue
        if not where.known(rel):
            print(f"make rules: FILE {rel} matches no tracked path; its globs are matched as written", file=sys.stderr)
        out.append(rel)
    return out


@dataclass(frozen=True)
class Ask:
    files: Sequence[str]
    domain: str | None
    show_all: bool
    cwd: Path


def report(root: Path, ask: Ask, out: TextIO) -> int:
    domain, show_all = ask.domain, ask.show_all
    try:
        text = (root / "wiki/rulings.toml").read_text(encoding="utf-8")
        rows, _ = CR.parse(text, CR.REGISTRY)
        where = CR.Domains(root)
    except (OSError, CR.RulingsError) as err:
        print(f"make rules: {err}", file=sys.stderr)
        return 1
    did = None
    if domain is not None:
        did = where.named(domain)
        if did is None:
            print(f"make rules: no domain {domain!r}; one of {', '.join(where.ids())}", file=sys.stderr)
            return 2
    files = files_in(ask.files, root, ask.cwd, where)
    picked = [r for r in rows if applies(r, files, did, where)]
    live = [r for r in picked if CR.active(r)]
    what = " ".join([*(f"FILE={f}" for f in files), *([f"DOMAIN={did}"] if did else [])]) or "the session"
    print(f"Rulings for {what}: {len(live)} active ({CR.REGISTRY} has the motive, enforcer and gap of each)", file=out)
    for r in live:
        print(f"- {r['id']} ({r.get('kind')}): {r.get('text')}", file=out)
    if show_all:
        sleeping = [str(r.get("id")) for r in picked if not CR.active(r)]
        print(f"Dormant (an enforcer or carried_by holds them): {' '.join(sleeping) or 'none'}", file=out)
    return 0


def main(
    argv: Sequence[str] | None = None, out: TextIO = sys.stdout, root: Path = ROOT, cwd: Path | None = None
) -> int:
    parser = argparse.ArgumentParser(description="The active rulings that apply to files or a domain.")
    parser.add_argument("--file", action="append", default=[], help="a path; repeat for more")
    parser.add_argument("--domain", help="a domain id or its label's first word (layout, site, control, ...)")
    parser.add_argument("--all", action="store_true", help="also list the dormant rows' ids")
    args = parser.parse_args(argv)
    # why: make passes FILE=, DOMAIN= and ALL= to the recipe's environment, which keeps the Makefile target one line
    env = os.environ if argv is None and not (args.file or args.domain or args.all) else {}
    files = args.file or env.get("FILE", "").split()
    domain = args.domain or env.get("DOMAIN") or None
    show_all = args.all or env.get("ALL", "") not in ("", "0")
    return report(root, Ask(files, domain, show_all, cwd or Path.cwd()), out)


if __name__ == "__main__":
    sys.exit(main())
