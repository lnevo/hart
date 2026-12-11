from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from worktree_busy import Busy

if TYPE_CHECKING:
    from worktrees import Worktree


class Clock:
    """What a sweep has used so far: `removing` is the time spent removing worktrees (the budget counts only this,
    not planning or network time), `began` when the sweep started (for the submodule cap)."""

    def __init__(self) -> None:
        self.removing = 0.0
        self.began = time.monotonic()

    def elapsed(self) -> float:
        return time.monotonic() - self.began


# A sweep that has run this long (seconds) over its budget starts no further submodule: each costs a fetch and a
# GitHub call, and the hook's own timeout (TIMEOUT 45 s) must stay out of reach.
SUBMODULE_SLACK = 10.0


def spent(budget: float | None, clock: Clock) -> bool:
    return budget is not None and clock.removing > budget


@dataclass(frozen=True)
class SweepRun:
    dry_run: bool
    keep: list[str]
    budget: float | None
    clock: Clock
    busy: Busy | None = None
    report: list[dict] = field(default_factory=list)  # why: the --json entries, one per worktree judged

    def out_of_time(self) -> bool:
        if self.dry_run or self.budget is None:
            return False
        return spent(self.budget, self.clock) or self.clock.elapsed() > self.budget + SUBMODULE_SLACK


@dataclass(frozen=True)
class Scope:
    """`branch` is the default branch to fetch (or a call naming it). `home`, when given, is the only folder worktrees
    are removed from (a submodule's own .claude/worktrees/): others are reported "outside, kept". `prefix`, when
    given, limits the sweep to branches starting with it. `landed` is the branch make land just merged."""

    branch: str | None | Callable[[], str | None]
    home: str | None = None
    prefix: str | None = None
    landed: str = ""


@dataclass(frozen=True)
class Rules:
    """What plan asks about one worktree. `merged(tree)`: when its work was merged, None while it is open work;
    `why_open(tree)`, when given, names why such a worktree stays (None for plain open work, not listed). `busy(path,
    merged_for)` names what runs in it (Busy.judge), which keeps it; asked last, for a worktree that would otherwise go,
    so a sweep with nothing to remove scans nothing. `released(tree, merged_for)`: a live lock no longer keeps it
    (worktree_busy.agent_lock_released). `landed(tree)`: make land just merged its PR, main green; skips GRACE only."""

    merged: Callable[[Worktree], datetime | None]
    dirty: Callable[[str], bool]
    why_open: Callable[[Worktree], str | None] | None = None
    busy: Callable[[str, timedelta], str | None] | None = None
    released: Callable[[Worktree, timedelta], bool] | None = None
    landed: Callable[[Worktree], bool] | None = None
    # why: a merged worktree with changes stays with the reason it names; None saves its changes, then removes it
    rescue: Callable[[Worktree, timedelta], str | None] | None = None
    # why: git worktree remove deletes ignored files; a worktree that would go stays with the reason this names
    ignored: Callable[[str], str | None] | None = None
