#!/usr/bin/env python3
"""Ship a lane's work from its worktree: commit, merge main when the rule says so, check, push, remote run, PR.

    make ready TITLE="fix(x): what changed" BODY_FILE=path  [FILES= MSG= MSG_FILE= BODY= BRANCH= TOPIC= REMOTE=1 PR=N]

PR=N continues open PR N from another worktree (a fix agent in its own isolation worktree): after `make sync-main
PR=N` merged that PR's branch into HEAD, the worktree's branch keeps its name and HEAD is pushed to the PR's branch.

Run at the top of an agent worktree (under .claude/worktrees/); each step stops the run with a message on failure:

1. Refuse the main checkout, a subfolder, `main` and branches not `agent/claude/*`; a `worktree-agent-*` branch is
   renamed to BRANCH=, else agent/claude/<TOPIC or folder name>. Title and body are checked here; BODY_FILE and
   MSG_FILE are .md or .txt files inside the worktree or the temp folders, never private.
2. Stage FILES by name, or with none every changed file by name (CREDENTIAL_LIKE names stop it); never `git add
   -A`, a directory, .env.local, credentials or tools/cats/src-repo/. Commit with MSG (default TITLE) and the
   attribution lines, MSG trailers with their keys dropped. A named file the branch already commits is skipped,
   so the same command runs again after a fix.
3. Merge the branch's own origin tip when HEAD lacks it (update-branch), then `origin/main` only when main changed a
   file the branch touches since the merge base (.claude/skills/coordinate/merging.md). A conflict aborts and stops.
4. After the merge (or none): `manifest.py check` and `build_pipeline_map.py --check`.
5. The ratchets against the base commit (check_mypy, check_habits, check_py_sizes, check_ruff), `make static`, and the
   unit tests that read a changed data file (tools/ci/data_tests.py: by the pipeline map), which name each failure.
6. Commit changed regenerated outputs by name; push to the branch's own name (`-u`, never forced) unless origin moved.
7. The gate, in one line. Process code (PROCESS_DIRS) runs the remote; docs or light skip it. Full runs `make remote
   CMD="./tools/check.sh"` only when a changed path feeds a step that reads a private file (`changed_kind.py --git
   --private`: the AnyRail plan) or with REMOTE=1; it waits for a slot (win_run.sh), logs to LOG_DIR by branch and head
   and must end ALL PASSED, else it names the failed jobs and both logs and no PR opens. Else the PR opens as a draft.
8. Open the PR with TITLE (default: MSG's first line) and BODY or BODY_FILE plus the attribution footer. When the
   branch's PR is open, BODY or BODY_FILE goes under `## Update <date time>` at the end of its description (or
   replaces it, REPLACE_BODY=1), attribution once at the end; the title stays. Print number, head, gate, log.

It never merges a PR, deploys or touches a layout host: gh is called only for `pr view`, `pr create` and `pr edit
<number of this branch's PR> --body-file` (GH_ALLOWED), and git pushes only HEAD to the branch's own name. The
attribution lines come from the JSON file named by HART_READY_ATTRIBUTION, else .claude/ready-attribution.json in the
main checkout (gitignored; the coordinator writes it): {"commit": [lines], "pr": [lines]}. When Claude Code's
CLAUDE_CODE_BRIDGE_SESSION_ID is set (a subagent inherits it), it replaces every session_<id> in those lines; the run
prints the session it uses and where it came from. The subagent guard sees only the `make ready` command line, so
this script holds the rules its git and gh calls need: place and branch, files, push, the gh allowlist and the
private-name check on MSG, TITLE and the body.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import NamedTuple
from pathlib import Path

BRANCH = re.compile(r"agent/claude/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")
ISOLATION_BRANCH = re.compile(r"worktree-(agent-[A-Za-z0-9]+|wf_[A-Za-z0-9_-]+)")  # Agent tool or workflow worktree
BODY_SUFFIXES = (".md", ".txt")
LOG_DIR = Path("/tmp/hart-ready")
ATTRIBUTION_ENV = "HART_READY_ATTRIBUTION"
ATTRIBUTION_FILE = ".claude/ready-attribution.json"
BASE_KEY = "hart-ready-base"
WORKTREES = ".claude/worktrees"
NAME_CHECK = "ops/hart-ops/card_pipeline/private_name.py"
PASS_LINE = "ALL PASSED"
FORBIDDEN_NAMES = {".env.local", "credentials.json", "settings.local.json"}
FORBIDDEN_PREFIX = "tools/cats/src-repo"
CREDENTIAL_LIKE = re.compile(
    r"(^|/)(\.env[^/]*|[^/]*credential[^/]*|[^/]*secret[^/]*|id_(rsa|dsa|ecdsa|ed25519)[^/]*"
    r"|[^/]*\.(pem|key|p12|pfx|keystore)|\.netrc|\.npmrc|\.pypirc|[^/]*token[^/]*"
    r"|settings\.local\.json)$",
    re.I,
)
TRAILER = re.compile(r"([A-Za-z][A-Za-z-]*):\s")
GH_ALLOWED = {("pr", "view"), ("pr", "create"), ("pr", "edit")}
SESSION_ENV = "CLAUDE_CODE_BRIDGE_SESSION_ID"  # Claude Code's claude.ai session, inherited by subagents
SESSION_ID = re.compile(r"session_[A-Za-z0-9]+")
PRIVATE_GATE = ("tools/ci/changed_kind.py", "--git", "--private")
TWIN_NOTE = ("python3", "tools/signal_twin/twin_warning.py", "--stdin")  # a note on the gate line, never a gate
DRAFT_NOTE = (
    "GitHub's check is the gate: no changed path feeds a check step that reads private files, so `make "
    "ready` ran no `make remote` and opened this PR as a draft; `make land` marks it ready once `check` "
    "passed."
)


class ReadyError(Exception):
    """A step failed or a rule refused; the message says which and what to do."""


@dataclass(frozen=True)
class Step:
    """One command the run makes; `outputs` are the files it may rewrite, staged by name when they change."""

    name: str
    argv: tuple[str, ...]
    outputs: tuple[str, ...] = ()
    only_if_changed: str = ""  # run only when the branch changes a path under this prefix


REGENERATE: tuple[Step, ...] = ()
CHECKS = (
    Step("manifest", ("python3", "tools/pipeline/manifest.py", "check")),
    Step("pipeline map check", ("python3", "tools/ops/build_pipeline_map.py", "--check")),
    Step("mypy ratchet", ("python3", "tools/audit/check_mypy.py")),
    Step("habits ratchet", ("python3", "tools/audit/check_habits.py")),
    Step("py sizes", ("python3", "tools/audit/check_py_sizes.py")),
    Step("ruff ratchet", ("python3", "tools/audit/check_ruff.py")),
    Step("make static", ("make", "static")),
)
DATA_TESTS = Step("data tests", ("python3", "tools/ci/data_tests.py", "--git"))  # unit tests, after the checks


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
    pr: int = 0  # PR=N: push to open PR N's branch from this worktree (after make sync-main PR=N)


@dataclass(frozen=True)
class Attribution:
    commit: tuple[str, ...]
    pr: tuple[str, ...]
    source: str = ""  # one line: the session the lines name and where it came from


@dataclass(frozen=True)
class Shipped:
    pr: int
    url: str
    head: str
    log: Path | None
    gate: str = ""  # the gate's one line: why make remote ran or did not
    draft: bool = False
    body_updated: bool = False


class PrView(NamedTuple):
    """The open-or-not PR for the branch, from gh pr view."""

    number: int
    url: str
    state: str
    head: str = ""  # headRefName: the PR's branch
    draft: bool = False
    body: str = ""


GhRun = Callable[[Path, Sequence[str]], "subprocess.CompletedProcess[str]"]

PROCESS_DIRS = ("tools/ops/", "tools/agent/", "tools/audit/", ".claude/hooks/")


def default_remote(repo: Path, log: Path) -> int:
    """`make remote CMD="./tools/check.sh"`, its output streamed to the terminal and saved whole in `log`."""
    with (
        log.open("w", encoding="utf-8") as out,
        subprocess.Popen(
            ["make", "remote", "CMD=./tools/check.sh"],
            cwd=repo,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as proc,
    ):
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            out.write(line)
        return proc.wait()


def default_gh(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], cwd=repo, capture_output=True, text=True)


def default_pr_kind(repo: Path) -> str:
    return run(repo, "make", "-s", "pr-kind").strip()


def default_private_gate(repo: Path) -> str:
    """changed_kind.py's "remote: <why>" or "github: <why>" line; "remote: ..." when it fails (fail toward the
    remote run, which covers every check)."""
    try:
        line = run(repo, "python3", *PRIVATE_GATE).strip()
    except ReadyError as exc:
        return f"remote: changed_kind.py --private failed ({str(exc).splitlines()[0]})"
    return line or "remote: changed_kind.py --private printed nothing"


def say_line(text: str) -> None:
    print(text, flush=True)


@dataclass
class Tools:
    """The parts the tests replace: GitHub, the remote run, the check commands and where logs go."""

    remote: Callable[[Path, Path], int] = default_remote
    gh_run: GhRun = default_gh
    pr_kind: Callable[[Path], str] = default_pr_kind
    private_gate: Callable[[Path], str] = default_private_gate
    regenerate: Sequence[Step] = REGENERATE
    checks: Sequence[Step] = CHECKS
    data_tests: Sequence[Step] = (DATA_TESTS,)
    log_dir: Path = LOG_DIR
    say: Callable[[str], None] = field(default=say_line)
    clock: Callable[[], str] = field(default=lambda: time.strftime("%Y-%m-%d %H:%M"))

    def gh(self, repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        """gh, for `pr view`, `pr create` and `pr edit <number> --body-file <file>` only: this script never merges,
        closes, retitles or comments on a PR. update_body passes only the number of the branch's own PR."""
        if tuple(args[:2]) not in GH_ALLOWED:
            raise ReadyError(f"make ready does not run gh {shlex.join(args[:2])}")
        if tuple(args[:2]) == ("pr", "edit") and not (
            len(args) == 5 and args[2].isdigit() and args[3] == "--body-file"
        ):
            raise ReadyError(
                f"make ready runs gh pr edit only as `pr edit <number> --body-file <file>`: {shlex.join(args)}"
            )
        return self.gh_run(repo, args)


