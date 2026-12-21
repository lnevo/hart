#!/usr/bin/env hart-python
"""Block an Edit or Write of vendor source (R17); reads pass.

An edit that names no path is blocked, as is one the guard fails on. Edits pass the in-flight warning (R54).
"""

import json
import os
import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")  # loaded by path from the tests
import inflight_warn  # noqa: E402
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
    "edit-no-path": Rule(
        "The edit names no file path, so the guard cannot tell whether it is vendor source.",
        "retry the edit with its file path; report it to the main session if the tool sent none",
    ),
    "guard-error": Rule("The edit guard failed on this edit.", "report the edit and this message to the main session"),
}
GUARD = Guard("edit_guard", RULES)


def lexical_top(path: str) -> str | None:
    """The checkout holding `path` as written, without following symlinks: a worktree's
    mirror links (media/, ops/car-cards/) belong to the worktree, not to the main checkout."""
    folder = os.path.dirname(path)
    while folder and folder != os.path.dirname(folder):
        if os.path.lexists(os.path.join(folder, ".git")):
            return folder
        folder = os.path.dirname(folder)
    return None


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


def decide(data: dict) -> int:
    tool_input = data.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    if data.get("tool_name") in READS:
        return 0
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not isinstance(path, str) or not path:
        return refuse(data, GUARD, "edit-no-path", f"{data.get('tool_name', 'edit')} with no path")
    path = os.path.normpath(os.path.join(data.get("cwd") or os.getcwd(), os.path.expanduser(path)))
    vendor = VENDOR.search(path.replace(os.sep, "/"))
    if vendor and not os.path.exists(os.path.join(path[: vendor.start()] or os.sep, ALLOW_VENDOR)):
        return refuse(data, GUARD, "edit-vendor", f"edit {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
