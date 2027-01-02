"""A lead keeps its match after /clear through the derived-from chain: lane F40 of archive/history/wiki/projects/process-followups.md."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo", "factory/status")
import lanes  # noqa: E402
from job_record import Lead  # noqa: E402
import session_registry as sr  # noqa: E402

OLD, MID, NEW = "sid-old", "sid-mid", "sid-new"
NOW = datetime(2026, 12, 12, 9, 0).astimezone()
PAGE = "# Process followups\n\nStatus: active\n\nGoal: x.\n"
PR = {"number": 3, "body": "Lane F40 of process-followups", "state": "OPEN", "isDraft": False, "mergedAt": ""}


def transcript(base: Path, session: str, parents: list[tuple[str, str]], folder: str = "-repo") -> None:
    lines: list[Any] = [
        {"type": "mode", "mode": "normal", "sessionId": session},
        {"type": "session-owner", "sessionId": session},
    ]
    if parents:
        srcs = [{"type": "claude_code_session", "id": sid, "via": via} for sid, via in parents]
        lines.append({"type": "derived-from", "v": 1, "sessionId": session, "sessions": srcs})
    lines.append({"type": "user", "message": "hello"})
    (base / folder).mkdir(parents=True, exist_ok=True)
    (base / folder / f"{session}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))


def took(project: str, session: str, minutes_ago: int, name: str = "hart-7") -> Lead:
    return Lead(project, name, (NOW - timedelta(minutes=minutes_ago)).isoformat(), session)


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.projects = self.tmp / "projects"
        self.projects.mkdir()
        env = {
            sr.PROJECTS_ENV: str(self.projects),
            "HART_EVENTS_DIR": str(self.tmp / "events"),
            "HART_JOBS_DIR": str(self.tmp / "jobs"),
        }
        self.enterContext(mock.patch.dict(os.environ, env))


class Lineage(Case):
    def test_a_two_step_clear_chain(self) -> None:
        transcript(self.projects, NEW, [(MID, "clear")])
        transcript(self.projects, MID, [(OLD, "clear")], folder="-repo--claude-worktrees-x")
        transcript(self.projects, OLD, [])
        self.assertEqual(sr.lineage(NEW), [NEW, MID, OLD])

    def test_only_a_clear_counts(self) -> None:
        transcript(self.projects, NEW, [(MID, "compact"), (OLD, "fork")])
        self.assertEqual(sr.lineage(NEW), [NEW])

    def test_a_loop_and_a_long_chain_are_bounded(self) -> None:
        transcript(self.projects, NEW, [(OLD, "clear")])
        transcript(self.projects, OLD, [(NEW, "clear")])
        self.assertEqual(sr.lineage(NEW), [NEW, OLD])
        ids = [f"sid-{i}" for i in range(sr.CLEAR_DEPTH + 5)]
        for child, parent in zip(ids, ids[1:]):
            transcript(self.projects, child, [(parent, "clear")])
        self.assertEqual(len(sr.lineage(ids[0])), sr.CLEAR_DEPTH + 1)


class Orient(Case):
    def registry(self, sid: str) -> Path:
        folder = self.tmp / "sessions"
        folder.mkdir()
        (folder / f"{os.getpid()}.json").write_text(
            json.dumps({"pid": os.getpid(), "name": "hart-7", "sessionId": sid})
        )
        return folder

    def warnings(self, led: list[Lead], running: Any) -> list[str]:
        snap = lanes.Snapshot({"process-followups": PAGE}, [PR], [], running, NOW, leads=led)
        return [line for line in lanes.status_lines(snap) if "no longer running" in line]

    def test_a_cleared_lead_is_still_running(self) -> None:
        transcript(self.projects, NEW, [(MID, "clear")])
        transcript(self.projects, MID, [(OLD, "clear")])
        running = sr.running_sessions(self.registry(NEW))
        self.assertEqual(running, {"hart-7": os.getpid(), NEW: os.getpid(), MID: os.getpid(), OLD: os.getpid()})
        self.assertEqual(self.warnings([took("process-followups", OLD, 30)], running), [])


if __name__ == "__main__":
    unittest.main()