def run(repo: Path, *argv: str, env: dict[str, str] | None = None) -> str:
    """The command's stdout; a failure raises ReadyError with its output."""
    done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, env=env)
    if done.returncode != 0:
        raise ReadyError(f"{shlex.join(argv)} failed ({done.returncode}):\n{(done.stdout + done.stderr).strip()}")
    return done.stdout


def git(repo: Path, *args: str) -> str:
    return run(repo, "git", *args).strip()


def lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line]


def git_paths(repo: Path, command: str, *args: str) -> list[str]:
    """The paths a git listing prints, read NUL-separated (-z): without it git quotes a name with a byte outside
    printable ASCII (core.quotePath), and the quoted name is not the file's."""
    return [p for p in run(repo, "git", command, "-z", *args).split("\0") if p]


def main_checkout(repo: Path) -> Path:
    return Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent


def check_worktree(repo: Path) -> Path:
    """The worktree top, once `repo` is the top of an agent worktree (not the main checkout, not a subfolder)."""
    git_dir = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-dir"))
    common = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    if git_dir == common:
        raise ReadyError("this is the main checkout; run make ready in your agent worktree")
    top = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()
    if top != repo.resolve():
        raise ReadyError(f"run make ready at the top of the worktree ({top}), not in a subfolder")
    if top.parent != (common.parent / WORKTREES).resolve():
        raise ReadyError(f"{top} is not an agent worktree under {common.parent / WORKTREES}")
    return top


