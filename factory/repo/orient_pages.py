"""The Markdown half of factory/repo/orient.py: the Claimed and Lead lines' forms, and reading a project page's
Status, Claimed and Lead lines (the old Coordinator form too) outside code fences and HTML comments (parse_page). orient.py imports it from their shared folder;
it imports nothing of the repo."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

STATUS = re.compile(r"^Status:\s*(\S.*)$")
CLAIM = re.compile(
    r"^Claimed: (?P<branch>[^,\s]+), (?P<path>[^,]+?), since (?P<since>\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s*$"
)
# Anything that looks like a Claimed line, in a list, a quote or bold, so a near miss is reported, not skipped.
CLAIM_LIKE = re.compile(r"^\s*(?:[-*+>]\s*)*(?:\*\*|__)?Claimed\s*(?::|(?:\*\*|__)\s*:)")
BRANCH = re.compile(r"^(?!/)(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]+(?<![/.])$")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
FORMAT = "Claimed: <branch>, <absolute worktree path>, since YYYY-MM-DD HH:MM"
# The project's lead (the coordinate skill): a Lead line in the run directly under an active Status line. The old
# word Coordinator reads the same until no page carries it (wiki/projects/multi-lead.md, ML-L1); writers write Lead.
LEAD = re.compile(r"^(?:Lead|Coordinator): (?P<name>[^,]+?), since (?P<since>\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s*$")
LEAD_LIKE = re.compile(r"^\s*(?:[-*+>]\s*)*(?:\*\*|__)?(?:Lead|Coordinator)\s*(?::|(?:\*\*|__)\s*:)")
LEAD_FORMAT = "Lead: <session name>, since YYYY-MM-DD HH:MM"


@dataclass(frozen=True)
class Claim:
    page: str  # file name in wiki/projects/
    line: int
    branch: str
    path: str  # as written
    since: str


@dataclass(frozen=True)
class Coordinator:
    page: str  # file name in wiki/projects/
    line: int
    name: str
    since: str


@dataclass
class Page:
    status: str | None  # first word of the Status line, lower case; None when the page has none
    status_line: int | None  # 1-based
    claims: list[Claim] = field(default_factory=list)
    problems: list[tuple[int, str]] = field(default_factory=list)
    coordinators: list[Coordinator] = field(default_factory=list)
    queue_problems: list[tuple[int, str]] = field(default_factory=list)  # Lead lines that name no lead


# ---------------------------------------------------------------- Markdown


def readable_lines(text: str) -> Iterator[tuple[int, str]]:
    """Yield (line number, text) for every line outside code fences, with HTML comments cut out (a line wholly
    inside a comment yields ""). Fenced lines are not yielded, so callers judge adjacency by line number."""
    fence: str | None = None
    in_comment = False
    for no, line in enumerate(text.splitlines(), 1):
        if fence:
            m = FENCE.match(line)
            if (
                m
                and m.group(1)[0] == fence[0]
                and len(m.group(1)) >= len(fence)
                and not line.strip()[len(m.group(1)) :].strip()
            ):
                fence = None
            continue
        if not in_comment:
            m = FENCE.match(line)
            if m:
                fence = m.group(1)
                continue
        out, rest = "", line
        while rest:
            if in_comment:
                end = rest.find("-->")
                rest, in_comment = ("", True) if end < 0 else (rest[end + 3 :], False)
            else:
                start = comment_start(rest)
                if start < 0:
                    out, rest = out + rest, ""
                else:
                    out, rest, in_comment = out + rest[:start], rest[start + 4 :], True
        yield no, out


CODE_SPAN = re.compile(r"(`+)(?:.*?[^`])?\1(?!`)")


def comment_start(text: str) -> int:
    """Where an HTML comment opens in text, or -1; a `<!--` inside a backtick code span does not count."""
    pos = 0
    while True:
        start = text.find("<!--", pos)
        tick = text.find("`", pos)
        if start < 0 or tick < 0 or start < tick:
            return start
        span = CODE_SPAN.match(text, tick)
        if span is None:  # an unclosed backtick run is literal text
            run = text[tick:]
            pos = tick + len(run) - len(run.lstrip("`"))
        else:
            pos = span.end()


def parse_page(name: str, text: str) -> Page:
    """The page's Status, its Claimed lines and its Lead lines, with a problem for each Claimed line that is
    malformed or not directly under the Status line, and for claims on a page that is not active; Lead lines
    get the same checks, in queue_problems."""
    lines = list(readable_lines(text))
    page = Page(None, None)
    under = set()  # line numbers directly under the Status line (the run of Claimed lines that follows it)
    for i, (no, line) in enumerate(lines):
        m = STATUS.match(line)
        if m and page.status is None:
            page.status, page.status_line = m.group(1).split()[0].lower(), no
            j = i + 1
            while (
                j < len(lines)
                and lines[j][0] == lines[j - 1][0] + 1
                and (CLAIM_LIKE.match(lines[j][1]) or LEAD_LIKE.match(lines[j][1]))
            ):
                under.add(lines[j][0])
                j += 1
    for no, line in lines:
        if LEAD_LIKE.match(line):
            coordinator_line(page, name, no, line, no in under)
            continue
        if not CLAIM_LIKE.match(line):
            continue
        if no not in under:
            page.problems.append((no, "Claimed line not directly under the Status line"))
            continue
        m = CLAIM.match(line)
        if not m:
            page.problems.append((no, f"malformed Claimed line; the form is: {FORMAT}"))
            continue
        problem = claim_problem(m.group("branch"), m.group("path"), m.group("since"))
        if problem:
            page.problems.append((no, problem))
            continue
        page.claims.append(Claim(name, no, m.group("branch"), m.group("path"), m.group("since")))
    if page.claims and page.status != "active":
        page.problems.append(
            (page.status_line or 0, f"claimed, but the page's Status is {page.status or 'missing'}, not active")
        )
    if page.coordinators and page.status != "active":
        for c in page.coordinators:
            page.queue_problems.append(
                (
                    c.line,
                    f"Lead {c.name} on a page whose Status is "
                    f"{page.status or 'missing'}, not active: it leads nothing; remove it",
                )
            )
        page.coordinators = []
    return page


def coordinator_line(page: Page, name: str, no: int, line: str, under_status: bool) -> None:
    """Add a Lead line (or an old Coordinator line) to the page, or its problem."""
    if not under_status:
        page.queue_problems.append((no, "Lead line not directly under the Status line"))
        return
    m = LEAD.match(line)
    if not m:
        page.queue_problems.append((no, f"malformed Lead line; the form is: {LEAD_FORMAT}"))
        return
    try:
        datetime.strptime(m.group("since"), "%Y-%m-%d %H:%M")
    except ValueError:
        page.queue_problems.append((no, f"Lead's time {m.group('since')!r} is not a real date and time"))
        return
    page.coordinators.append(Coordinator(name, no, m.group("name").strip(), m.group("since")))


def claim_problem(branch: str, path: str, since: str) -> str | None:
    """Why a parsed claim is not valid, or None."""
    if not BRANCH.match(branch):
        return f"claim names an invalid branch {branch!r}"
    if not os.path.isabs(path):
        return f"claim's worktree path {path!r} is not absolute"
    try:
        datetime.strptime(since, "%Y-%m-%d %H:%M")
    except ValueError:
        return f"claim's time {since!r} is not a real date and time"
    return None


def queue_holders(
    folders: list[tuple[Path, str]], closed: Callable[[set[str], dict[str, str | None]], tuple[set[str], str]]
) -> tuple[list[Coordinator], list[str]]:
    """The leads of the pages in folders (the main checkout's first), each once and none from a worktree copy of a
    page main has closed, by page; then the warning lines, one for each active page on main with no lead."""
    held: list[tuple[int, Coordinator]] = []
    main_status: dict[str, str | None] = {}
    problems: list[tuple[int, str, tuple[str, int, str], str]] = []
    for i, (folder, label) in enumerate(folders):
        if not folder.is_dir():
            continue
        for page_path in sorted(folder.glob("*.md")):
            try:
                page = parse_page(page_path.name, page_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
            if i == 0:
                main_status[page_path.name] = page.status
            held += [(i, c) for c in page.coordinators]
            problems += [
                (
                    i,
                    page_path.name,
                    (page_path.name, no, msg),
                    f"  warning: wiki/projects/{page_path.name}:{no} in {label}: {msg}",
                )
                for no, msg in page.queue_problems
            ]
    names = {c.page for i, c in held if i} | {name for i, name, _, _ in problems if i}
    shut, problem = closed(names, main_status) if names else (set(), "")
    found: dict[tuple[str, str, str], Coordinator] = {}
    for i, c in held:
        if i == 0 or c.page not in shut:
            found.setdefault((c.page, c.name, c.since), c)
    warnings: dict[tuple[str, int, str], str] = {}
    for i, name, key, text in problems:
        if i == 0 or name not in shut:
            warnings.setdefault(key, text)
    led = {c.page for c in found.values()}
    # why: with one lead per project an active page with nobody on it is that page's warning, not a merge stop
    lone = [
        f"  warning: wiki/projects/{name} is active with no Lead line; make takeover PROJECT={name[:-3]}"
        for name, status in sorted(main_status.items())
        if status == "active" and name not in led
    ]
    return sorted(found.values(), key=lambda c: (c.page, c.since)), list(warnings.values()) + lone + (
        [problem] if problem else []
    )


def closed_pages(
    names: set[str], main_status: dict[str, str | None], listing: Callable[[], str], show: Callable[[str], str]
) -> set[str]:
    shut: set[str] = set()
    listed: set[str] | None = None
    for name in sorted(n for n in names if main_status.get(n) != "active"):
        listed = set(listing().splitlines()) if listed is None else listed
        path = f"wiki/projects/{name}"
        if path in listed and parse_page(name, show(path)).status == "active":
            continue
        if name in main_status or path in listed or f"archive/history/{path}" in listed:
            shut.add(name)
    return shut
