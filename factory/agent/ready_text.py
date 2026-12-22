from __future__ import annotations

import contextlib
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

from hartlib.core.paths import main_checkout
import work_state  # why: lanes.ID and eta.LANE_START are built from work_state.ID

BODY_ENV = "HART_PR_BODY"
BODY_SUFFIXES = (".md", ".txt")
TEMP_DIRS = ("/tmp", "/private/tmp")  # with tempfile.gettempdir(): the temp folders BODY_FILE may sit in
PROGRESS = ".claude/progress"  # the main checkout's notes folder, a place BODY_FILE and MSG_FILE may be read from
FORBIDDEN_NAMES = {".env.local", "credentials.json", "settings.local.json"}
TRAILER = re.compile(r"([A-Za-z][A-Za-z-]*):\s")
UPDATE_HEAD = re.compile(r"^## Update [^\n]*\(([0-9a-f]{12})\)[ \t]*$", re.M)
SESSION_ENV = "CLAUDE_CODE_BRIDGE_SESSION_ID"  # Claude Code's claude.ai session, inherited by subagents
SESSION_ID = re.compile(r"session_[A-Za-z0-9]+")
# why: the scope trigger's one gh call (ready_lane.scope_gate); Tools.gh runs pr list only as this or PR_LIST
SESSION_LIST_HEAD = ("pr", "list", "--state", "all", "--search")
SESSION_LIST_TAIL = ("--limit", "100", "--json", "number,body,state,mergedAt,headRefName")
PAGE_LANE = "P0"  # why: a project's page lane; lanes.ID starts with a capital, so not "page"
PROJECT_PAGE = re.compile(r"wiki/projects/([a-z0-9][\w-]*)\.md")
# why: factory/agent/takeover_ship.py names its branch f"{BRANCH_PREFIX}{slug}-{at:{STAMP}}"
TAKEOVER_BRANCH = re.compile(r"agent/claude/takeover-(?P<slug>[a-z0-9][\w-]*?)-\d{8}-\d{6}")
# why: read as eta.LANE_START reads a first line; "Lane-based" or "Lane briefs" is prose
LANE_FIRST = re.compile(r"\s*Lane(?::|[ \t]+" + work_state.ID + r"\b)")
DRAFT_NOTE = (
    "GitHub's check is the gate: `make ready` ran no `make remote` (any check step that reads private files "
    "ran on the Mac first) and opened this PR as a draft; `make land` marks it ready once `check` "
    "passed."
)


class ReadyError(Exception):
    """A step failed or a rule refused; the message says which and what to do."""


@dataclass(frozen=True)
class Request:
    """What the lane asks for: the files to stage, the commit message, the PR title and body."""

    files: tuple[str, ...]
    msg: str
    title: str = ""
    body: str = ""
    branch: str = ""  # BRANCH=agent/claude/<topic>: renames an isolation worktree's worktree-agent-* branch
    remote: bool = False  # REMOTE=1: run make remote whatever the gate says
    topic: str = ""
    notes: tuple[str, ...] = ()
    replace_body: bool = False
    new_pr: bool = False
    pr: int = 0
    eta: str = ""
    lane_line: str = ""
    oneoff: bool = False


@dataclass(frozen=True)
class Attribution:
    commit: tuple[str, ...]
    pr: tuple[str, ...]
    source: str = ""  # one line: the session the lines name and where it came from


class PrView(NamedTuple):
    """The open-or-not PR for the branch, from gh pr view."""

    number: int
    url: str
    state: str
    head: str = ""  # headRefName: the PR's branch
    draft: bool = False
    body: str = ""
    oid: str = ""
    check: str = ""


class PrText(NamedTuple):
    req: Request
    kind: str
    attribution: Attribution
    name_check: Callable[[str], bool]


def without_trailers(message: str, attribution: Sequence[str]) -> str:
    keys = {m.group(1).lower() for line in attribution if (m := TRAILER.match(line))}
    kept = [line for line in message.splitlines() if not ((m := TRAILER.match(line)) and m.group(1).lower() in keys)]
    return "\n".join(kept).rstrip()