def check_place(repo: Path, rename_to: str = "", topic: str = "") -> str:
    """The branch name, once `repo` is the top of an agent worktree on an agent/claude/* branch. An isolation
    worktree's worktree-agent-* branch is renamed to `rename_to`, else agent/claude/<topic or folder name>."""
    top = check_worktree(repo)
    current = git(repo, "branch", "--show-current")
    if not rename_to and ISOLATION_BRANCH.fullmatch(current):
        rename_to = f"agent/claude/{topic or top.name}"
    if rename_to and rename_to != current:
        if not ISOLATION_BRANCH.fullmatch(current):
            raise ReadyError(f"BRANCH= renames only an isolation worktree's worktree-agent-* branch, not {current}")
        check_branch(rename_to)
        if lines(git(repo, "branch", "--list", rename_to)) or lines(
            git(repo, "ls-remote", "--heads", "origin", rename_to)
        ):
            raise ReadyError(f"branch {rename_to} already exists here or on origin; pick another BRANCH=")
        git(repo, "branch", "-m", rename_to)
        current = rename_to
    return check_branch(current)


def check_branch(branch: str) -> str:
    if branch == "main":
        raise ReadyError("the branch is main; make ready ships agent/claude/* branches only")
    if not BRANCH.fullmatch(branch):
        hint = "; pass BRANCH=agent/claude/<topic> to rename it" if ISOLATION_BRANCH.fullmatch(branch) else ""
        raise ReadyError(f"branch {branch or '(detached)'} is not agent/claude/*{hint}")
    return branch


NO_CHANGE = "no change to stage"


def branch_files(repo: Path) -> set[str]:
    """The files the branch's own commits change since its merge base with origin/main ({} when there is none)."""
    try:
        base = git(repo, "merge-base", "HEAD", "origin/main")
    except ReadyError:
        return set()
    return set(git_paths(repo, "diff", "--name-only", base, "HEAD"))


def worktree_changes(repo: Path, leave_out: Sequence[str] = ()) -> list[str]:
    skip = {os.path.realpath(p) for p in leave_out if p}
    return sorted(
        name
        for entry in git_paths(repo, "status", "--no-renames", "--untracked-files=all", "--porcelain")
        if not ((repo / (name := entry[3:])).is_dir() or os.path.realpath(repo / name) in skip)
    )


def changed_files(repo: Path, leave_out: Sequence[str] = ()) -> list[str]:
    found = worktree_changes(repo, leave_out)
    risky = [p for p in found if CREDENTIAL_LIKE.search(p)]
    if risky:
        raise ReadyError(
            f"with no FILES, make ready stages every changed file, and these look like credentials: "
            f"{' '.join(risky)}; remove them, or name the files to commit in FILES"
        )
    return found


def without_trailers(message: str, attribution: Sequence[str]) -> str:
    keys = {m.group(1).lower() for line in attribution if (m := TRAILER.match(line))}
    kept = [line for line in message.splitlines() if not ((m := TRAILER.match(line)) and m.group(1).lower() in keys)]
    return "\n".join(kept).rstrip()


def file_problem(repo: Path, path: str) -> str:
    """'' when `path` may be staged by name, else why not."""
    norm = os.path.normpath(path)
    if os.path.isabs(path) or norm == ".." or norm.startswith("../"):
        return "outside the worktree"
    if os.path.basename(norm) in FORBIDDEN_NAMES or norm == FORBIDDEN_PREFIX or norm.startswith(FORBIDDEN_PREFIX + "/"):
        return "a private file (.env.local, credentials, tools/cats/src-repo/) is never committed"
    if (repo / norm).is_dir():
        return "a directory; name its files"
    if not lines(git(repo, "status", "--porcelain", "--", norm)):
        return NO_CHANGE
    return ""


