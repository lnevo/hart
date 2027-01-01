"""How a pull request's required check ended: one rule for make land, the list of open PRs and the portal."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

REQUIRED = "check"  # why: the required job of check.yml; another failed check only warns
# why: CANCELLED and STALE never pass on their own, so nothing may wait on them
FAILING = frozenset({"FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED", "ERROR", "CANCELLED", "STALE"})
PASSED = frozenset({"SUCCESS", "NEUTRAL", "SKIPPED"})


def name(run: Mapping[str, Any]) -> str:
    return str(run.get("name") or run.get("context") or "")


def ending(run: Mapping[str, Any]) -> str:
    """The run's conclusion in capitals; empty while it has none."""
    if run.get("__typename") == "StatusContext":
        word = str(run.get("state") or "").upper()
        return "" if word in ("PENDING", "EXPECTED") else word
    return str(run.get("conclusion") or "").upper() if str(run.get("status")).upper() == "COMPLETED" else ""


def newest(rollup: Iterable[Mapping[str, Any]] | None) -> Mapping[str, Any]:
    """The newest run of the required check. An unfinished one is newest: its times may be empty or 0001-01-01."""
    runs = [r for r in rollup or [] if name(r) == REQUIRED]
    return max(runs, key=lambda r: (not ending(r), str(r.get("startedAt") or "")), default={})


def state(rollup: Iterable[Mapping[str, Any]] | None) -> Literal["fail", "pending", "pass"]:
    word = ending(newest(rollup))
    return "fail" if word in FAILING else "pass" if word in PASSED else "pending"