def body_path(repo: Path, path: str) -> tuple[Path, list[Path]]:
    # why: a relative BODY_FILE written in the main checkout's .claude/progress/ refused starts on 12-22
    given = Path(path).expanduser()
    if given.is_absolute():
        return given.resolve(), [given]
    places = list(dict.fromkeys(((repo / given).resolve(), (main_checkout(repo) / given).resolve())))
    return next((p for p in places if p.is_file()), places[0]), places


def read_body_file(repo: Path, path: str, what: str = "BODY_FILE") -> str:
    """The text of BODY_FILE (the PR body) or MSG_FILE (the commit message): a .md or .txt file inside the worktree,
    the main checkout's .claude/progress/ or the temp folders, never a private file, since both are published."""
    resolved, places = body_path(repo, path)
    name = resolved.name
    if resolved.suffix not in BODY_SUFFIXES or name in FORBIDDEN_NAMES or name.startswith(".env"):
        raise ReadyError(f"{what} {path}: it is a {' or '.join(BODY_SUFFIXES)} file, never a private one")
    temps = {Path(t).resolve() for t in (tempfile.gettempdir(), *TEMP_DIRS)}
    # why: of the main checkout only .claude/progress/ (notes), never private/, docs/ap/ or other worktrees
    roots = [repo.resolve(), (main_checkout(repo) / PROGRESS).resolve(), *temps]
    if not any(resolved.is_relative_to(r) for r in roots):
        raise ReadyError(
            f"{what} {path}: outside the worktree, the main checkout's {PROGRESS}/ and the temp folders; "
            f"write the text afresh to /tmp/<name>.md and give {what}=/tmp/<name>.md (never copy a private file)"
        )
    if not resolved.is_file():
        looked = " or ".join(str(p) for p in places)
        raise ReadyError(f"{what} {path}: cannot read: no such file at {looked}; write it there first, or give BODY=")
    try:
        return resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReadyError(f"{what} {path}: cannot read: {exc}") from exc


def default_msg(req: Request, branch: str) -> str:
    # why: a push to an open PR takes no TITLE, and an empty MSG there refused the run (PR=3041, PR=3043 on 12-22)
    for text in (req.title, req.body):
        line = next((s.lstrip("#").strip() for s in text.splitlines() if s.lstrip("#").strip()), "")
        if line:
            return line
    return f"Update PR #{req.pr}" if req.pr else f"Update {branch}"


def drop_body_file(repo: Path, path: str, tracked: Callable[[Path], bool]) -> str:
    if not path:
        return ""
    file = (repo / Path(path).expanduser()).resolve()
    if not file.is_file() or not file.is_relative_to(repo.resolve()):
        return ""
    try:
        if tracked(file):
            return ""
        file.unlink()
    except Exception as exc:  # why: the PR is open; a body file left behind is a note, never a stop
        return f"BODY_FILE {path} left in place ({exc})"
    return f"BODY_FILE {path} removed: untracked in the worktree, and the PR holds its text"


