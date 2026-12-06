#!/usr/bin/env python3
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

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:  # loaded by path from the tests
    sys.path.insert(0, HERE)
import inflight_warn  # noqa: E402
import subagent_edit  # noqa: E402
from block_log import Rule, refuse  # noqa: E402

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
    "guard-error": Rule("The edit guard failed on this edit.", "report the edit and this message to the main session"),
}


def load_guard():
    spec = importlib.util.spec_from_file_location("hart_main_guard_for_edits", os.path.join(HERE, "main_guard.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lexical_top(path):
    """The checkout holding `path` as written, without following symlinks: a worktree's
    mirror links (media/, ops/car-cards/) belong to the worktree, not to the main checkout."""
    folder = os.path.dirname(path)
    while folder and folder != os.path.dirname(folder):
        if os.path.lexists(os.path.join(folder, ".git")):
            return folder
        folder = os.path.dirname(folder)
    return None


def ignored(top, path):
    return (
        subprocess.run(
            ["git", "-C", top, "check-ignore", "-q", "--no-index", os.path.relpath(path, top)], capture_output=True
        ).returncode
        == 0
    )


def tracked_target(guard, path):
    real = os.path.realpath(path)
    if real == path:
        return False
    top = lexical_top(real)
    return (
        bool(top) and os.path.isdir(os.path.join(top, ".git")) and guard.main_checkout(top) and not ignored(top, real)
    )


def main():
    data = {}
    try:
        loaded = json.load(sys.stdin)
        data = loaded if isinstance(loaded, dict) else {}
        code = decide(data)
    except Exception as exc:  # noqa: BLE001 - a broken guard must block, not wave the edit through
        return refuse(data, "edit_guard", RULES, "guard-error", "", f"The edit guard failed ({exc!r}).")
    if code == 0:
        warn(data)
    return code


def warn(data):
    try:
        tool_input = data.get("tool_input") or {}
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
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


def decide(data):
    tool_input = data.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not isinstance(path, str) or not path:
        return refuse(data, "edit_guard", RULES, "edit-no-path", f"{data.get('tool_name', 'edit')} with no path")
    path = os.path.normpath(os.path.join(data.get("cwd") or os.getcwd(), os.path.expanduser(path)))
    found = subagent_edit.problem(data) if subagent_edit.is_subagent(data) else None
    if found:
        return refuse(data, "edit_guard", subagent_edit.RULES, found[0], f"edit {path}", found[1])
    vendor = VENDOR.search(path.replace(os.sep, "/"))
    if vendor and not os.path.exists(os.path.join(path[: vendor.start()] or os.sep, ALLOW_VENDOR)):
        return refuse(data, "edit_guard", RULES, "edit-vendor", f"edit {path}")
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
        "edit_guard",
        RULES,
        "edit-main-checkout",
        f"edit {path}",
        f"{path} is in the main checkout, which stays on main.",
    )


if __name__ == "__main__":
    sys.exit(main())
