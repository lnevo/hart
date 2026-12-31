#!/usr/bin/env hart-python
"""Block an Edit or Write of vendor source (R10), of a file git tracks or would track in this repo's main checkout, or
of a worktree's file that main has a newer copy of (R6, stale_copy.py); reads pass. Gitignored files in the main
checkout pass, as does anything outside this repo; a link is judged by its target.

An edit that names no path is blocked, as is one the guard fails on. Edits pass the in-flight warning (R6).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")  # loaded by path from the tests
import checkout_moves  # noqa: E402
import inflight_warn  # noqa: E402
import stale_copy  # noqa: E402
from block_log import Guard, Rule, refuse  # noqa: E402

VENDOR = re.compile(r"(^|/)external/lcos-bridge/(lcos|reference)(/|$)")
ALLOW_VENDOR = os.path.join(".claude", "allow-vendor-edit")
RULES = {
    "edit-vendor": Rule(
        "Vendor source (external/lcos-bridge/lcos/, external/lcos-bridge/reference/) is edited only "
        "on the owner's instruction.",
        "report the change the vendor code needs; when the owner instructs a vendor edit they create "
        ".claude/allow-vendor-edit (gitignored) in the checkout, and the edit passes",
    ),
    "edit-main-checkout": Rule(
        "The main checkout is read-only (R6): another session's half-done edit there ends up in someone else's commit.",
        "make wt TOPIC=<topic>, then edit the same path under .claude/worktrees/<topic>/",
    ),
    "edit-stale-copy": Rule(
        "main has a newer copy of this file (R6).",
        "run `make sync-main` in this worktree, then edit",
    ),
    "guard-error": Rule("The edit guard failed on this edit.", "report the edit and this message to the main session"),
}
GUARD = Guard("edit_guard", RULES)
COMMIT_FIRST = Rule(
    RULES["edit-stale-copy"].why,
    "commit this file by name, or set it aside with git stash push -u -m <topic> -- <file>, since git will not merge "
    "over its uncommitted changes; then run `make sync-main` in this worktree, then edit",
)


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
    # why: without --no-index git calls a tracked file not ignored, whatever .gitignore says
    done = subprocess.run(["git", "-C", top, "check-ignore", "-q", "--", path], capture_output=True, timeout=10)
    return done.returncode == 0


def in_main_checkout(path: str, cwd: str) -> bool:
    # why: a write follows links, so the real path is the file that changes
    real = os.path.realpath(path)
    top = lexical_top(real)
    if not top or not os.path.isdir(os.path.join(top, ".git")):
        return False
    import main_guard  # why: loaded only for an edit under a checkout whose .git is a folder

    # why: .git is a folder here, so the marker files tell; main_checkout() reads git's silence as "no main checkout"
    marked = any(os.path.exists(os.path.join(top, tool)) for tool in main_guard.WORKTREE_TOOLS)
    if not marked or checkout_moves.own_clone():
        return False
    return main_guard.in_project(top, os.environ.get("CLAUDE_PROJECT_DIR") or cwd) and not ignored(top, real)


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
    except Exception as exc:  # noqa: BLE001 - why: R6's warning never blocks; an edit the rules passed goes on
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


def decide(data: dict) -> int:
    tool_input = data.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    if data.get("tool_name") in READS:
        return 0
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not isinstance(path, str) or not path:
        why = "The edit names no file path, so the guard cannot tell whether it is vendor source; retry with its path."
        return refuse(data, GUARD, "guard-error", f"{data.get('tool_name', 'edit')} with no path", why)
    given = os.path.join(data.get("cwd") or os.getcwd(), os.path.expanduser(path))
    path = os.path.normpath(given)
    vendor = VENDOR.search(path.replace(os.sep, "/"))
    if vendor and not os.path.exists(os.path.join(path[: vendor.start()] or os.sep, ALLOW_VENDOR)):
        return refuse(data, GUARD, "edit-vendor", f"edit {path}")
    # why: link/../f is another file when the link is followed before the `..`
    if any(in_main_checkout(p, str(data.get("cwd") or os.getcwd())) for p in (path, given)):
        return refuse(data, GUARD, "edit-main-checkout", f"edit {path}")
    return stale_copy_code(data, os.path.realpath(given))


def stale_copy_code(data: dict, real: str) -> int:
    found = stale_copy.stale(real, lexical_top(real))
    if found is None:
        return 0
    rel, uncommitted = found
    guard = Guard(GUARD.hook, {"edit-stale-copy": COMMIT_FIRST}) if uncommitted else GUARD
    why = f"main has a newer copy of {rel}" + (", and your copy has uncommitted changes." if uncommitted else ".")
    return refuse(data, guard, "edit-stale-copy", f"edit {real}", why)


if __name__ == "__main__":
    sys.exit(main())
