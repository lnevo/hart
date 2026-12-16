#!/usr/bin/env hart-python
"""Block Edit/Write in the main checkout: agents edit in their own worktree (AGENTS.md).

The main checkout stays on main for pulls and deploys; another session's half-done edit
there ends up in someone else's commit. Gitignored files (local settings, mirrors) pass, and so does
anything outside a repo that uses agent worktrees (main_guard's test). Subagents: subagent_edit.py.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")  # loaded by path from the tests
HERE = os.path.dirname(os.path.abspath(__file__))
import inflight_warn  # noqa: E402
import private_paths  # noqa: E402
import subagent_edit  # noqa: E402
from block_log import Guard, Rule, refuse  # noqa: E402

VENDOR = re.compile(r"(^|/)external/lcos-bridge/(lcos|reference)(/|$)")
ALLOW_VENDOR = os.path.join(".claude", "allow-vendor-edit")
RULES = {
    "edit-main-checkout": Rule(
        "The main checkout stays on main; another session's half-done edit there ends up in someone else's commit.",
        "make wt TOPIC=<topic>, then edit the same path under .claude/worktrees/<topic>/",
    ),
    "edit-vendor": Rule(
        "Vendor source (external/lcos-bridge/lcos/, external/lcos-bridge/reference/) is edited only "
        "on the owner's instruction.",
        "report the change the vendor code needs; when the owner instructs a vendor edit they create "
        ".claude/allow-vendor-edit (gitignored) in the checkout, and the edit passes",
    ),
    "edit-no-path": Rule(
        "The edit names no file path, so the guard cannot tell whether it is in the main checkout or vendor source.",
        "retry the edit with its file path; report it to the main session if the tool sent none",
    ),
    "private-folder": Rule(
        "The gitignored folders private/ and .secrets hold the owner's logins, hosts and keys; agents do not read or write them.",
        "ask the owner for the value you need; a program kept there, or a deploy script that reads its own config, still runs",
    ),
    "guard-error": Rule("The edit guard failed on this edit.", "report the edit and this message to the main session"),
}
GUARD = Guard("edit_guard", RULES)


def load_guard() -> ModuleType:
    spec = importlib.util.spec_from_file_location("hart_main_guard_for_edits", os.path.join(HERE, "main_guard.py"))
    if spec is None or spec.loader is None:
        raise ImportError("no loader for main_guard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lexical_top(path: str) -> str | None:
    """The checkout holding `path` as written, without following symlinks: a worktree's
    mirror links (media/, ops/car-cards/) belong to the worktree, not to the main checkout."""
    folder = os.path.dirname(path)
    while folder and folder != os.path.dirname(folder):
        if os.path.lexists(os.path.join(folder, ".git")):
            return folder
        folder = os.path.dirname(folder)
    return None


def ignored(top: str, path: str) -> bool:
    return (
        subprocess.run(
            ["git", "-C", top, "check-ignore", "-q", "--no-index", os.path.relpath(path, top)], capture_output=True
        ).returncode
        == 0
    )


def tracked_target(guard: ModuleType, path: str) -> bool:
    real = os.path.realpath(path)
    if real == path:
        return False
    top = lexical_top(real)
    if not top:
        return False
    return os.path.isdir(os.path.join(top, ".git")) and guard.main_checkout(top) and not ignored(top, real)


def main() -> int:
    data = {}
    try:
        loaded = json.load(sys.stdin)
        data = loaded if isinstance(loaded, dict) else {}
        code = decide(data)
    except Exception as exc:  # noqa: BLE001 - a broken guard must block, not wave the edit through
        return refuse(data, GUARD, "guard-error", "", f"The edit guard failed ({exc!r}).")
    if code == 0 and data.get("tool_name") not in READS:
        warn(data)
    return code


def warn(data: dict) -> None:
    try:
        tool_input = data.get("tool_input") or {}
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        path = os.path.normpath(os.path.join(data.get("cwd") or os.getcwd(), os.path.expanduser(path)))
        text = inflight_warn.warning(data, path, lexical_top(path))
    except Exception as exc:  # noqa: BLE001 - why: R54's warning never blocks; an edit the rules passed goes on
        text = f"In-flight check not run on this edit ({exc!r}); make inflight lists what other work changes."
    if text:
        print(
            json.dumps(
                {
                    "systemMessage": text,
                    "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text},
                }
            )
        )


READS = {"Read", "Grep", "Glob"}


def private_tops(path: str) -> list[str]:
    top = lexical_top(path)
    tops = [top] if top else []
    if top and not os.path.isdir(os.path.join(top, ".git")):
        main = load_guard().main_of(top)
        tops += [main] if main else []
    return tops


def decide(data: dict) -> int:
    tool_input = data.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    reading = data.get("tool_name") in READS
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or (reading and tool_input.get("path")) or ""
    if reading and not path:
        path = data.get("cwd") or os.getcwd()
    if not isinstance(path, str) or not path:
        return refuse(data, GUARD, "edit-no-path", f"{data.get('tool_name', 'edit')} with no path")
    path = os.path.normpath(os.path.join(data.get("cwd") or os.getcwd(), os.path.expanduser(path)))
    pattern = tool_input.get("pattern") if data.get("tool_name") == "Glob" else ""
    if private_paths.inside(path, private_tops(path)) or (
        isinstance(pattern, str) and private_paths.names_private(pattern)
    ):
        return refuse(data, GUARD, "private-folder", f"{data.get('tool_name', 'edit')} {path}")
    if reading:
        return 0
    found = subagent_edit.problem(data) if subagent_edit.is_subagent(data) else None
    if found:
        return refuse(data, Guard("edit_guard", subagent_edit.RULES), found[0], f"edit {path}", found[1])
    vendor = VENDOR.search(path.replace(os.sep, "/"))
    if vendor and not os.path.exists(os.path.join(path[: vendor.start()] or os.sep, ALLOW_VENDOR)):
        return refuse(data, GUARD, "edit-vendor", f"edit {path}")
    top = lexical_top(path)
    if not top or not os.path.isdir(os.path.join(top, ".git")):
        return 0  # outside a repo, or in a worktree (whose .git is a file)
    guard = load_guard()
    if not guard.main_checkout(top):
        return 0
    if ignored(top, path) and not tracked_target(guard, path):
        return 0
    return refuse(
        data,
        GUARD,
        "edit-main-checkout",
        f"edit {path}",
        f"{path} is in the main checkout, which stays on main.",
    )


if __name__ == "__main__":
    sys.exit(main())
