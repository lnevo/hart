#!/usr/bin/env hart-python
"""make close-project: a done project drops its Lead line, ETAs and home link (wiki/projects/ux-eight.md, U-L7)."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo", root=hartlib.root.find_root(__file__))
import agent_outcomes  # noqa: E402
import events  # noqa: E402
import home_projects  # noqa: E402
import lanes  # noqa: E402
import orient_pages  # noqa: E402

# why: a lesson becomes a lane or a PR, not a new prose rule (R42; wiki/projects/process-reset.md, "each fix a lane")
# why: owner D1213-8412: a retro is asked only on a missed definition of done, an incident or an owner ask, with at
# most 3 fixes; every other lesson is a line in wiki/lessons.md, reviewed monthly (D1213-6e87), never a loose end
RETRO_WHY = ("miss", "incident", "owner")
MAX_FIXES = 3
LESSONS = "wiki/lessons.md"
RETRO = re.compile(r"^##\s+Retro\b")
NEXT_SECTION = re.compile(r"^##\s")
PART = re.compile(r"^\s*(?:[-*]\s+)?(?:#+\s+)?\**What (worked|to fix)\b[^:\n]*:\**[ \t]*(.*)$", re.I)
BULLET = re.compile(r"^\s*[-*]\s+(\S.*)$")
FIX_IDS = re.compile(r"\b[A-Z][A-Z0-9]*-L\d+[a-z]?\b|#\d+\b", re.I)
# why: "none" counts only as the whole item or after a label ("Nothing else: none."), not inside a sentence
FIX_NONE = re.compile(r"^(?:[^:]*:\s*)?none\.?$", re.I)
PLACEHOLDER = re.compile(r"<[^<>\n]+>")
TEMPLATE = """## Retro

Agent outcomes: <the outcomes line above>

What worked:

- <what to keep doing>

What to fix, at most 3, each a lane, a PR or none:

