#!/usr/bin/env hart-python
"""Lane HK-L10 of wiki/projects/housekeeping-rest.md: make wt stops inside a subagent's own worktree."""

from __future__ import annotations

import functools
import re
import subprocess
import sys
from pathlib import Path

import git_cmd

# why: a subagent's worktree is agent-a and 16 hex digits; make wt itself takes topics such as agent-docs-ratchet
AGENT_ID = r"agent-a[0-9a-f]{16}"
AGENT_FOLDER = re.compile(AGENT_ID)
AGENT_BRANCH = re.compile(rf"(agent/claude/|worktree-){AGENT_ID}")
REFUSAL = (
    "make wt: refused: {top} is a subagent's own worktree (branch {branch}). Work in this worktree, record the lane "
    "with make note PROJECT=<p> LANE=<id>, and put 'Lane <id> of wiki/projects/<p>.md' in the PR body."
)


def _git_failed(f: git_cmd.GitFailure) -> BaseException:
    # why: the refusal quotes what subprocess.run(check=True) raised, so a failure raises that
    if f.done is None:
        return f.cause or RuntimeError(f.command)
    argv = ["git", "-C", str(f.cwd), *f.args]
    return subprocess.CalledProcessError(f.done.returncode, argv, f.done.stdout, f.done.stderr)


git = functools.partial(git_cmd.git, say=_git_failed, timeout=10)


def problem(here: Path) -> str:
    try:
        top = Path(git("rev-parse", "--show-toplevel", cwd=here)).resolve()
        main = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=here)).resolve().parent
        branch = git("branch", "--show-current", cwd=here)
    except (OSError, subprocess.SubprocessError) as err:
        return f"make wt: refused: git cannot say which checkout {here} is: {err}"
    if top == main or not top.is_relative_to(main / ".claude" / "worktrees"):
        return ""
    # why: a subagent's folder keeps its agent- name when its branch is renamed or its HEAD is detached
    own_folder = top.parent == main / ".claude" / "worktrees" and AGENT_FOLDER.fullmatch(top.name) is not None
    if own_folder or AGENT_BRANCH.fullmatch(branch):
        return REFUSAL.format(top=top, branch=branch or "detached HEAD")
    return ""


def main() -> int:
    if found := problem(Path.cwd()):
        print(found, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
