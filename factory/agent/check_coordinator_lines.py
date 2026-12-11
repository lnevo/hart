#!/usr/bin/env hart-python
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo", "factory/audit")
import check_goal_lines  # noqa: E402
import orient_pages  # noqa: E402
from ratchet_base import BaseError, changed, resolve  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PROJECTS = ROOT / "wiki" / "projects"


class Finding(NamedTuple):
    page: str
    text: str


STRAY = "not directly under the Status line"
# why: the old form of the Lead line (multi-lead.md); no reader takes it any more, so it is refused, not read
OLD_FORM = re.compile(r"^\s*(?:[-*+>]\s*)*(?:\*\*|__)?Coordinator\s*(?::|(?:\*\*|__)\s*:)")
OLD_HINT = f"an old Coordinator line, which nothing reads; write {orient_pages.LEAD_FORMAT}"


def fix_hint(page: orient_pages.Page, slug: str, msg: str) -> str:
    if STRAY in msg:  # why: make close-project removes only the Lead line under the Status line
        return "delete the line by hand"
    if page.status == "done":
        return f"run make close-project PROJECT={slug}"
    if page.status != "active":
        return "remove the Lead line, or set the Status back to active"
    return f"the form is: {orient_pages.LEAD_FORMAT}"


def findings(projects: Path = PROJECTS) -> list[Finding]:
    out = []
    for path in sorted(projects.glob("*.md")):
        rel = f"wiki/projects/{path.name}"
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            out.append(Finding(rel, f"{rel}: cannot read the page: {exc}"))
            continue
        page = orient_pages.parse_page(path.name, text)
        out += [
            Finding(rel, f"{rel}:{no}: {OLD_HINT}")
            for no, ln in orient_pages.readable_lines(text)
            if OLD_FORM.match(ln)
        ]
        for no, msg in page.queue_problems:
            hint = fix_hint(page, path.stem, msg)
            out.append(Finding(rel, f"{rel}:{no}: {msg}; {hint}" if hint not in msg else f"{rel}:{no}: {msg}"))
    return out


def report(found: list[Finding], touched: set[str]) -> int:
    # why: a bad page already on main warns only, so it cannot stop every other branch's checks at once
    failed = [f for f in found if f.page in touched]
    for f in found:
        print(f"FAIL {f.text}" if f in failed else f"warning: {f.text}", file=sys.stderr)
    print(f"check_coordinator_lines: {len(failed)} problem(s) on changed pages, {len(found) - len(failed)} warning(s)")
    return 1 if failed else 0


def main(root: Path = ROOT) -> int:
    goals = check_goal_lines.findings(root / "wiki" / "projects")
    for line in goals:
        print(f"warning: {line}")
    print(f"check_goal_lines: {len(goals)} warning(s); never fails")
    found = findings(root / "wiki" / "projects")
    try:
        touched = set(changed(root, resolve(root), "wiki/projects")) if found else set()
    except BaseError as err:
        print(f"FAIL {err}", file=sys.stderr)
        return 2
    return report(found, touched)


if __name__ == "__main__":
    sys.exit(main())