def read_body_file(repo: Path, path: str, what: str = "BODY_FILE") -> str:
    """The text of BODY_FILE (the PR body) or MSG_FILE (the commit message): a .md or .txt file inside the worktree
    or the temp folders, never a private file, since both are published."""
    resolved = Path(path).expanduser().resolve()
    roots = [repo.resolve(), *{Path(t).resolve() for t in (tempfile.gettempdir(), "/tmp", "/private/tmp")}]
    if not any(resolved.is_relative_to(r) for r in roots):
        raise ReadyError(f"{what} {path}: outside the worktree and the temp folders")
    name = resolved.name
    if resolved.suffix not in BODY_SUFFIXES or name in FORBIDDEN_NAMES or name.startswith(".env"):
        raise ReadyError(f"{what} {path}: it is a {' or '.join(BODY_SUFFIXES)} file, never a private one")
    try:
        return resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReadyError(f"{what} {path}: cannot read: {exc}") from exc


def private_name_check(repo: Path) -> Callable[[str], bool]:
    """The repo's fingerprint check (main_guard uses the same file). Raises when it cannot load: fail closed."""
    spec = importlib.util.spec_from_file_location("hart_private_name_ready", repo / NAME_CHECK)
    if spec is None or spec.loader is None:
        raise ReadyError(f"the private-name check could not load ({NAME_CHECK})")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except OSError as exc:
        raise ReadyError(f"the private-name check could not load ({NAME_CHECK})") from exc
    check: Callable[[str], bool] = module.contains_private_name
    return check


def read_attribution(repo: Path) -> Attribution:
    path = Path(os.environ.get(ATTRIBUTION_ENV) or main_checkout(repo) / ATTRIBUTION_FILE)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReadyError(
            f"no attribution lines: {path} is missing or not JSON; the coordinator writes it "
            f'({{"commit": [...], "pr": [...]}}) or sets {ATTRIBUTION_ENV}'
        ) from exc
    found: dict[str, tuple[str, ...]] = {}
    for key in ("commit", "pr"):
        value = data.get(key) if isinstance(data, dict) else None
        if not (isinstance(value, list) and value and all(isinstance(v, str) for v in value)):
            raise ReadyError(f"{path}: {key!r} must be a list of lines")
        found[key] = tuple(value)
    return with_session(Attribution(found["commit"], found["pr"]), path, os.environ.get(SESSION_ENV, ""))


