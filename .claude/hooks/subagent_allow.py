"""What subagent_guard.py lets through that its plain rules refuse: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import ast
import os
import re
import subprocess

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
# why: an import or name off this list may reach os or a code runner, so the list is what passes
PLAIN_MODULES = {
    "pathlib": {"Path", "PurePath", "PurePosixPath"},
    "re": {
        "compile",
        "escape",
        "findall",
        "finditer",
        "fullmatch",
        "match",
        "search",
        "split",
        "sub",
        "subn",
        "A",
        "ASCII",
        "I",
        "IGNORECASE",
        "M",
        "MULTILINE",
        "S",
        "DOTALL",
        "X",
        "VERBOSE",
    },
    "json": {"load", "loads", "dump", "dumps", "JSONDecodeError"},
    "textwrap": {"dedent", "indent", "wrap", "fill", "shorten"},
    "tomllib": {"load", "loads", "TOMLDecodeError"},
    "difflib": {"unified_diff", "context_diff", "ndiff", "SequenceMatcher", "get_close_matches"},
    "collections": {"Counter", "defaultdict", "OrderedDict", "deque"},
    "sys": {"argv", "exit", "stdin", "stdout", "stderr"},
}
# why: these run code, look a name up from a string, open a pager or wait on input
RUNS_CODE = {
    "eval",
    "exec",
    "compile",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "breakpoint",
    "help",
    "input",
    "license",
    "credits",
    "copyright",
}
FRAME_ATTR = re.compile(r"(gi|cr|ag|tb|f|co)_\w+")
SHEBANG_OPTIONS = {"-I", "-B", "-u", "-E", "-s", "-S", "-q"}
# why: Python decodes a script under a PEP 263 cookie in its first two lines; ast.parse(str) ignores it
COOKIE = re.compile(r"#.*?coding[:=][ \t]*([-\w.]+)")
UTF8 = {"utf-8", "utf8", "utf_8"}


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


def own_worktree_git(line: str, args: list[str], cwd: str, agent: str = "", agent_id: str = "") -> bool:
    if MOVES.search(line):
        return False
    if args[:1] == ["restore"]:
        paths = restore_paths(args[1:])
    elif args[:1] == ["submodule"]:
        paths = submodule_paths(args[1:])
    else:
        return False
    top, main = checkouts(cwd) if paths is not None else ("", "")
    return bool(top) and owns(top, agent_id) and isolated(agent, main) and all(inside(top, cwd, p) for p in paths or [])


def python_code(args: list[str], stdin: str, here: list[str]) -> tuple[str, bool] | None:
    for i, word in enumerate(args):
        if word == "-c":
            return (args[i + 1], False) if i + 1 < len(args) else None
        if word == "-":
            return None if here else (stdin, True)
        if word not in SHEBANG_OPTIONS:
            return None
    return None if here else (stdin, True)


def plain_python(code: str) -> bool:
    for line in re.split(r"\r\n?|\n", code, maxsplit=2)[:2]:
        found = COOKIE.search(line)
        if found and found.group(1).lower() not in UTF8:
            return False
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    modules: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in PLAIN_MODULES:
                    return False
                modules[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom):
            allowed = PLAIN_MODULES.get(node.module or "") if not node.level else None
            if allowed is None or any(alias.name not in allowed for alias in node.names):
                return False
    module_uses: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_") or FRAME_ATTR.fullmatch(node.attr):
                return False
            value = node.value
            if isinstance(value, ast.Name) and value.id in modules:
                if node.attr not in PLAIN_MODULES[modules[value.id]]:
                    return False
                module_uses.add(id(value))
        elif isinstance(node, ast.Name) and (node.id.startswith("__") or node.id in RUNS_CODE):
            return False
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.alias)):
            name = node.asname or node.name if isinstance(node, ast.alias) else node.name
            if name.startswith("__") or name in RUNS_CODE:
                return False
        elif isinstance(node, ast.arg) and node.arg.startswith("__"):
            return False
    # why: a module passed whole (as an argument or another name) could be searched by name for os
    return all(id(node) in module_uses for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id in modules)
