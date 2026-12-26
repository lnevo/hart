"""The words of the worktree sweep (ship_tidy.py), and the actions and reason codes its callers read from them."""

from __future__ import annotations

import re

HOLD_AFTER = 24 * 3600  # why: owner decision 1 of wiki/projects/housekeeping-rest.md
PARTLY = "partly removed"
NO_PR, QUIET = "idle on origin/main with no PR", f"it changed in the last {HOLD_AFTER // 3600} hours"
DONE = {"removed": "merged", "moved": "rescue", "would remove": "merged", "would move": "rescue", "waiting": "grace"}
REASONS = (
    ("it is the current folder", "in-use"),
    (r"open PR #", "open-pr"),
    (r"PR head not local", "not-fetched"),
    (r"open PR unreadable|cannot tell if its (PR merged|HEAD moved)|gh |git worktree list |git .*timed out", "unknown"),
    (r"a git operation is|cannot tell if a git operation", "stopped"),
    (rf"changes: |{QUIET}", "dirty"),
    (r"it has gitignored files|its gitignored files", "ignored"),
    (r"locked \(", "locked"),
    (r"its (HEAD moved|lock changed) after|process \d+ uses it|cannot tell if a process", "busy"),
    (r"(it could not be moved .*\()?another sweep runs", "busy"),
    (r"it could not be moved", "rescue-failed"),
)
UNJUDGED = re.compile(
    r"^left \d|^held worktrees: not looked at|another sweep runs|gate cannot be opened|git worktree list "
    r"|cannot tell|TimeoutExpired|timed out"
)
# why: what follows in a line is a lock's text or a file's name, not the sweep's own words
QUOTED = re.compile(r"(locked \(|changes: |would delete: |is inside it \().*", re.S)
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


def complete(lines: list[str], report: list[dict]) -> bool:
    """Whether the sweep could judge every worktree: no check failed or ran out of time, no gate was shut."""
    return not any(UNJUDGED.search(QUOTED.sub("", line)) for line in lines) and all(
        entry["reason"] != "unknown" for entry in report
    )