def with_session(attribution: Attribution, path: Path, env_session: str) -> Attribution:
    """The lines with every session_<id> set to `env_session` (CLAUDE_CODE_BRIDGE_SESSION_ID) when that is a session
    id; `source` says which session the lines name and where it came from, so a stale file shows in the run."""
    named = sorted(set(SESSION_ID.findall("\n".join(attribution.commit + attribution.pr))))
    in_file = ", ".join(named) or "no session id"
    if not SESSION_ID.fullmatch(env_session):
        note = f"{SESSION_ENV} holds no session id" if env_session else f"{SESSION_ENV} is not set"
        return Attribution(
            attribution.commit,
            attribution.pr,
            f"attribution: {in_file} from {path} ({note}; check it is this session's)",
        )
    if named in ([env_session], []):
        return Attribution(
            attribution.commit, attribution.pr, f"attribution: {in_file} from {path}, the session {SESSION_ENV} names"
        )

    def fix(lines: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(SESSION_ID.sub(env_session, line) for line in lines)

    return Attribution(
        fix(attribution.commit),
        fix(attribution.pr),
        f"attribution: {env_session} from {SESSION_ENV}; {path} names {in_file}, which is stale",
    )


def commit(repo: Path, paths: Sequence[str], message: str, attribution: Attribution) -> None:
    # A path gone from both the worktree and the index is a deletion already staged (the old side of a move):
    # `git add` refuses it, and the commit takes it as staged.
    env = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
    indexed = set(git_paths(repo, "ls-files", "--cached", "--", *paths)) if paths else set()
    to_add = [p for p in paths if (repo / p).exists() or os.path.normpath(p) in indexed]
    if to_add:
        run(repo, "git", "add", "--", *to_add, env=env)
    text = without_trailers(message, attribution.commit) + "\n\n" + "\n".join(attribution.commit) + "\n"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
    try:
        git(repo, "commit", "-q", "-F", f.name)
    finally:
        os.unlink(f.name)


def stage_and_commit(repo: Path, req: Request, attribution: Attribution) -> None:
    named = {os.path.normpath(p) for p in req.files}
    extra = sorted(set(git_paths(repo, "diff", "--cached", "--name-only")) - named)
    if extra:
        raise ReadyError(f"already staged but not in FILES: {' '.join(extra)}; name them or unstage them")
    problems = {p: why for p in req.files if (why := file_problem(repo, p))}
    committed = branch_files(repo)  # a rerun after a later step failed: the files went in on the first run
    problems = {p: why for p, why in problems.items() if not (why == NO_CHANGE and os.path.normpath(p) in committed)}
    if problems:
        raise ReadyError("FILES:\n  " + "\n  ".join(f"{p}: {why}" for p, why in problems.items()))
    named = {n for n in named if lines(git(repo, "status", "--porcelain", "--", n))}
    if not named:
        return
    if not req.msg.strip():
        raise ReadyError('MSG="..." is needed to commit FILES')
    commit(repo, sorted(named), req.msg, attribution)


def merge_main_if_needed(repo: Path, say: Callable[[str], None]) -> bool:
    """Merge origin/main when main changed a file this branch touches since the merge base; True when merged."""
    spec = importlib.util.spec_from_file_location("hart_style_merge", Path(__file__).with_name("style_merge.py"))
    style = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(style)  # type: ignore[union-attr]
    return bool(
        style.merge_if_needed(
            repo, "origin/main", say, lambda paths, msg: commit(repo, paths, msg, read_attribution(repo)), ReadyError
        )
    )


def merge_or_stop(repo: Path, ref: str, name: str) -> None:
    done = subprocess.run(["git", "merge", "--no-edit", ref], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        conflicts = git_paths(repo, "diff", "--name-only", "--diff-filter=U")
        subprocess.run(["git", "merge", "--abort"], cwd=repo, capture_output=True)
        detail = f"; conflicts in: {' '.join(conflicts)}" if conflicts else f":\n{done.stdout}{done.stderr}"
        raise ReadyError(f"merging {name} failed and was aborted" + detail)


def catch_up_own_branch(repo: Path, branch: str, say: Callable[[str], None]) -> None:
    if not (tip := next(iter(git(repo, "ls-remote", "--heads", "origin", f"refs/heads/{branch}").split()), "")):
        return
    git(repo, "fetch", "-q", "origin", f"refs/heads/{branch}")
    if is_ancestor(repo, tip, "HEAD"):
        return
    say(f"origin/{branch} has commits this worktree lacks (gh pr update-branch): merging them first")
    merge_or_stop(repo, tip, f"origin/{branch}")


def run_steps(repo: Path, steps: Sequence[Step], touched: set[str], say: Callable[[str], None]) -> list[str]:
    """Run each step; the outputs of the ones that ran."""
    outputs: list[str] = []
    for step in steps:
        if step.only_if_changed and not any(p.startswith(step.only_if_changed) for p in touched):
            continue
        say(f"{step.name}: {shlex.join(step.argv)}")
        done = subprocess.run(step.argv, cwd=repo, capture_output=True, text=True)
        if done.returncode != 0:
            tail = (done.stdout + done.stderr).strip()[-4000:]
            raise ReadyError(f"{step.name} failed ({done.returncode}):\n{tail}")
        outputs.extend(step.outputs)
    return outputs


def push(repo: Path, branch: str) -> None:
    """HEAD to the branch's own name on origin; never main, never forced."""
    check_branch(branch)
    try:
        git(repo, "push", "-q", "-u", "origin", f"HEAD:refs/heads/{branch}")
    except ReadyError as e:
        if re.search(r"non-fast-forward|fetch first|\[rejected\]", str(e)):
            raise ReadyError(f"origin/{branch} moved (make land updated it?): run make ready again") from e
        raise


def remote_run(repo: Path, tools: Tools, branch: str, head: str) -> Path:
    tools.log_dir.mkdir(parents=True, exist_ok=True)
    log = tools.log_dir / f"{branch.replace('/', '-')}-{head[:12]}.log"
    tools.say(f"{time.strftime('%H:%M')} make remote CMD=./tools/check.sh (it waits for the remote lock; log: {log})")
    code = tools.remote(repo, log)
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    if code != 0 or PASS_LINE not in (line.strip() for line in text.splitlines()):
        failed = dict.fromkeys(m[1] for m in re.finditer(r"^--- (.+?) FAILED", text, re.M))
        far = next((line[5:] for line in reversed(text.splitlines()) if line.startswith("log: ")), "(none printed)")
        raise ReadyError(
            f"the remote run did not end {PASS_LINE} (exit {code}); failed jobs: "
            f"{', '.join(failed) or 'none named'}; log: {log}; remote log: {far}"
        )
    return log


def pr_view(repo: Path, tools: Tools, branch: str) -> PrView | None:
    view = tools.gh(repo, ["pr", "view", branch, "--json", "number,url,state,headRefName,isDraft,body"])
    if view.returncode != 0:
        return None
    try:
        data = json.loads(view.stdout)
        return PrView(
            int(data["number"]),
            str(data["url"]),
            str(data["state"]),
            str(data.get("headRefName", "")),
            bool(data.get("isDraft", False)),
            str(data.get("body") or ""),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise ReadyError(f"gh pr view gave no number, url and state: {view.stdout.strip()}") from exc


def open_pr_of(repo: Path, tools: Tools, branch: str) -> PrView | None:
    """The branch's open PR, or None. ReadyError when gh names a PR whose head is another branch."""
    found = pr_view(repo, tools, branch)
    if not (found and found.state == "OPEN"):
        return None
    if found.head and found.head != branch:
        raise ReadyError(f"gh pr view {branch} found PR #{found.number} for {found.head}; make ready leaves it alone")
    return found


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    return (
        subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=repo, capture_output=True).returncode
        == 0
    )


def kept_base(repo: Path, branch: str) -> str:
    return subprocess.run(
        ["git", "config", "--get", f"branch.{branch}.{BASE_KEY}"], cwd=repo, capture_output=True, text=True
    ).stdout.strip()


def pr_base(repo: Path, branch: str, say: Callable[[str], None]) -> str:
    kept = kept_base(repo, branch)
    if not BRANCH.fullmatch(kept):
        return "main"
    tip = next(iter(git(repo, "ls-remote", "--heads", "origin", kept).split()), "")
    if tip and not is_ancestor(repo, tip, "origin/main"):
        return kept
    say(f"the kept base {kept} is gone from origin or already in main; the PR's base is main")
    git(repo, "config", f"branch.{branch}.{BASE_KEY}", "main")
    return "main"


def shipping_branch(repo: Path, tools: Tools, req: Request, branch: str) -> str:
    target = req.branch or (f"agent/claude/{req.topic}" if req.topic else "")
    if not target or target == branch:
        found = req.new_pr and target and not kept_base(repo, branch) and open_pr_of(repo, tools, branch)
        if found:
            raise ReadyError(
                f"NEW_PR=1 needs a different TOPIC: {branch} is this worktree's branch, with PR #{found.number}"
            )
        return branch
    found = open_pr_of(repo, tools, branch)
    if not req.new_pr:
        if found:
            raise ReadyError(
                f"this worktree's branch already has PR #{found.number}; to open another PR add "
                f"NEW_PR=1 (stacked on #{found.number})"
            )
        return branch
    check_branch(target)
    if lines(git(repo, "branch", "--list", target)) or lines(git(repo, "ls-remote", "--heads", "origin", target)):
        raise ReadyError(f"branch {target} already exists here or on origin; pick another TOPIC=")
    named = {os.path.normpath(p) for p in req.files}
    other = [p for p in worktree_changes(repo, req.notes) if req.files and p not in named]
    if other:
        raise ReadyError(
            f"NEW_PR=1 needs a clean tree but for FILES; also changed: {' '.join(other)}; name them "
            "in FILES or remove them"
        )
    git(repo, "fetch", "-q", "origin")
    base, tip = "main", f"origin/{branch}"
    if found and not is_ancestor(repo, tip, "HEAD"):
        raise ReadyError(
            f"PR #{found.number}'s head {tip} holds commits HEAD lacks; NEW_PR=1 stacks only on a PR "
            "whose head this worktree holds"
        )
    if found and not is_ancestor(repo, tip, "origin/main"):
        base = branch
    git(repo, "switch", "-q", "-c", target)
    git(repo, "config", f"branch.{target}.{BASE_KEY}", base)
    stacked = (
        f", stacked on #{found.number} (GitHub retargets it to main when #{found.number} merges)"
        if found and base != "main"
        else ""
    )
    tools.say(f"NEW_PR=1: branch {target} from {branch}'s HEAD; its PR's base is {base}{stacked}")
    return target


LIGHT_NOTE = "`make pr-kind` printed `light`."
FOOTER_MARKER = "<!-- ready-footer -->"
FOOTER_LINE = re.compile(
    r"Generated with|^Co-Authored-By:|claude\.ai/code/session_|^"
    + re.escape(LIGHT_NOTE)
    + "$|^"
    + re.escape(DRAFT_NOTE)
    + "$"
)


def pr_body(req: Request, kind: str, attribution: Attribution, draft: bool = False, before: str = "") -> str:
    """The PR body as gh gets it: `before`, BODY or BODY_FILE, FOOTER_MARKER, the notes and the attribution."""
    if not req.body.strip():
        raise ReadyError('BODY="..." or BODY_FILE=path is needed to open the PR')
    body = before + req.body.rstrip() + "\n\n" + FOOTER_MARKER + "\n"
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


def gh_with_body(
    repo: Path, tools: Tools, body: str, args: Sequence[str], after: Sequence[str] = ()
) -> subprocess.CompletedProcess[str]:
    """gh `args` --body-file <a temp file holding body> `after`."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(body)
    try:
        return tools.gh(repo, [*args, "--body-file", f.name, *after])
    finally:
        os.unlink(f.name)


def update_body(
    repo: Path,
    tools: Tools,
    req: Request,
    found: PrView,
    kind: str,
    attribution: Attribution,
    name_check: Callable[[str], bool],
) -> None:
    """Add BODY or BODY_FILE to the description of `found` (the branch's open PR, from open_pr_of) under an Update
    heading, or replace the description with it (REPLACE_BODY=1). The draft note stays while the PR is a draft."""
    kept = check_update(req, found, attribution, name_check)
    body = pr_body(req, kind, attribution, found.draft, f"{kept}\n\n## Update {tools.clock()}\n\n" if kept else "")
    done = gh_with_body(repo, tools, body, ["pr", "edit", str(found.number)])
    if done.returncode != 0:
        raise ReadyError(f"gh pr edit failed:\n{done.stdout}{done.stderr}")
    tools.say(f"PR #{found.number}: description {'added to' if kept else 'replaced'} with BODY/BODY_FILE")


def open_pr(
    repo: Path,
    tools: Tools,
    req: Request,
    branch: str,
    kind: str,
    attribution: Attribution,
    name_check: Callable[[str], bool],
    draft: bool = False,
) -> tuple[int, str, bool]:
    """(number, url, whether BODY or BODY_FILE went into an open PR's description)."""
    found = open_pr_of(repo, tools, branch)
    if found:
        tools.say(f"PR #{found.number} is already open: {found.url}")
        if req.body.strip():
            update_body(repo, tools, req, found, kind, attribution, name_check)
        return found.number, found.url, bool(req.body.strip())
    title, body = pr_text(req, kind, attribution, draft)
    if name_check(title) or name_check(body):
        raise ReadyError("the PR title or body holds the private name")
    made = gh_with_body(
        repo,
        tools,
        body,
        ["pr", "create", "--base", pr_base(repo, branch, tools.say), "--head", branch, "--title", title],
        ["--draft"] if draft else [],
    )
    if made.returncode != 0:
        raise ReadyError(f"gh pr create failed:\n{made.stdout}{made.stderr}")
    created = pr_view(repo, tools, branch)
    if not created:
        raise ReadyError("the PR was created but gh pr view cannot find it")
    return created.number, created.url, False


def continued_branch(repo: Path, tools: Tools, number: int) -> str:
    """PR=N: open PR N's head branch, once this worktree's HEAD holds a commit of that PR (make sync-main PR=N)."""
    view = tools.gh(repo, ["pr", "view", str(number), "--json", "number,url,state,headRefName,isDraft,body"])
    if view.returncode != 0:
        raise ReadyError(f"gh pr view {number} failed: {(view.stdout + view.stderr).strip()}")
    try:
        data = json.loads(view.stdout)
        state, head = str(data["state"]), str(data["headRefName"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ReadyError(f"gh pr view {number} gave no state and head: {view.stdout.strip()}") from exc
    if state != "OPEN":
        raise ReadyError(f"PR #{number} is {state.lower()}; PR= continues an open PR only")
    check_branch(head)
    if not lines(git(repo, "ls-remote", "--heads", "origin", f"refs/heads/{head}")):
        raise ReadyError(f"PR #{number}'s branch {head} is not on origin")
    git(repo, "fetch", "-q", "origin", f"+refs/heads/{head}:refs/remotes/origin/{head}")
    base = git(repo, "merge-base", "HEAD", f"origin/{head}")
    if is_ancestor(repo, base, "origin/main"):
        raise ReadyError(f"HEAD holds no commit of PR #{number}: run make sync-main PR={number} before editing")
    return head


def ready(repo: Path, req: Request, tools: Tools | None = None) -> Shipped:
    tools = tools or Tools()
    say = tools.say
    if req.pr and (req.new_pr or req.branch or req.topic):
        raise ReadyError("PR=N ships to that PR's branch; it takes no NEW_PR, BRANCH or TOPIC")
    if req.new_pr and not (req.branch or req.topic):
        raise ReadyError("NEW_PR=1 needs TOPIC=<topic> (or BRANCH=agent/claude/<topic>) for the new PR's branch")
    if req.pr:
        check_worktree(repo)
        branch = continued_branch(repo, tools, req.pr)
        say(f"PR={req.pr}: HEAD goes to {branch}")
    else:
        stacking = req.new_pr and BRANCH.fullmatch(git(repo, "branch", "--show-current"))
        branch = check_place(repo, "" if stacking else req.branch, "" if stacking else req.topic)
        branch = shipping_branch(repo, tools, req, branch)
    if not req.msg.strip() and req.title.strip():
        req = replace(req, msg=req.title)
    name_check = private_name_check(repo)
    if name_check(req.msg) or name_check(req.title):
        raise ReadyError("MSG or TITLE holds the private name")
    attribution = read_attribution(repo)
    say(attribution.source)
    # the PR is opened, or its description updated, at the end: check the text before the long steps
    found = open_pr_of(repo, tools, branch)
    if not found:
        title, body = pr_text(req, "", attribution)
        if name_check(title) or name_check(body):
            raise ReadyError("the PR title or body holds the private name")
    elif req.body.strip():
        check_update(req, found, attribution, name_check)
    if not req.files:
        req = replace(req, files=tuple(changed_files(repo, req.notes)))
        say("FILES (every changed file): " + (" ".join(req.files) or "none"))
    stage_and_commit(repo, req, attribution)
    catch_up_own_branch(repo, branch, say)
    merge_main_if_needed(repo, say)
    base = git(repo, "merge-base", "HEAD", "origin/main")
    touched = set(git_paths(repo, "diff", "--name-only", base, "HEAD"))
    if not touched:
        raise ReadyError("the branch has no change against origin/main; nothing to ship")
    outputs = run_steps(repo, tools.regenerate, touched, say)
    run_steps(repo, tools.checks, touched, say)
    run_steps(repo, tools.data_tests, touched, say)
    changed = [p for p in dict.fromkeys(outputs) if lines(git(repo, "status", "--porcelain", "--", p))]
    if changed:
        commit(repo, changed, "chore: regenerate " + ", ".join(changed), attribution)
    dirty = lines(git(repo, "status", "--porcelain", "--untracked-files=no"))
    if dirty:
        say("left uncommitted (not in FILES): " + " ".join(d[3:] for d in dirty))
    push(repo, branch)
    head = git(repo, "rev-parse", "HEAD")
    kind = tools.pr_kind(repo)
    say(f"make pr-kind: {kind}")
    log: Path | None = None
    gate, draft = choose_gate(repo, tools, req, kind, touched)
    twin = subprocess.run(TWIN_NOTE, cwd=repo, input="\n".join(sorted(touched)), capture_output=True, text=True)
    gate += f"\n{twin.stdout.strip()}" if twin.returncode == 0 and twin.stdout.strip() else ""
    say(gate)
    if gate.startswith("remote"):
        log = remote_run(repo, tools, branch, head)
    number, url, updated = open_pr(repo, tools, req, branch, kind, attribution, name_check, draft)
    return Shipped(number, url, head, log, gate, draft, updated)


def choose_gate(repo: Path, tools: Tools, req: Request, kind: str, touched: set[str]) -> tuple[str, bool]:
    """(the gate's one line, whether the PR opens as a draft). The line starts "remote" when make remote runs."""
    if req.remote:
        return "remote: REMOTE=1 asks for it", False
    process = sorted(p for p in touched if p.startswith(PROCESS_DIRS) and not p.endswith((".md", ".txt")))
    if process:
        return f"remote: process code changed ({process[0]})", False
    if kind.startswith(("docs", "light")):
        return f"no remote run: a {kind.split(':', 1)[0]} change (make pr-kind); GitHub's check runs on the PR", False
    line = tools.private_gate(repo)
    if line.startswith("github:"):
        return (
            f"GitHub gate: {line.removeprefix('github:').strip()}; no make remote, the PR opens as a draft and "
            "make land marks it ready once `check` passed"
        ), True
    if not line.startswith("remote:"):
        line = f"remote: the private-reads check printed no verdict ({line!r})"
    return line, False


def unescape(text: str) -> str:
    """A value as typed, from the Makefile's --escaped form. A recipe line holds no newline, so the ready target
    writes each backslash as two backslashes and each newline as a backslash and n."""
    return re.sub(r"\\([\\n])", lambda m: "\n" if m.group(1) == "n" else "\\", text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--files", default="", help="the files to stage, separated by spaces")
    parser.add_argument("--msg", default="", help="the commit message")
    parser.add_argument(
        "--msg-file",
        default="",
        help="a .md or .txt file holding the commit message (in place of --msg, for a message of more than one line)",
    )
    parser.add_argument("--title", default="", help="the PR title (default: the first line of --msg)")
    parser.add_argument("--body", default="", help="the PR body")
    parser.add_argument(
        "--body-file",
        default="",
        help="a .md or .txt file holding the PR body (with an open PR: "
        "added to its description under an Update heading)",
    )
    parser.add_argument(
        "--replace-body",
        action="store_true",
        help="with an open PR, the body replaces its description (REPLACE_BODY=1)",
    )
    parser.add_argument("--branch", default="", help="agent/claude/<topic>: rename an isolation worktree's branch")
    parser.add_argument(
        "--topic",
        default="",
        help="<topic>: rename an isolation worktree's branch to agent/claude/<topic> (when --branch is not given)",
    )
    parser.add_argument("--remote", action="store_true", help="run make remote whatever the gate says (REMOTE=1)")
    parser.add_argument(
        "--new-pr",
        action="store_true",
        help="a new branch agent/claude/<topic> and PR, stacked on this branch's open PR (NEW_PR=1)",
    )
    parser.add_argument(
        "--pr",
        type=int,
        default=0,
        metavar="N",
        help="push to open PR N's branch from this worktree, after make sync-main PR=N (PR=N)",
    )
    parser.add_argument(
        "--escaped",
        action="store_true",
        help="the text values carry backslash escapes (the Makefile's form, so that MSG and BODY may hold newlines)",
    )
    args = parser.parse_args(argv)
    if args.escaped:
        for name in ("files", "msg", "msg_file", "title", "body", "body_file", "branch", "topic"):
            setattr(args, name, unescape(getattr(args, name)))
    try:
        if args.msg and args.msg_file:
            raise ReadyError("give MSG or MSG_FILE, not both")
        msg = read_body_file(Path.cwd(), args.msg_file, "MSG_FILE") if args.msg_file else args.msg
        body = read_body_file(Path.cwd(), args.body_file) if args.body_file else args.body
        shipped = ready(
            Path.cwd(),
            Request(
                tuple(args.files.split()),
                msg,
                args.title,
                body,
                args.branch,
                args.remote,
                args.topic,
                (args.body_file, args.msg_file),
                args.replace_body,
                args.new_pr,
                args.pr,
            ),
        )
    except (OSError, ReadyError) as exc:
        print(f"make ready: {exc}", file=sys.stderr)
        return 1
    print(
        f"PR #{shipped.pr} {shipped.url}{' (draft)' if shipped.draft else ''}"
        f"{' (description updated)' if shipped.body_updated else ''}"
    )
    print(f"head {shipped.head}")
    print(f"gate {shipped.gate}")
    print(f"remote log {shipped.log if shipped.log else '(none: no make remote run)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
