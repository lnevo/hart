"""What subagent_guard.py lets through that its plain rules refuse: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import os
import re
import subprocess

import shell_parse

AGENT = re.compile(r"[A-Za-z0-9_-]+")
ISOLATED = re.compile(r"^isolation:\s*[\"']?worktree[\"']?\s*$", re.M)
MOVES = re.compile(r"(^|[\s;&|(`])(cd|chdir|pushd|popd)(\s|$|[;&|)])|(^|\s)(-C|--chdir)(\s|=|$)|(^|\s)-C\S")
# why: a word starting with - or + is an option or the dir stack, and a bare name goes through CDPATH
LEAD_CD = re.compile(r"cd +(?P<dir>(?:/|\.\.?/)[\w./@+,%=-]*|\.\.?) *(&&|;) *")
MOVERS = {"cd", "chdir", "pushd", "popd"}  # why: chdir is zsh's other name for cd
CHECKOUT_FLAGS = {"-q", "--quiet", "--ours", "--theirs"}
REV = re.compile(r"[\w][\w./~^@{}-]*")
RESTORE_FLAGS = {
    "-q",
    "--quiet",
    "--progress",
    "--no-progress",
    "-S",
    "--staged",
    "-W",
    "--worktree",
    "--ours",
    "--theirs",
    "-m",
    "--merge",
    "--ignore-unmerged",
    "--overlay",
    "--no-overlay",
    "--ignore-skip-worktree-bits",
}
RESTORE_VALUES = {"-s", "--source"}
RESTORE_ATTACHED = re.compile(r"--source=.+|--conflict=(merge|diff3|zdiff3)|-s\S+|-[qSWm]+")
SUBMODULE_FLAGS = {
    "--init",
    "--recursive",
    "-q",
    "--quiet",
    "--progress",
    "--no-fetch",
    "-N",
    "--checkout",
    "--single-branch",
    "--no-single-branch",
    "--recommend-shallow",
    "--no-recommend-shallow",
}
SUBMODULE_VALUES = {"--depth", "--jobs", "-j", "--filter"}
SUBMODULE_ATTACHED = re.compile(r"--(depth|jobs|filter)=\S+|-j\d+")


def checkouts(cwd: str) -> tuple[str, str]:
    if not cwd or not os.path.isdir(cwd):
        return "", ""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir", "--git-common-dir"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return "", ""
    lines = done.stdout.splitlines()
    if done.returncode != 0 or len(lines) != 3:
        return "", ""
    top, git_dir, common = (os.path.realpath(p) for p in lines)
    linked = git_dir != common and git_dir.startswith(os.path.join(common, "worktrees") + os.sep)
    return (top, os.path.dirname(common)) if linked else ("", "")


def isolated(agent: str, main: str) -> bool:
    if not AGENT.fullmatch(agent or "") or not main:
        return False
    try:
        with open(os.path.join(main, ".claude", "agents", agent + ".md"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False
    parts = text.split("---", 2)
    return text.startswith("---") and len(parts) == 3 and bool(ISOLATED.search(parts[1]))


def restore_paths(args: list[str]) -> list[str] | None:
    paths: list[str] = []
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--":
            paths += args[i + 1 :]
            break
        if word in RESTORE_VALUES:
            i += 1
        elif word.startswith("-") and word not in RESTORE_FLAGS and not RESTORE_ATTACHED.fullmatch(word):
            return None
        elif not word.startswith("-"):
            paths.append(word)
        i += 1
    return paths or None


def submodule_paths(args: list[str]) -> list[str] | None:
    while args[:1] in (["-q"], ["--quiet"]):
        args = args[1:]
    if args[:1] != ["update"]:
        return None
    paths: list[str] = []
    i = 1
    while i < len(args):
        word = args[i]
        if word == "--":
            paths += args[i + 1 :]
            break
        if word in SUBMODULE_VALUES:
            i += 1
        elif word.startswith("-") and word not in SUBMODULE_FLAGS and not SUBMODULE_ATTACHED.fullmatch(word):
            return None
        elif not word.startswith("-"):
            paths.append(word)
        i += 1
    return paths


def inside(top: str, cwd: str, path: str) -> bool:
    if not path or path.startswith((":", "~")):
        return False
    full = os.path.realpath(os.path.join(cwd, path))
    return full == top or full.startswith(top + os.sep)


def owns(top: str, agent_id: str) -> bool:
    return bool(AGENT.fullmatch(agent_id or "")) and os.path.basename(top) == "agent-" + agent_id.removeprefix("agent-")


def checkout_paths(args: list[str]) -> list[str] | None:
    if "--" not in args:  # why: without `--` the word may be a branch, and checkout would switch to it
        return None
    split = args.index("--")
    head, paths = args[:split], args[split + 1 :]
    revs = [w for w in head if w not in CHECKOUT_FLAGS]
    if len(revs) > 1 or any(not REV.fullmatch(w) for w in revs):
        return None
    return paths or None


def moves(text: str, cwd: str) -> bool:
    # why: parsed words show a quoted or nested cd; `$x` may be cd; zsh's auto_cd enters a folder word, `~dir` too
    if MOVES.search(text):
        return True
    try:
        commands = shell_parse.simple_commands(text)
    except shell_parse.ParseError:
        return True
    for cmd in commands:
        word = cmd.words[0] if cmd.words else ""
        if not word:
            continue
        if (
            shell_parse.base(word) in MOVERS
            or any(c in word for c in "$`")
            or word.startswith("~")
            or os.path.isdir(os.path.join(cwd, word))
        ):
            return True
    return False


def lead_cd(line: str, cwd: str) -> tuple[str, str] | None:
    found = LEAD_CD.match(line)
    if not found:
        return None if moves(line, cwd) else (line, cwd)
    rest, folder = line[found.end() :], found.group("dir")
    top, target = checkouts(cwd)[0], os.path.realpath(os.path.join(cwd, found.group("dir")))
    if not top or not inside(top, cwd, folder) or moves(rest, cwd) or moves(rest, target):
        return None
    return rest, target


def own_worktree_git(line: str, args: list[str], cwd: str, agent: str = "", agent_id: str = "") -> bool:
    moved = lead_cd(line, cwd)
    if moved is None:
        return False
    cwd = moved[1]
    if args[:1] == ["restore"]:
        paths = restore_paths(args[1:])
    elif args[:1] == ["checkout"]:
        paths = checkout_paths(args[1:])
    elif args[:1] == ["submodule"]:
        paths = submodule_paths(args[1:])
    else:
        return False
    top, main = checkouts(cwd) if paths is not None else ("", "")
    return bool(top) and owns(top, agent_id) and isolated(agent, main) and all(inside(top, cwd, p) for p in paths or [])
