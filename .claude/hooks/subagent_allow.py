"""What subagent_guard.py lets through that its plain rules refuse: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import io
import os
import re
import subprocess
import tokenize

DYNAMIC = re.compile(
    r"__(?!name__|file__|main__)\w+__|importlib|runpy|getattr|\beval\b|\bexec\w*|\bcompile\b|\bglobals\b|\bvars\b"
    r"|sys\.modules|\bpty\b|ctypes|spawn|pexpect|paramiko|fabric|multiprocessing|codecs|base64|\bchr\b|bytes"
    r"|\bsystem\b|\bpopen\b|\bfrom\s+(os|posix|nt)\s+import\b|\b(posix|nt)\b"
)
AGENT = re.compile(r"[A-Za-z0-9_-]+")
ISOLATED = re.compile(r"^isolation:\s*[\"']?worktree[\"']?\s*$", re.M)
MOVES = re.compile(r"(^|[\s;&|(`])(cd|pushd|popd)(\s|$|[;&|)])|(^|\s)(-C|--chdir)(\s|=|$)|(^|\s)-C\S")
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


def acting_code(code: str) -> str:
    lines = code.splitlines(keepends=True)
    try:
        for tok in tokenize.generate_tokens(io.StringIO(code).readline):
            prefix = re.match(r"[A-Za-z]*", tok.string)
            literal = tok.type == tokenize.STRING and prefix is not None and "f" not in prefix.group().lower()
            if not (literal or tok.type == tokenize.COMMENT):
                continue
            (row, col), (end_row, end_col) = tok.start, tok.end
            for n in range(row - 1, end_row):
                line = lines[n]
                left = col if n == row - 1 else 0
                right = end_col if n == end_row - 1 else len(line.rstrip("\r\n"))
                lines[n] = line[:left] + " " * (right - left) + line[right:]
    except (tokenize.TokenError, SyntaxError, IndexError):
        return code
    outside = "".join(lines)
    return code if DYNAMIC.search(outside) else outside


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


def own_worktree_git(line: str, args: list[str], cwd: str, agent: str = "") -> bool:
    if MOVES.search(line):
        return False
    if args[:1] == ["restore"]:
        paths = restore_paths(args[1:])
    elif args[:1] == ["submodule"]:
        paths = submodule_paths(args[1:])
    else:
        return False
    top, main = checkouts(cwd) if paths is not None else ("", "")
    return bool(top) and isolated(agent, main) and all(inside(top, cwd, p) for p in paths or [])
