"""The words of the worktree sweep (ship_tidy.py), and the actions and reason codes its callers read from them."""

from __future__ import annotations

import re

HOLD_AFTER = 24 * 3600  # why: owner decision 1 of archive/history/wiki/projects/housekeeping-rest.md
LEFT_AFTER = 7 * 24 * 3600  # why: edits no PR took, in a worktree nobody touched for a week
PARTLY = "partly removed"
CLOSED = "its PR closed unmerged"
NO_PR, QUIET = "idle on origin/main with no PR", f"it changed in the last {HOLD_AFTER // 3600} hours"
DONE = {"removed": "merged", "moved": "rescue", "would remove": "merged", "would move": "rescue"}
REASONS = (
    ("it is the current folder", "in-use"),
    (r"open PR #", "open-pr"),
    (r"PR head not local", "not-fetched"),
    (r"open PR unreadable|cannot tell if (its (PR merged|HEAD moved)|a process)|gh |git worktree list ", "unknown"),
    (r"git( \S+){1,2} did not finish.{1,2}Command ", "unknown"),  # why: a timeout's own words; no other error has them
    (r"a git operation is|cannot tell if a git operation", "stopped"),
    (rf"changes: |{QUIET}", "dirty"),
    (r"its mirror ", "ignored"),
    (r"locked \(", "locked"),
    (r"its (HEAD moved|lock changed|notes changed) after|process \d+ uses it", "busy"),
    (r"(it could not be moved .*\()?another sweep runs", "busy"),
    (r"it could not be moved", "rescue-failed"),
)
DOUBTS: list[str] = []  # why: the checks of this sweep that failed; a line can hold a file's name, so none is searched
# why: the sweep takes such a tree later by itself; who hears of one that waits long is in factory/agent/owner_notify.py
WAITING = frozenset({"in-use", "open-pr", "unknown", "not-fetched", "locked", "busy", "idle", "fresh"})


def verdict(name: str, line: str) -> tuple[str, str]:
    """(action, reason code) that the sweep's line for a worktree says."""
    if word := next((w for w in DONE if line.startswith(f"{w} {name}")), ""):
        # why: to the callers a moved tree is one that is gone
        return re.sub(r"\bmove", "remove", word), "no-pr" if NO_PR in line else DONE[word]
    text = line.removeprefix(f"kept {name}: ").removeprefix(f"{name} is kept: ")
    code = next((code for words, code in REASONS if re.match(words, text)), "refused")
    return "waiting" if code in WAITING or (code == "dirty" and text.endswith(QUIET)) else "kept", code


def doubt(text: str) -> str:
    """The text of a check that failed or ran out of time, or of a shut gate; complete() then says no."""
    DOUBTS.append(text)
    return text


def complete(report: list[dict]) -> bool:
    """Whether the sweep could judge every worktree: no check failed or ran out of time, no gate was shut."""
    return not DOUBTS and all(entry["reason"] != "unknown" for entry in report)
