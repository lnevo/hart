"""make ready's git helpers (split from ready.py): stage and commit FILES, catch up the branch, lock the lane."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from ready_text import FORBIDDEN_NAMES, Attribution, ReadyError, Request, without_trailers
from ready_tools import git, git_paths, is_ancestor, lines, load, run
from worktree_busy import AGENT_LOCK, HART_LOCK, WAS

NAME_CHECK = "ops/hart-ops/card_pipeline/private_name.py"
FORBIDDEN_PREFIX = "tools/cats/src-repo"
NO_CHANGE = "no change to stage"
CLAUDE_FOLDER = re.compile(r"wf_[0-9a-f]{8}-[0-9a-f]{3}-\d+|agent-a[0-9a-f]{16,17}")


def branch_files(repo: Path) -> set[str]:
    """The files the branch's own commits change since its merge base with origin/main ({} when there is none)."""
    try:
        base = git(repo, "merge-base", "HEAD", "origin/main")
    except ReadyError:
        return set()
    return set(git_paths(repo, "diff", "--name-only", base, "HEAD"))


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
        raise ReadyError('MSG="..." is needed to commit FILES')
    commit(repo, sorted(named), req.msg, attribution)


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


def added_files(repo: Path, paths: set[str]) -> tuple[str, ...]:
    on_main = (
        set(git_paths(repo, "ls-tree", "-r", "--name-only", "origin/main", "--", *sorted(paths))) if paths else set()
    )
    return tuple(sorted(p for p in paths if p not in on_main and (repo / p).is_file()))