- <lane id such as P-L52, or #1234, or the one word none>: <what goes wrong and what the lane changes>
"""


def retro_parts(text: str) -> dict[str, list[str]] | None:
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if RETRO.match(ln)), None)
    if start is None:
        return None
    parts: dict[str, list[str]] = {"worked": [], "to fix": []}
    part = None
    for line in lines[start + 1 :]:
        # why: PART first, so "## What worked:" is a part of the retro, not the next section
        if found := PART.match(line):
            part = found[1].lower()
            if found[2].strip():  # why: "- What worked: lanes went through the workflow" is one item on its own line
                parts[part].append(found[2].strip())
        elif part and (bullet := BULLET.match(line)):
            parts[part].append(bullet[1])
        elif NEXT_SECTION.match(line):
            break
    return parts


def retro_problems(text: str) -> list[str]:
    parts = retro_parts(text)
    if parts is None:
        return ["the page has no ## Retro section"]
    problems = []
    if not parts["worked"]:
        problems.append('"What worked:" has no bullet')
    if not parts["to fix"]:
        problems.append('"What to fix:" has no bullet (write "- none" when nothing needs fixing)')
    # why: the printed template must not pass as a retro
    problems += [
        f"a bullet still holds a template placeholder: {item[:80]}"
        for item in parts["worked"] + parts["to fix"]
        if PLACEHOLDER.search(item)
    ]
    problems += [
        f'"What to fix" names no lane id, PR (#N) or "none": {item[:80]}'
        for item in parts["to fix"]
        if not (FIX_IDS.search(item) or FIX_NONE.match(item.strip()))
    ]
    fixes = [item for item in parts["to fix"] if not FIX_NONE.match(item.strip())]
    if len(fixes) > MAX_FIXES:
        problems.append(f'"What to fix" has {len(fixes)} fixes; keep at most {MAX_FIXES} and put the rest in {LESSONS}')
    return problems


def first_day(slug: str, root: Path) -> date | None:
    page = (lanes.PROJECTS / f"{slug}.md").as_posix()
    argv = ["git", "-C", str(root), "log", "--diff-filter=A", "--format=%as", "--", page]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=30)
        return date.fromisoformat(done.stdout.split()[-1]) if done.returncode == 0 and done.stdout.split() else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def outcomes_text(slug: str, root: Path, today: date) -> str:
    start = first_day(slug, root)
    days = (today - start).days + 1 if start and start <= today else agent_outcomes.DAYS
    span = (
        f"{slug}'s span, {start:%Y-%m-%d} (page added) to {today:%Y-%m-%d}"
        if start and start <= today
        else f"the last {days} days; the page's start is not in git, and the outcomes count every project"
    )
    out = agent_outcomes.collect(today=today, days=days)
    return (
        f"Agent outcomes for {span} (factory/agent/agent_outcomes.py counts by time, not by project):\n"
        f"  {agent_outcomes.measured_text(out)}"
    )


Outcomes = Callable[[str, Path, date], str]


def closed_text(text: str, day: date) -> str:
    page = orient_pages.parse_page("page.md", text)
    if page.status_line is None:
        raise lanes.LaneError("the page has no Status line to mark done")
    lines = text.splitlines(keepends=True)
    if page.status != "done":
        end = "\n" if lines[page.status_line - 1].endswith("\n") else ""
        lines[page.status_line - 1] = f"Status: done ({day:%Y-%m-%d}){end}"
    # why: a done page has no lead (orient_pages); the lines directly under Status hold its Lead line
    under = page.status_line
    while under < len(lines) and (
        orient_pages.CLAIM_LIKE.match(lines[under]) or orient_pages.LEAD_LIKE.match(lines[under])
    ):
        under += 1
    keep = lines[: page.status_line] + [
        ln for ln in lines[page.status_line : under] if not orient_pages.LEAD_LIKE.match(ln)
    ]
    return "".join(keep + lines[under:])


HOME = home_projects.HOME


def close(
    slug: str,
    root: Path = lanes.ROOT,
    now: datetime | None = None,
    outcomes: Outcomes = outcomes_text,
    retro: str = "",
) -> list[str]:
    if lanes.main_checkout(root):
        raise lanes.LaneError(
            "the main checkout is read-only: run make close-project in a worktree (make wt TOPIC=...)"
        )
    now = now or events.now()
    path = root / lanes.PROJECTS / f"{slug}.md"
    text = lanes.page_text(slug, root)
    # why: a page already done was closed before the retro rule; it is left as it is. With no RETRO= reason a retro
    # the page holds anyway is still checked; a page without one closes
    asked = bool(retro) or retro_parts(text) is not None
    if orient_pages.parse_page("page.md", text).status != "done" and asked and (problems := retro_problems(text)):
        print(outcomes(slug, root, now.date()), file=sys.stderr)
        raise lanes.LaneError(
            f"{lanes.PROJECTS}/{slug}.md needs a retro before it closes: "
            + "; ".join(problems)
            + ".\nEach fix names a lane id, a PR (#N) or none, so a lesson becomes work rather than a rule (R42). "
            + "Paste this at the end of the page, fill it in from the outcomes above, and run make close-project again:\n\n"
            + TEMPLATE
        )
    new = closed_text(text, now.date())
    try:  # why: the event first, so the page never says done while the portal still shows the project's ETAs
        events.append("project", f"{slug} done", at=now, project=slug, status="done")
    except OSError as err:
        raise lanes.LaneError(f"the project event was not logged, so nothing changed: {err}") from err
    if new != text:
        path.write_text(new, encoding="utf-8")
    try:  # why: clean-merges CM-5b; the Active projects line is generated from the pages' Status lines
        home_changed = home_projects.write(root)
    except home_projects.HomeError as err:
        raise lanes.LaneError(f"the page is closed but {HOME} was not rewritten: {err}") from err
    return [
        f"{slug}: done; its ETAs ended",
        *(
            []
            if asked
            else [f"  no retro asked (RETRO= miss, incident or owner asks for one): lessons go in {LESSONS}"]
        ),
        f"  {lanes.PROJECTS}/{slug}.md: "
        + (
            "Status done, no Lead line; it ships with this worktree's PR"
            if new != text
            else "already done with no Lead line"
        ),
        f"  {HOME}: "
        + ("Active projects line rewritten from the pages" if home_changed else "Active projects line already current"),
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("project", help="the wiki/projects page slug")
    ap.add_argument(
        "--retro",
        choices=RETRO_WHY,
        default="",
        help="why a retro is asked: a missed definition of done, an incident or the owner's ask",
    )
    args = ap.parse_args(argv)
    try:
        lines = close(lanes.require_project(args.project), retro=args.retro)
    except lanes.LaneError as err:
        print(f"close-project: {err}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
