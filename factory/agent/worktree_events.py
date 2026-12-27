"""The `worktree` events of the event log, which the portal still reads; since rerail W4b nothing writes new ones."""

from __future__ import annotations

import os
import sys
from typing import Protocol

import events


class Removed(Protocol):
    path: str
    branch: str | None


def record_new(topic: str, branch: str, project: str, lane: str, what: str = "") -> None:
    log(f"worktree {topic}", branch=branch, topic=topic, project=project, lane=lane, what=what.strip())


def record_removed(tree: Removed) -> None:
    if tree.branch:
        log(f"removed {os.path.basename(tree.path)}", branch=tree.branch, status="done")


def log(text: str, **fields: str) -> None:
    try:
        events.append("worktree", text, **fields)
    except OSError as err:  # why: the log is a record, never a reason for make wt or the sweep to fail
        print(f"warning: status event not written: {err}", file=sys.stderr)