def with_session(attribution: Attribution, path: Path, env_session: str) -> Attribution:
    """Every session_<id> set to `env_session` (CLAUDE_CODE_BRIDGE_SESSION_ID) when it is one, whatever the file names;
    else the file's, and `source` asks to check it. `source` says which session the lines name and where from."""
    if not SESSION_ID.fullmatch(env_session):
        in_file = ", ".join(sorted(set(SESSION_ID.findall("\n".join(attribution.commit + attribution.pr)))))
        note = f"{SESSION_ENV} holds no session id" if env_session else f"{SESSION_ENV} is not set"
        source = f"attribution: {in_file or 'no session id'} from {path} ({note}; check it is this session's)"
        return replace(attribution, source=source)

    def fix(lines: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(SESSION_ID.sub(env_session, line) for line in lines)

    source = f"attribution: {env_session} from {SESSION_ENV}, the other lines from {path}"
    return Attribution(fix(attribution.commit), fix(attribution.pr), source)


LIGHT_NOTE = "`make pr-kind` printed `light`."
# why: the draft note before D1220-9fd5 A, still in the PRs opened before it; a rerun drops it as footer
OLD_DRAFT_NOTE = (
    "GitHub's check is the gate: no changed path feeds a check step that reads private files, so `make "
    "ready` ran no `make remote` and opened this PR as a draft; `make land` marks it ready once `check` passed."
)
FOOTER_MARKER = "<!-- ready-footer -->"
FOOTER_LINE = re.compile(
    r"Generated with|^Co-Authored-By:|claude\.ai/code/session_|^"
    + re.escape(LIGHT_NOTE)
    + "$|^("
    + "|".join(map(re.escape, (DRAFT_NOTE, OLD_DRAFT_NOTE)))
    + ")$"
)


BODY_NEEDED = 'BODY="..." or BODY_FILE=path is needed to open the PR'


def with_lane_line(body: str, line: str) -> str:
    if not line or not body.strip() or LANE_FIRST.match(body):
        return body
    return f"{line}\n\n{body.lstrip()}"


def pr_body(req: Request, kind: str, attribution: Attribution, draft: bool = False, before: str = "") -> str:
    """The PR body as gh gets it: `before`, BODY or BODY_FILE, FOOTER_MARKER, the notes and the attribution."""
    if not req.body.strip():
        raise ReadyError(BODY_NEEDED)
    # why: with `before` (an open PR's kept description) BODY goes under an Update heading, not first
    text = req.body.rstrip() if before else with_lane_line(req.body.rstrip(), req.lane_line)
    body = before + text + "\n\n" + FOOTER_MARKER + "\n"
    if kind.startswith("light"):
        body += f"\n{LIGHT_NOTE}\n"
    if draft:
        body += f"\n{DRAFT_NOTE}\n"
    return body + "\n" + "\n".join(attribution.pr) + "\n"


def kept_description(description: str, attribution: Attribution) -> str:
    text = description.replace("\r\n", "\n")
    if FOOTER_MARKER in text:
        return text[: text.rindex(FOOTER_MARKER)].strip()
    own = {line.strip() for line in attribution.pr}
    lines = text.rstrip().splitlines()
    while lines and (not lines[-1].strip() or lines[-1].strip() in own or FOOTER_LINE.search(lines[-1].strip())):
        lines.pop()
    return "\n".join(lines).strip()


@contextlib.contextmanager
def body_env(body: str) -> Iterator[None]:
    saved = os.environ.get(BODY_ENV)
    os.environ[BODY_ENV] = body
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop(BODY_ENV, None)
        else:
            os.environ[BODY_ENV] = saved


def drop_unpushed(kept: str, head: str, pushed: Callable[[str], bool]) -> str:
    found = list(UPDATE_HEAD.finditer(kept))
    if not found:
        return kept
    sha = found[-1].group(1)
    if sha == head[:12] or not pushed(sha):
        return kept[: found[-1].start()].rstrip()
    return kept


def on_branch(repo: Path, branch: str, sha: str) -> bool:
    fetched = subprocess.run(["git", "fetch", "-q", "origin", f"refs/heads/{branch}"], cwd=repo, capture_output=True)
    if fetched.returncode != 0:
        return True
    probe = ["git", "merge-base", "--is-ancestor", sha, "FETCH_HEAD"]
    return subprocess.run(probe, cwd=repo, capture_output=True).returncode == 0


def without_unpushed_update(kept: str, head: str, repo: Path, branch: str) -> str:
    return drop_unpushed(kept, head, lambda sha: on_branch(repo, branch, sha))


def check_update(req: Request, found: PrView, attribution: Attribution, name_check: Callable[[str], bool]) -> str:
    if name_check(req.body):
        raise ReadyError("the PR body holds the private name")
    kept = "" if req.replace_body else kept_description(found.body, attribution)
    if name_check(kept):
        raise ReadyError(
            f"the description of open PR #{found.number} holds the private name; REPLACE_BODY=1 "
            "replaces it with BODY or BODY_FILE"
        )
    return kept


def pr_text(req: Request, kind: str, attribution: Attribution, draft: bool = False) -> tuple[str, str]:
    """The PR title and body as gh pr create gets them; ReadyError when either is missing."""
    title = req.title.strip() or next(iter(req.msg.strip().splitlines()), "")
    if not title:
        raise ReadyError('TITLE="..." (or MSG) is needed to open the PR')
    return title, pr_body(req, kind, attribution, draft)
