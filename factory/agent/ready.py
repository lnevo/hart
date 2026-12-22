#!/usr/bin/env hart-python
"""Ship a lane's work from its worktree: commit, merge main when the rule says so, check, push, remote run, PR.

    make ready TITLE="fix(x): what changed" BODY_FILE=path  [FILES= MSG= MSG_FILE= BODY= BRANCH= TOPIC= REMOTE=1 PR=N]

Run at the top of an agent worktree (under .claude/worktrees/); each step stops the run with a message on failure:

1. Refuse the main checkout, a subfolder, `main` and branches not `agent/claude/*`; a `worktree-agent-*` branch is
   renamed to BRANCH=, else agent/claude/<TOPIC or folder name>. Title and body are checked here; BODY_FILE and
   MSG_FILE are .md or .txt files inside the worktree, the main checkout's .claude/progress/ or the temp folders,
   never private; a relative one is looked for in the worktree, then the main checkout. ETA=HH:MM or +Nm is
   posted for the PR's lane; with none, a passed lane or project ETA moves forward (eta.py, R56).
2. Stage FILES by name, or with none every changed file by name (CREDENTIAL_LIKE names stop it); never `git add
   -A`, a directory, .env.local, credentials or tools/cats/src-repo/. Commit with MSG (default TITLE; on a push to
   an open PR, then BODY's first line, ready_text.default_msg) and the attribution lines, MSG trailers with their
   keys dropped. A named file the branch already commits is skipped, so the same command runs again after a fix.
3. Merge the branch's own origin tip when HEAD lacks it (update-branch), then `origin/main` only when both changed a
   shared file (merging.md). A conflict aborts, stops and writes a friction event (events.py).
4. After the merge, fast_checks runs the ux changed pages as warnings, then public text (R26), which stops the run.
5. Each check runs in one place (owner 12-20 Q4): CI's guards and check.sh hold ruff, mypy,
   boundaries, the ratchets and the static jobs, and the unit tests run once, in GitHub's check.
6. Commit changed regenerated outputs by name; push to the branch's own name (`-u`, never forced) unless origin moved.
7. The gate, in one line. REMOTE=1 runs `make remote CMD="./factory/check.sh"`, logged to LOG_DIR; it must end ALL
   PASSED, else no PR opens. When a changed path feeds a step that reads a private file (`changed_kind.py --git
   --private`), the plan checks run here (ready_private.py, D1220-9fd5 A). GitHub's `check` runs the suites (D1214-b34d),
   a full change runs the portal check here (CI skips it), the PR is a draft, a line names skips.
8. Open the PR with TITLE (default: MSG's first line), BODY or BODY_FILE, the Overlap lines (ready_overlap.py) and the
   footer. With the PR open, the body goes under `## Update <date time>` at the end of its description (or replaces it,
   REPLACE_BODY=1); the title stays. An untracked BODY_FILE in the worktree is then removed. Print number, head, log.

It never merges a PR, deploys or touches a layout host: gh is called only for `pr view`, `pr create`, `pr list` (PR_LIST)
and `pr edit <number of this branch's PR> --body-file` (GH_ALLOWED); git pushes only HEAD to the branch's own name. The
attribution lines: HART_READY_ATTRIBUTION names a JSON file ({"commit": [lines], "pr": [lines]}) used as written, with no
session swap. Else, with CLAUDE_CODE_BRIDGE_SESSION_ID set, .claude/ready-attribution.json (gitignored, in the main
checkout) supplies them and every session_<id> becomes that id. With neither set there are no attribution lines and the
run prints one line; it does not stop. The subagent guard sees only the `make ready` command line, so
this script holds the rules its git and gh calls need: place and branch, files, push, the gh allowlist and the
private-name check on MSG, TITLE and the body.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from typing import Any
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

hartlib.root.use("factory/agent")
from ready_text import (  # noqa: E402,F401
    BODY_SUFFIXES,
    DRAFT_NOTE,
    FOOTER_LINE,
    FOOTER_MARKER,
    FORBIDDEN_NAMES,
    LIGHT_NOTE,
    SESSION_ENV,
    SESSION_ID,
    TRAILER,
    Attribution,
    PrText,
    PrView,
    ReadyError,
    Request,
    BODY_ENV,
    body_env,
    check_update,
    without_unpushed_update,
    default_msg,
    drop_body_file,
    kept_description,
    pr_body,
    pr_text,
    read_body_file,
    with_session,
    without_trailers,
)
from quiet_log import Tee, log_path  # noqa: E402
from ready_failures import Refusals, Run, collect, keep_log, log_run  # noqa: E402
import run_progress  # noqa: E402
import time_to_land  # noqa: E402
from ready_lane import Scope, project_lane_line, scope_gate, unowned_note  # noqa: E402
from ready_text import with_lane_line  # noqa: E402
from ready_overlap import body_section, overlap_lines  # noqa: E402
from worktree_busy import AGENT_LOCK, HART_LOCK, WAS  # noqa: E402
from ready_tools import (  # noqa: E402,F401
    BASE_KEY,
    BRANCH,
    GH_ALLOWED,
    LOG_DIR,
    PRIVATE_GATE,
    READY_STEPS,
    REGENERATE,
    UX_CHANGED,
    CiSkip,
    Failures,
    GhRun,
    Step,
    Tools,
    ci_skip_line,
    default_gh,
    default_pr_kind,
    default_private_gate,
    default_portal,
    default_mac_slot,
    default_remote,
    default_golden,
    git,
    git_paths,
    is_ancestor,
    lines,
    load,
    run,
    runnable,
    say_line,
    timed_parts,
)
from ready_github import (  # noqa: E402,F401
    PASS_LINE,
    PROCESS_DIRS,
    CHECK_FAILED,
    check_friction,
    check_text_first,
    choose_gate,
    edit_open_pr,
    gh_with_body,
    kept_base,
    open_pr,
    open_pr_of,
    pr_base,
    pr_view,
    refuse_finished,
    fast_checks,
    timed,
    gate_run,
)

ISOLATION_BRANCH = re.compile(r"worktree-(agent-[A-Za-z0-9]+|wf_[A-Za-z0-9_-]+)")  # Agent tool or workflow worktree
# why: make puts its command-line values (the Makefile ready target's) in a recipe's environment
MAKE_VARS = frozenset(
    "MAKEFLAGS MFLAGS MAKELEVEL MAKEOVERRIDES BG ETA NEW_PR ONEOFF PR REMOTE REPLACE_BODY VERBOSE BODY BODY_FILE "
    "BRANCH FILES FORCE_PUSH_RED MSG MSG_FILE TITLE TOPIC".split()
)
ATTRIBUTION_ENV = "HART_READY_ATTRIBUTION"
ATTRIBUTION_FILE = ".claude/ready-attribution.json"
WORKTREES = ".claude/worktrees"
NAME_CHECK = "ops/hart-ops/card_pipeline/private_name.py"
FORBIDDEN_PREFIX = "tools/cats/src-repo"
CREDENTIAL_LIKE = re.compile(
    r"(^|/)(\.env[^/]*|[^/]*credential[^/]*|[^/]*secret[^/]*|id_(rsa|dsa|ecdsa|ed25519)[^/]*"
    r"|[^/]*\.(pem|key|p12|pfx|keystore)|\.netrc|\.npmrc|\.pypirc|[^/]*token[^/]*"
    r"|settings\.local\.json)$",
    re.I,
)
TWIN_NOTE = (sys.executable, "tools/signal_twin/twin_warning.py", "--stdin")  # a note on the gate line, never a gate


@dataclass(frozen=True)
class Shipped:
    pr: int
    url: str
    head: str
    log: Path | None
    gate: str = ""  # the gate's one line: why make remote ran or did not
    draft: bool = False
    body_updated: bool = False
    after_red: bool = False  # the PR's check had failed before this push: a retry (time_to_land.note_pr)


def check_place(repo: Path, rename_to: str = "", topic: str = "", keep: bool = False) -> str:
    """The branch name, once `repo` is the top of an agent worktree on an agent/claude/* branch. An isolation
    worktree's worktree-agent-* branch is renamed to `rename_to`, else agent/claude/<topic or folder name>."""
    git_dir = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-dir"))
    common = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    if git_dir == common:
        raise ReadyError("this is the main checkout; run make ready in your agent worktree")
    top = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()
    if top != repo.resolve():
        raise ReadyError(f"run make ready at the top of the worktree ({top}), not in a subfolder")
    if top.parent != (common.parent / WORKTREES).resolve():
        raise ReadyError(f"{top} is not an agent worktree under {common.parent / WORKTREES}")
    current = git(repo, "branch", "--show-current")
    if keep:
        return current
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


def private_name_check(repo: Path) -> Callable[[str], bool]:
    """The repo's fingerprint check (main_guard uses the same file). Raises when it cannot load: fail closed."""
    try:
        check: Callable[[str], bool] = load(repo / NAME_CHECK).contains_private_name
    except (OSError, AttributeError) as exc:
        raise ReadyError(f"the private-name check could not load ({NAME_CHECK})") from exc
    return check


def load_attribution(path: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReadyError(
            f"no attribution lines: {path} is missing or not JSON; the main session writes it "
            f'({{"commit": [...], "pr": [...]}}) or sets {ATTRIBUTION_ENV}'
        ) from exc
    found: dict[str, tuple[str, ...]] = {}
    for key in ("commit", "pr"):
        value = data.get(key) if isinstance(data, dict) else None
        if not (isinstance(value, list) and value and all(isinstance(v, str) for v in value)):
            raise ReadyError(f"{path}: {key!r} must be a list of lines")
        found[key] = tuple(value)
    return found["commit"], found["pr"]


def read_attribution(repo: Path) -> Attribution:
    # why: D1214-9ab2: the checkout file is a Claude session's; a Cursor run must not copy those lines
    named = os.environ.get(ATTRIBUTION_ENV, "").strip()
    session = os.environ.get(SESSION_ENV, "")
    if named:
        path = Path(named)
        commit, pr = load_attribution(path)
        return Attribution(commit, pr, f"attribution: lines from {path} ({ATTRIBUTION_ENV}, no session swap)")
    if not SESSION_ID.fullmatch(session):
        return Attribution((), (), f"attribution: none ({SESSION_ENV} is not set and {ATTRIBUTION_ENV} is not set)")
    path = main_checkout(repo) / ATTRIBUTION_FILE
    commit, pr = load_attribution(path)
    return with_session(Attribution(commit, pr), path, session)


def commit(repo: Path, paths: Sequence[str], message: str, attribution: Attribution) -> None:
    # A path gone from both the worktree and the index is a deletion already staged (the old side of a move):
    # `git add` refuses it, and the commit takes it as staged.
    env = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
    indexed = set(git_paths(repo, "ls-files", "--cached", "--", *paths)) if paths else set()
    to_add = [p for p in paths if (repo / p).exists() or os.path.normpath(p) in indexed]
    if to_add:
        run(repo, "git", "add", "--", *to_add, env=env)
    text = without_trailers(message, attribution.commit)
    if attribution.commit:
        text += "\n\n" + "\n".join(attribution.commit)
    text += "\n"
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
        pr = f" (PR={req.pr})" if req.pr else ""
        raise ReadyError(
            f"MSG is needed to commit FILES ({' '.join(sorted(named))}): run the same make ready{pr} again with "
            'MSG="<what changed>" added, keeping its FILES, TOPIC, BRANCH and NEW_PR'
        )
    commit(repo, sorted(named), req.msg, attribution)


def merge_main_if_needed(repo: Path, say: Callable[[str], None]) -> bool:
    """Merge origin/main when main and the branch change a shared path (style_merge.merge_if_needed); True when merged."""
    try:
        return bool(
            load("style_merge.py").merge_if_needed(
                repo,
                "origin/main",
                say,
                lambda paths, msg: commit(repo, paths, msg, read_attribution(repo)),
                ReadyError,
            )
        )
    except ReadyError as e:
        if "conflicts in:" in str(e):
            conflict_friction(repo, "origin/main", str(e))
        raise


def conflict_friction(repo: Path, ref: str, text: str) -> None:
    try:
        import events

        branch = git(repo, "branch", "--show-current")
        events.friction("conflict", f"make ready: {text}", tool="ready", ref=ref, branch=branch)
    except (ImportError, OSError, ValueError, ReadyError) as exc:  # why: a record; the conflict's stop stays the error
        print(f"make ready: friction event not written: {exc}", file=sys.stderr)


def merge_or_stop(repo: Path, ref: str, name: str) -> None:
    done = subprocess.run(["git", "merge", "--no-edit", ref], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        conflicts = git_paths(repo, "diff", "--name-only", "--diff-filter=U")
        subprocess.run(["git", "merge", "--abort"], cwd=repo, capture_output=True)
        detail = f"; conflicts in: {' '.join(conflicts)}" if conflicts else f":\n{done.stdout}{done.stderr}"
        if conflicts:
            conflict_friction(repo, name, f"merging {name} failed and was aborted{detail}")
        raise ReadyError(f"merging {name} failed and was aborted" + detail)


def catch_up_own_branch(repo: Path, branch: str, say: Callable[[str], None]) -> None:
    if not (tip := next(iter(git(repo, "ls-remote", "--heads", "origin", f"refs/heads/{branch}").split()), "")):
        return
    git(repo, "fetch", "-q", "origin", f"refs/heads/{branch}")
    if is_ancestor(repo, tip, "HEAD"):
        return
    say(f"origin/{branch} has commits this worktree lacks (gh pr update-branch): merging them first")
    merge_or_stop(repo, tip, f"origin/{branch}")


def run_steps(
    repo: Path,
    steps: Sequence[Step],
    touched: set[str],
    say: Callable[[str], None],
    note: Callable[[str], None] | None = None,
) -> list[str]:
    """Run each step; the outputs of the ones that ran."""
    outputs: list[str] = []
    for step in steps:
        if step.only_if_changed and not any(p.startswith(step.only_if_changed) for p in touched):
            continue
        (note or say)(f"{step.name}: {shlex.join(step.argv)}")
        # why: make ready BG=1's MAKEFLAGS would reach the make calls of the tests a step runs (test_ready_rules)
        env = {k: v for k, v in os.environ.items() if k not in MAKE_VARS}
        done = subprocess.run(step.argv, cwd=repo, capture_output=True, text=True, env=env)
        if done.returncode != 0:
            tail = (done.stdout + done.stderr).strip()[-4000:]
            raise ReadyError(f"{step.name} failed ({done.returncode}):\n{tail}")
        if step.show_output and done.stdout.strip():
            say(done.stdout.strip())
        outputs.extend(step.outputs)
    return outputs


def run_every(
    repo: Path, steps: Sequence[Step], touched: set[str], say: Callable[[str], None], note: Callable[[str], None]
) -> None:
    failed: list[str] = []  # why: lane FC; every step runs, then Failures names each one that failed
    for step in steps:
        try:
            run_steps(repo, [step], touched, say, note)
        except ReadyError as exc:
            failed.append(str(exc))
        except OSError as exc:  # why: lane FC; a missing program is one more failure, not the end of the pass
            failed.append(f"{step.name} did not start: {exc}")
    if failed:
        raise Failures(failed)


def push(repo: Path, branch: str) -> None:
    """HEAD to the branch's own name on origin; never main, never forced."""
    check_branch(branch)
    try:
        git(repo, "push", "-q", "-u", "origin", f"HEAD:refs/heads/{branch}")
    except ReadyError as e:
        if re.search(r"non-fast-forward|fetch first|\[rejected\]", str(e)):
            raise ReadyError(f"origin/{branch} moved (make land updated it?): run make ready again") from e
        raise


CLAUDE_FOLDER = re.compile(r"wf_[0-9a-f]{8}-[0-9a-f]{3}-\d+|agent-a[0-9a-f]{16,17}")


def lock_lane(repo: Path, branch: str, say: Callable[[str], None]) -> None:
    try:
        top, gitdir = git(repo, "rev-parse", "--show-toplevel", "--absolute-git-dir").splitlines()
        held = (Path(gitdir) / "locked").read_text().strip() if (Path(gitdir) / "locked").exists() else None
        claude = held is not None and held.startswith(AGENT_LOCK) and re.search(r"\bpid \d+", held) is not None
        if not CLAUDE_FOLDER.fullmatch(Path(top).name) or (held is not None and not claude):
            return
        ours = f"{HART_LOCK} lane branch {branch}" + (f"{WAS}{held}" if held else "")
        if held:
            git(repo, "worktree", "unlock", top)
        try:
            git(repo, "worktree", "lock", "--reason", ours, top)
        except ReadyError:
            if held:  # why: put Claude Code's lock back, so a failure changes nothing
                git(repo, "worktree", "lock", "--reason", held, top)
            raise
    except (OSError, ValueError, ReadyError) as e:
        say(f"warning: worktree not locked against Claude Code's cleanup: {' '.join(str(e).split())}")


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


def start_branch(repo: Path, tools: Tools, req: Request) -> tuple[str, PrView | None]:
    # why: the branch, and its PR as gh saw it at the start (open: a push to it; check red: the push is a retry)
    if req.pr and (req.new_pr or req.branch or req.topic):
        raise ReadyError("PR=N ships to that PR's branch; it takes no NEW_PR, BRANCH or TOPIC")
    if req.new_pr and not (req.branch or req.topic):
        raise ReadyError("NEW_PR=1 needs TOPIC=<topic> (or BRANCH=agent/claude/<topic>) for the new PR's branch")
    own = req.pr or (req.new_pr and BRANCH.fullmatch(git(repo, "branch", "--show-current")))
    view = None if req.new_pr else pr_view(repo, tools, str(req.pr or git(repo, "branch", "--show-current")))
    refuse_finished(view)  # why: before the ETA gate and any rename, so a refusal changes nothing
    check_friction(view)
    say = tools.say
    # why: a new PR's inferred Lane line is not in BODY yet; the gate must see it, or ETA= is dropped
    gate_req = req
    if view is None:
        inferred = project_lane_line((), git(repo, "branch", "--show-current"), repo)
        gate_req = replace(req, body=with_lane_line(req.body, inferred))
    tools.eta_gate(gate_req, view, say)  # why: before any rename, so its warning shows first
    branch = check_place(repo, "" if own else req.branch, "" if own else req.topic, keep=bool(req.pr))
    try:
        continued = str(load("ready_pr.py").continued(repo, tools.gh, req.pr, BRANCH.fullmatch))
    except ValueError as exc:
        raise ReadyError(str(exc)) from exc
    return continued or shipping_branch(repo, tools, req, branch), view


def commit_and_check(repo: Path, tools: Tools, req: Request, branch: str, attribution: Attribution) -> set[str]:
    if not req.files:
        req = replace(req, files=tuple(changed_files(repo, req.notes)))
        tools.note("FILES (every changed file): " + (" ".join(req.files) or "none"))
    stage_and_commit(repo, req, attribution)
    tools.progress("merge")
    catch_up_own_branch(repo, branch, tools.say)
    with tools.substep("merge-main"):  # why: lane T6b; its own sub-step row, the ready-merge-main series
        merge_main_if_needed(repo, tools.say)  # why: D1214-636a; make ready prints whether it merged main
    base = git(repo, "merge-base", "HEAD", "origin/main")
    touched = set(git_paths(repo, "diff", "--name-only", base, "HEAD"))
    if not touched:
        raise ReadyError("the branch has no change against origin/main; nothing to ship")
    tools.progress("checks")

    def regen(steps: Sequence[Step]) -> list[str]:
        return run_steps(repo, steps, touched, tools.say, tools.note)

    outputs = [o for step in tools.regenerate for o in timed(tools, step, touched, regen)]
    # why: committed before the checks, so they check the tree that is pushed
    changed = [p for p in dict.fromkeys(outputs) if lines(git(repo, "status", "--porcelain", "--", p))]
    if changed:
        with tools.substep("commit-regenerated"):
            commit(repo, changed, "chore: regenerate " + ", ".join(changed), attribution)
    # why: lane FC; every fast check runs and all failures show at once, before the golden gate, push and remote run
    fast_checks(repo, tools, touched, lambda steps: run_every(repo, steps, touched, tools.say, tools.note))
    tools.progress("tests")
    if tools.golden:  # why: G0; the outputs of HEAD against its merge base's cached snapshot (D1213-8624)
        tools.golden(repo, base, tools.say)
    dirty = lines(git(repo, "status", "--porcelain", "--untracked-files=no"))
    if dirty:
        tools.say("left uncommitted (not in FILES): " + " ".join(d[3:] for d in dirty))
    return touched


def added_files(repo: Path, paths: set[str]) -> tuple[str, ...]:
    on_main = (
        set(git_paths(repo, "ls-tree", "-r", "--name-only", "origin/main", "--", *sorted(paths))) if paths else set()
    )
    return tuple(sorted(p for p in paths if p not in on_main and (repo / p).is_file()))


def check_scope(repo: Path, tools: Tools, req: Request, branch: str, attribution: Attribution) -> Request:
    # why: F13: before the commit, so a refusal leaves the tree as it was; a PR already open is never refused
    if req.pr or open_pr_of(repo, tools, branch):
        return req
    planned = branch_files(repo) | {os.path.normpath(p) for p in (req.files or changed_files(repo, req.notes))}
    line = project_lane_line(planned, branch, repo)
    session = next((m.group(0) for t in attribution.commit if (m := SESSION_ID.search(t))), "")
    scope = Scope(req.body, line, added_files(repo, planned), session, branch)
    body = scope_gate(scope, lambda args: tools.gh(repo, args), req.oneoff, tools.say)
    return req if body == req.body else replace(req, body=body)


def start_refusals(
    repo: Path, tools: Tools, req: Request, branch: str, attribution: Attribution
) -> tuple[Request, str]:
    # why: lane ready-failures; the scope (ONEOFF), the body and the repeat-red gate's pending run all show in one refusal
    held: dict[str, Any] = {"req": req, "first": ""}

    def scope() -> None:
        held["req"] = check_scope(repo, tools, req, branch, attribution)

    def body() -> None:
        held["first"] = check_text_first(
            repo, tools, branch, PrText(held["req"], "", attribution, private_name_check(repo))
        )

    try:
        collect([scope, body])
    except Refusals as exc:
        pending = load("ready_repeat.py").pending(repo, open_pr_of(repo, tools, branch)) if tools.repeat_red else ""
        raise Refusals([*exc.parts, pending] if pending else exc.parts) from exc
    return held["req"], held["first"]


def ready(repo: Path, req: Request, tools: Tools | None = None) -> Shipped:
    tools = tools or Tools()
    branch, view = start_branch(repo, tools, req)
    is_open = bool(view and view.state == "OPEN")
    after_red = is_open and bool(view and view.check in CHECK_FAILED)
    if not req.msg.strip():  # why: a new PR still needs TITLE or MSG; only a push to an open PR may take neither
        req = replace(req, msg=default_msg(req, branch) if is_open else req.title)
    name_check = private_name_check(repo)
    if name_check(req.msg) or name_check(req.title):
        raise ReadyError("MSG or TITLE holds the private name")
    attribution = read_attribution(repo)
    tools.note(attribution.source)
    req, first = start_refusals(repo, tools, req, branch, attribution)
    with body_env(first):
        tools.progress("commit")
        touched = commit_and_check(repo, tools, req, branch, attribution)
    tools.progress("push")
    if tools.repeat_red is not None:  # why: CM-2; before the push and the body edit, so a refusal changes nothing
        tools.repeat_red(repo, open_pr_of(repo, tools, branch), branch, tools.say)
    head = git(repo, "rev-parse", "HEAD")
    kind = tools.pr_kind(repo)
    tools.note(f"make pr-kind: {kind}")
    gate, draft = choose_gate(repo, tools, req, kind, touched)
    twin = subprocess.run(TWIN_NOTE, cwd=repo, input="\n".join(sorted(touched)), capture_output=True, text=True)
    gate += f"\n{twin.stdout.strip()}" if twin.returncode == 0 and twin.stdout.strip() else ""
    tools.note(gate)  # why: main prints it again as the "gate" result line
    found, notes = overlap_lines(repo, touched, branch, lambda args: tools.gh(repo, args), main_checkout(repo))
    for line in [*notes, *found]:
        tools.say(line)
    section = body_section(found)
    if section and req.body.strip() and not name_check(section):
        req = replace(req, body=f"{req.body.rstrip()}\n\n{section}")
    # why: after the ETA gate, which reads BODY as given; the line files a new PR under its project
    req = replace(req, lane_line=project_lane_line(touched, branch, repo))
    text = PrText(req, kind, attribution, name_check)
    edited = edit_open_pr(repo, tools, text, branch, head)
    push(repo, branch)
    lock_lane(repo, branch, tools.say)  # why: WL-1; Claude Code's worktree cleanup never lifts a lock it did not write
    # why: lane F17; win_run.sh's exit 3 (Windows unreachable) sends the remote run to a free Mac heavy slot, one line
    tools.progress("gate")
    log, full = gate_run(repo, tools, branch, head, gate), kind.startswith("full")  # why: make remote or neither
    if log is None and full and tools.portal:  # why: D1214-b34d; no Windows rerun of check.sh
        tools.say(tools.portal(repo))
    # why: a remote check.sh of a docs or light change runs no unit suite (check.sh's changed_kind.py paths)
    tools.say(ci_skip_line(log is not None and full, plan_ran=gate.startswith("plan checks")))
    tools.progress("pr")
    number, url, _ = open_pr(repo, tools, text, branch, draft)
    if not edited and (unowned := unowned_note(req.body, req.lane_line)):
        tools.say(unowned)
    tools.say(tools.owner(number, branch, head, repo))
    tracked = lambda file: bool(git_paths(repo, "ls-files", "--", str(file)))  # noqa: E731
    if dropped := drop_body_file(repo, req.notes[0] if req.notes else "", tracked):
        tools.say(dropped)
    return Shipped(number, url, head, log, gate, draft, edited, after_red)


def unescape(text: str) -> str:
    """A value as typed, from the Makefile's --escaped form. A recipe line holds no newline, so the ready target
    writes each backslash as two backslashes and each newline as a backslash and n."""
    return re.sub(r"\\([\\n])", lambda m: "\n" if m.group(1) == "n" else "\\", text)


def build_parser() -> argparse.ArgumentParser:
    options = {
        "files": (False, "the files to stage, separated by spaces"),
        "msg": (False, "the commit message"),
        "msg_file": (False, "a .md or .txt file holding the commit message (in place of --msg, for long ones)"),
        "title": (False, "the PR title (default: the first line of --msg)"),
        "body": (False, "the PR body"),
        "body_file": (False, "a .md or .txt file holding the PR body (with an open PR: added under an Update heading)"),
        "branch": (False, "agent/claude/<topic>: rename an isolation worktree's branch"),
        "topic": (False, "<topic>: rename an isolation worktree's branch to agent/claude/<topic> (without --branch)"),
        "replace_body": (True, "with an open PR, the body replaces its description (REPLACE_BODY=1)"),
        "remote": (True, "run make remote whatever the gate says (REMOTE=1)"),
        "new_pr": (True, "a new branch agent/claude/<topic> and PR, stacked on this branch's open PR (NEW_PR=1)"),
        "eta": (False, "HH:MM or +Nm: the new ETA of the PR's lane, posted before anything else (ETA=)"),
        "oneoff": (True, "file a new PR under Unowned though it adds an ADR or its session has another (ONEOFF=1)"),
        "escaped": (True, "the values carry backslash escapes (the Makefile's form: MSG and BODY hold newlines)"),
        "verbose": (True, "print every step line, not only the result lines and the log's path (VERBOSE=1)"),
    }
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    for name, (flag, text) in options.items():
        kind = {"action": "store_true"} if flag else {"default": ""}
        parser.add_argument("--" + name.replace("_", "-"), help=text, **kind)  # type: ignore[arg-type]
    parser.add_argument("--pr", type=int, default=None, help="push to open PR N's branch, after make sync-main PR=N")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.pr is not None and args.pr < 1:
        parser.error("--pr takes an open PR's number (1 or more)")
    if args.escaped:
        for name, value in list(vars(args).items()):
            if isinstance(value, str):
                setattr(args, name, unescape(value))
    with Tee(log_path("ready", Path.cwd().name), args.verbose) as tee:
        return ship(args, tee)


def ship(args: argparse.Namespace, tee: Tee) -> int:
    where = f"full log: {tee.path}" if tee.path else "no full log"
    # why: lane P1; a progress line per step in both logs (this one and bgjob's), with an ETA from past runs
    steps = run_progress.Steps("make ready", "ready", READY_STEPS, tee.say, run_progress.past("ready"))
    if Path.cwd().resolve() != hartlib.root.REPO_ROOT.resolve():
        steps.log = lambda *_: None  # why: a test's temporary repo; its seconds would skew the real ETAs
    else:
        run_progress.begin_run()  # why: D1220-2b96 A; run=<id> on every row of this run, step rows net of waits
    steps.step("start")
    code, error, began = 1, "", time.monotonic()
    try:
        shipped = ship_run(args, tee, steps)
        code = 0  # why: the run passed once ready() returns; a failure writing the report below is not a failed run
    except (OSError, ReadyError) as exc:
        error = str(exc)
        steps.finish(False)
        tee.write(f"make ready: {exc}")
        print(f"make ready: {exc}\n{where}", file=sys.stderr)
        return 1
    finally:  # why: a crash too; a run's event is how the context trial counts make ready runs
        run_progress.end_run()
        kept = keep_log(tee.path, time.strftime("%Y%m%d-%H%M%S")) if code else None
        run = Run(round(time.monotonic() - began), kept)
        log_run(Path.cwd(), code, steps.stopped or (steps.current[0] if steps.current else ""), error, run)
    # why: lane H2; the pr row (written by finish) names the PR, its tries, its pushes and first start
    time_to_land.note_pr(shipped.pr, after_red=shipped.after_red)
    steps.finish(True)
    tee.say(
        f"PR #{shipped.pr} {shipped.url}{' (draft)' if shipped.draft else ''}"
        f"{' (description updated)' if shipped.body_updated else ''}"
    )
    tee.say(f"head {shipped.head}")
    tee.say(f"gate {shipped.gate}")
    tee.say(f"remote log {shipped.log if shipped.log else '(none: no make remote run)'}")
    tee.say(where)
    return 0


def ship_run(args: argparse.Namespace, tee: Tee, steps: run_progress.Steps) -> Shipped:
    if args.msg and args.msg_file:
        raise ReadyError("give MSG or MSG_FILE, not both")
    msg = read_body_file(Path.cwd(), args.msg_file, "MSG_FILE") if args.msg_file else args.msg
    body = read_body_file(Path.cwd(), args.body_file) if args.body_file else args.body
    same = {k: getattr(args, k) for k in ("title", "branch", "remote", "topic", "replace_body", "new_pr", "eta")}
    # why: the Makefile's ready recipe passes no ONEOFF flag; make puts ONEOFF=1 in the recipe's environment
    same["oneoff"] = args.oneoff or os.environ.get("ONEOFF", "") in {"1", "yes", "true"}
    notes = (args.body_file, args.msg_file)
    req = Request(tuple(args.files.split()), msg, body=body, notes=notes, pr=args.pr or 0, **same)
    tools = Tools()
    tools.say, tools.detail = tee.say, tee.detail
    tools.portal = default_portal
    tools.mac_slot = default_mac_slot
    tools.progress, tools.substep = steps.step, steps.sub
    timed_parts(tools, default_golden, load("ready_repeat.py").gate)  # why: a sub-step row each (D1220-2b96 A)
    return ready(Path.cwd(), req, tools)


if __name__ == "__main__":
    sys.exit(main())
