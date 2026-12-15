"""make land-wait for a PR no land job drives: ends once, one outcome line (map desc)."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

POLL = 30  # why: never read GitHub faster than this
READ_FAILS = 20  # why: failed reads in a row before it gives up
FAILED = ("FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED")
SHA = re.compile(r"[0-9a-f]{40}")
FIELDS = "state,isDraft,mergeCommit,statusCheckRollup,headRefOid"
MERGED_EXIT, CLOSED_EXIT, CHECKS_EXIT, UNREAD_EXIT = 0, 1, 3, 5


def stamp(run: dict[str, Any]) -> str:
    return str(run.get("completedAt") or run.get("startedAt") or "")


def failed_checks(pr: dict[str, Any]) -> list[str]:
    newest: dict[str, dict[str, Any]] = {}
    for run in pr.get("statusCheckRollup") or []:
        if isinstance(run, dict) and run.get("name"):
            name = str(run["name"])
            if name not in newest or stamp(run) >= stamp(newest[name]):
                newest[name] = run
    return sorted(
        name
        for name, run in newest.items()
        if str(run.get("status") or "").upper() == "COMPLETED" and str(run.get("conclusion") or "").upper() in FAILED
    )


def outcome(number: int, pr: dict[str, Any]) -> tuple[int, str] | None:
    state = str(pr.get("state") or "").upper()
    commit = pr.get("mergeCommit")
    oid = str(commit.get("oid", "")) if isinstance(commit, dict) else ""
    if state == "MERGED":
        return MERGED_EXIT, f"#{number} merged {oid if SHA.fullmatch(oid) else '(commit unread)'}"
    if state == "CLOSED":
        return CLOSED_EXIT, f"#{number} closed unmerged"
    if bad := failed_checks(pr):
        return CHECKS_EXIT, f"#{number} checks failed: {', '.join(bad)}"
    return None


def watch(
    number: int,
    gh: Callable[[list[str]], str],
    sleep: Callable[[float], None] = time.sleep,
    poll: float = POLL,
    say: Callable[[str], None] = print,
) -> int:
    fails, last = 0, ""
    while True:
        try:
            pr = json.loads(gh(["pr", "view", str(number), "--json", FIELDS]))
            if not isinstance(pr, dict):
                raise ValueError("not a JSON object")
            fails = 0
        except Exception as e:  # noqa: BLE001 - any read error counts as one failed read
            fails += 1
            if fails >= READ_FAILS:
                say(f"#{number} unwatched: {fails} failed reads in a row ({e})")
                return UNREAD_EXIT
            sleep(max(poll, POLL))
            continue
        if (ended := outcome(number, pr)) is not None:
            say(ended[1])
            return ended[0]
        line = f"#{number} {'draft' if pr.get('isDraft') else 'open'}, no failed check, waiting"
        if line != last:
            say(line)
            last = line
        sleep(max(poll, POLL))
