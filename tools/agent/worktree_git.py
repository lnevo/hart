from __future__ import annotations

import functools
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path


class GitCommandError(RuntimeError):
    pass


def git(*args: str, cwd: str | Path) -> str:
    # why: a caller that expects a failure (an unset ref, an offline fetch) catches GitCommandError
    command = f"git {' '.join(args)}"
    try:
        done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired as err:
        raise GitCommandError(f"{command} took over 60 s in {cwd}") from err
    except OSError as err:
        raise GitCommandError(f"{command} could not run in {cwd}: {err}") from err
    if done.returncode != 0:
        raise GitCommandError(f"{command} failed in {cwd}: {done.stderr.strip() or f'exit {done.returncode}'}")
    return done.stdout.strip()


def git_run(*args: str, cwd: str | Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=120)


def git_ok(*args: str, cwd: str | Path) -> bool:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, timeout=60).returncode == 0


def branch_head(branch: str, cwd: str | Path) -> str | None:
    try:
        return git("rev-parse", "--verify", "-q", f"refs/heads/{branch}", cwd=cwd)
    except GitCommandError:
        return None


def commit_time(commit: str, cwd: str) -> datetime:
    return datetime.fromisoformat(git("log", "-1", "--format=%cI", commit, cwd=cwd))


@functools.cache
def extras_on_base(main: str, merged: str, head: str, base: str) -> int | None:
    # why: a merge commit has no patch for git cherry; merge-tree giving base's own tree says it adds nothing
    if not git_ok("merge-base", "--is-ancestor", merged, head, cwd=main):
        return None
    try:
        new = [m for m in git("cherry", base, head, merged, cwd=main).splitlines() if m.startswith("+")]
        merges = git("rev-list", "--merges", head, f"^{merged}", f"^{base}", cwd=main).splitlines()
        if not new and not merges:
            return 0
        same = git("merge-tree", "--write-tree", base, head, cwd=main) == git("rev-parse", f"{base}^{{tree}}", cwd=main)
    except GitCommandError:
        return None
    return 0 if same else len(new) + len(merges)


def inside(path: str, keep: list[str]) -> bool:
    path = os.path.realpath(path)
    for k in keep:
        k = os.path.realpath(k)
        if k == path or k.startswith(path + os.sep):
            return True
    return False


def under(path: str, folder: str) -> bool:
    folder = os.path.realpath(folder)
    return os.path.realpath(path).startswith(folder + os.sep)


# why: make ready's BODY_FILE, left untracked at the top of a lane's worktree; the PR body holds its text
LEFTOVER = re.compile(r"\?\? (pr-body[^/\"]*\.md)")


def leftovers(path: str) -> list[str] | None:
    lines = git("--no-optional-locks", "status", "--porcelain", "--untracked-files=normal", cwd=path).splitlines()
    names = [m.group(1) for line in lines if (m := LEFTOVER.fullmatch(line))]
    return names if len(names) == len(lines) else None


def is_dirty(path: str) -> bool:
    if not os.path.isdir(path):
        return False
    try:
        return leftovers(path) is None
    except GitCommandError:
        return True  # why: a checkout git cannot read may hold work: keep it


def drop_leftovers(path: str) -> None:
    try:
        names = leftovers(path) or []
    except GitCommandError:
        return
    for name in names:
        Path(path, name).unlink(missing_ok=True)


def submodule_risk(path: str) -> str | None:
    # why: a forced remove deletes each submodule's git dir (.git/worktrees/<wt>/modules/), branches and stash too
    listed = git_run("submodule", "foreach", "--quiet", "--recursive", 'echo "$displaypath"', cwd=path)
    if listed.returncode != 0:
        return "submodule listing failed"
    for rel in listed.stdout.splitlines():
        sub = os.path.join(path, rel)
        try:
            if os.path.realpath(git("rev-parse", "--show-toplevel", cwd=sub)) != os.path.realpath(sub):
                return f"submodule {rel} is not a readable checkout"
            # why: submodule.<name>.ignore can hide these changes from the parent's status
            if git("--no-optional-locks", "status", "--porcelain", cwd=sub):
                return f"changes in submodule {rel}"
            if git("rev-list", "-n1", "HEAD", "--branches", "--not", "--remotes", cwd=sub):
                return f"submodule {rel} has commits on no remote branch"
        except GitCommandError as err:
            return f"submodule {rel} is not a readable checkout: {err}"
        if git_ok("rev-parse", "-q", "--verify", "refs/stash", cwd=sub):
            return f"submodule {rel} has a stash"
    return None
