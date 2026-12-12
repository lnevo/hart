from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from orient_pages import BRANCH, Claim, parse_page

PROJECTS = Path("wiki/projects")
SCORES = Path("docs/report-cards/scores.json")  # the report cards' master; its `dashboards` feed the master page
DASHBOARD_LINE = re.compile(r"^Dashboard:(.*)$")
ARTIFACT_LINK = re.compile(r"https://claude\.ai/(?:code/)?artifact/[\w-]+")


class OrientError(Exception):
    """A failure that stops the run: the worktrees cannot be read, or a claim cannot be written."""


def same_path(a: str, b: str) -> bool:
    return os.path.realpath(os.path.normpath(a)) == os.path.realpath(os.path.normpath(b))


def unlisted_dashboards(root: Path) -> list[str]:
    """One line per `Dashboard:` link on an active project page that scores.json's dashboards do not list."""
    try:
        listed = {
            str(d.get("link", "")).rstrip("/").rsplit("/", 1)[-1]
            for d in json.loads((root / SCORES).read_text(encoding="utf-8")).get("dashboards", [])
        }
    except (OSError, ValueError, AttributeError) as err:
        return [f"{SCORES}: not read ({err}); dashboards on active pages not checked"]
    out = []
    for path in sorted((root / PROJECTS).glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if parse_page(path.name, text).status != "active":
            continue
        for line in text.splitlines():
            m = DASHBOARD_LINE.match(line)
            if m:
                out += [
                    f"{PROJECTS / path.name}: dashboard {url} is not in {SCORES} dashboards; add it "
                    "(dashboard skill, report-cards.md)"
                    for url in ARTIFACT_LINK.findall(m.group(1))
                    if url.rsplit("/", 1)[-1] not in listed
                ]  # by id: either link form names it
                break  # the page's own line, under its Status line; later mentions are prose
    return out


def resolve_page(arg: str, top: Path, cwd: str) -> Path:
    """PAGE as a path (from cwd) or a name in wiki/projects/; it must be a page in this worktree's wiki/projects/."""
    if not arg.strip():
        raise OrientError("name a page in wiki/projects/")
    folder = (top / PROJECTS).resolve()
    if "/" in arg or os.sep in arg:
        path = (Path(cwd) / arg).resolve()
    else:
        path = (folder / (arg if arg.endswith(".md") else f"{arg}.md")).resolve()
    if path.parent != folder or path.suffix != ".md":
        raise OrientError(f"{arg} is not a page in {top / PROJECTS}")
    if not path.is_file():
        raise OrientError(f"{path} does not exist")
    return path


def claim(page_path: Path, branch: str, top: Path, now: datetime) -> str:
    text = page_path.read_text(encoding="utf-8")
    page = parse_page(page_path.name, text)
    if page.status_line is None:
        raise OrientError(f"{page_path} has no Status line to claim under")
    if page.status != "active":
        raise OrientError(f"{page_path} is {page.status}, not active; only active projects are claimed")
    if page.problems:
        raise OrientError(f"{page_path}:{page.problems[0][0]}: {page.problems[0][1]}; fix it first")
    if "," in str(top):
        raise OrientError(f"worktree path {top} holds a comma, which a Claimed line cannot carry")
    mine = [c for c in page.claims if c.branch == branch and same_path(c.path, str(top))]
    if mine:
        return f"{page_path.name} is already claimed by {branch} (line {mine[0].line})"
    lines = text.splitlines(keepends=True)
    at = page.status_line + len(page.claims)  # after the Status line and the claims under it (0-based index)
    entry = f"Claimed: {branch}, {top}, since {now:%Y-%m-%d %H:%M}\n"
    if at > 0 and not lines[at - 1].endswith("\n"):
        lines[at - 1] += "\n"
    lines.insert(at, entry)
    new = "".join(lines)
    after = parse_page(page_path.name, new)
    if (
        after.problems
        or len(after.claims) != len(page.claims) + 1
        or not any(c.branch == branch and same_path(c.path, str(top)) for c in after.claims)
    ):
        raise OrientError(
            f"writing the claim would not leave one valid claim for {branch} in {page_path}; nothing written"
        )
    page_path.write_text(new, encoding="utf-8")
    return f"claimed {page_path.name}: {entry.strip()}"


def unclaim(page_path: Path, branch: str) -> str:
    text = page_path.read_text(encoding="utf-8")
    page = parse_page(page_path.name, text)
    drop = {c.line for c in page.claims if c.branch == branch}
    if not drop:
        raise OrientError(f"{page_path.name} has no claim by {branch}")
    lines = text.splitlines(keepends=True)
    new = "".join(l for no, l in enumerate(lines, 1) if no not in drop)
    after = parse_page(page_path.name, new)
    if any(c.branch == branch for c in after.claims) or len(after.claims) != len(page.claims) - len(drop):
        raise OrientError(f"removing the claim did not leave the other claims in {page_path} intact; nothing written")
    page_path.write_text(new, encoding="utf-8")
    return f"unclaimed {page_path.name} ({len(drop)} line{'s' if len(drop) > 1 else ''} by {branch})"


def current_branch(top: Path, git: Callable[..., str]) -> str:
    branch = git("branch", "--show-current", cwd=top)
    if not branch:
        raise OrientError("this worktree has a detached HEAD; claim from a branch")
    if branch == "main":
        raise OrientError("claims name a task branch, not main; work in a worktree (make wt)")
    if not BRANCH.match(branch):
        raise OrientError(f"branch {branch!r} cannot be written in a Claimed line")
    return branch


def drop_stale(paths: list[str], claims: list[tuple[Claim, str]], git: Callable[..., str]) -> list[str]:
    # why: unclaim writes the file, never a commit; a main checkout or committed copy needs a commit, so it stays
    out = []
    for c, state in claims:
        if not state.startswith("STALE: no worktree"):
            continue
        line = f"Claimed: {c.branch}, {c.path}, since {c.since}"
        for i, tree in enumerate(paths):
            path = Path(tree) / PROJECTS / c.page
            text = path.read_text(encoding="utf-8") if path.is_file() else ""
            if line not in text.splitlines():
                continue
            try:
                committed = line in git("show", f"HEAD:{PROJECTS / c.page}", cwd=tree).splitlines()
            except OrientError:
                committed = False
            if i == 0 or committed:
                out.append(f"action: remove the stale claim line '{line}' from {path} and commit it")
                continue
            path.write_text(
                "".join(x for x in text.splitlines(keepends=True) if x.rstrip("\n") != line), encoding="utf-8"
            )
            out.append(f"removed the stale claim line '{line}' from {path}")
    return out
