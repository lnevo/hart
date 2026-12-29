"""A lead keeps its match after /clear through the derived-from chain: lane F40 of wiki/projects/process-followups.md."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import sys

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo", "factory/status")
import events  # noqa: E402
import doing  # noqa: E402
import job_lanes  # noqa: E402
import job_record  # noqa: E402
import lanes  # noqa: E402
import session_line  # noqa: E402
import session_registry as sr  # noqa: E402
import sessions  # noqa: E402
import statusline_context as sl  # noqa: E402

OLD, MID, NEW, OTHER = "sid-old", "sid-mid", "sid-new", "sid-other"
NOW = datetime(2026, 12, 12, 9, 0).astimezone()
PAGE = "# Process followups\n\nStatus: active\nLead: hart-7, since 2026-12-12 08:00\n\nGoal: x.\n"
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


def took(project: str, session: str, minutes_ago: int, name: str = "hart-7") -> dict[str, Any]:
    at = (NOW - timedelta(minutes=minutes_ago)).isoformat()
    return {"at": at, "kind": "coordinator", "project": project, "name": name, "session": session}


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.tmp = Path(tmp)
        self.projects = self.tmp / "projects"
        self.projects.mkdir()
        env = {
            sr.PROJECTS_ENV: str(self.projects),
            "HART_EVENTS_DIR": str(self.tmp / "events"),
            "HART_STATUSLINE_DIR": str(self.tmp / "state"),
        }
        self.enterContext(mock.patch.dict(os.environ, env))


class Lineage(Case):
    def test_no_derived_from_record_is_the_session_alone(self) -> None:
        transcript(self.projects, NEW, [])
        self.assertEqual(sr.lineage(NEW), [NEW])
        self.assertEqual(sr.lineage("sid-no-transcript"), ["sid-no-transcript"])
        self.assertEqual(sr.lineage(""), [])

    def test_a_two_step_clear_chain(self) -> None:
        transcript(self.projects, NEW, [(MID, "clear")])
        transcript(self.projects, MID, [(OLD, "clear")], folder="-repo--claude-worktrees-x")
        transcript(self.projects, OLD, [])
        self.assertEqual(sr.lineage(NEW), [NEW, MID, OLD])

    def test_a_chain_broken_by_a_missing_or_unreadable_file_stops_there(self) -> None:
        transcript(self.projects, NEW, [(MID, "clear")])
        self.assertEqual(sr.lineage(NEW), [NEW, MID], "MID has no transcript")
        (self.projects / "-repo" / f"{MID}.jsonl").write_text('{"type": "derived-from", broken\n')
        self.assertEqual(sr.lineage(NEW), [NEW, MID])

    def test_only_a_clear_counts(self) -> None:
        transcript(self.projects, NEW, [(MID, "compact"), (OLD, "fork")])
        self.assertEqual(sr.lineage(NEW), [NEW])

    def test_a_record_for_another_session_or_a_bad_id_is_ignored(self) -> None:
        (self.projects / "-repo").mkdir()
        rec = {"type": "derived-from", "sessionId": OTHER, "sessions": [{"id": OLD, "via": "clear"}]}
        (self.projects / "-repo" / f"{NEW}.jsonl").write_text(json.dumps(rec) + "\n")
        self.assertEqual(sr.lineage(NEW), [NEW])
        transcript(self.projects, MID, [("../x", "clear")])
        self.assertEqual(sr.lineage(MID), [MID])
        self.assertEqual(sr.lineage("../*"), ["../*"], "an id that is no file name reads nothing")

    def test_a_record_whose_sessions_is_no_list_is_skipped(self) -> None:
        (self.projects / "-repo").mkdir()
        for srcs in (5, "x", {"id": OLD, "via": "clear"}, None):
            rec = {"type": "derived-from", "sessionId": NEW, "sessions": srcs}
            (self.projects / "-repo" / f"{NEW}.jsonl").write_text(json.dumps(rec) + "\n")
            self.assertEqual(sr.lineage(NEW), [NEW])

    def test_a_record_past_the_first_lines_is_not_read(self) -> None:
        (self.projects / "-repo").mkdir()
        rec = {"type": "derived-from", "sessionId": NEW, "sessions": [{"id": OLD, "via": "clear"}]}
        filler = "".join(json.dumps({"type": "user", "n": i}) + "\n" for i in range(sr.HEAD_LINES))
        (self.projects / "-repo" / f"{NEW}.jsonl").write_text(filler + json.dumps(rec) + "\n")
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

    def warnings(self, evs: list[dict[str, Any]], running: Any) -> list[str]:
        snap = lanes.Snapshot({"process-followups": PAGE}, [PR], evs, running, NOW)
        return [line for line in lanes.status_lines(snap) if "no longer running" in line]

    def test_a_cleared_lead_is_still_running(self) -> None:
        transcript(self.projects, NEW, [(MID, "clear")])
        transcript(self.projects, MID, [(OLD, "clear")])
        running = sr.running_sessions(self.registry(NEW))
        self.assertEqual(running, {"hart-7": os.getpid(), NEW: os.getpid(), MID: os.getpid(), OLD: os.getpid()})
        self.assertEqual(self.warnings([took("process-followups", OLD, 30)], running), [])
        coord = lanes.coordinator("process-followups", PAGE, [took("process-followups", OLD, 30)])
        assert coord is not None
        self.assertIn(coord.session, sr.lineage(NEW))

    def test_a_cleared_session_shows_once_under_its_name_and_keeps_its_job(self) -> None:
        transcript(self.projects, NEW, [(OLD, "clear")])
        folder, titles, pid = self.registry(NEW), self.tmp / "titles", os.getpid()
        titles.mkdir()
        env = {"HART_SESSIONS_DIR": str(folder), "HART_TITLES_DIR": str(titles), "HART_JOBS_DIR": str(self.tmp)}
        self.enterContext(mock.patch.dict(os.environ, env | {"CLAUDE_PID": str(pid)}))
        at = {"started": NOW.isoformat(), "due": NOW.isoformat(), "updated": NOW.isoformat()}
        job = job_record.BLANK | at | {"id": "x", "state": "running", "branch": "gone", "who": {"session": OLD}}
        read = {"at": NOW.isoformat(), "kind": "context", "context": 40}
        for title, sid in (("", ""), ("tools", OLD), ("tools", NEW)):  # why: a title may be set before or after a clear
            if title:
                (titles / f"{pid}.json").write_text(json.dumps({"title": title, "session": sid, "pid": pid}))
            name = title or "hart-7"
            for evs in (
                [],
                [read | {"session": OLD}],
                [read | {"session": NEW}],
                [read | {"session": s} for s in (OLD, NEW)],
            ):
                rows = sessions.build(evs, NOW)
                self.assertEqual([r["name"] for r in rows], [name], evs)
                jobs = job_lanes.Jobs([job], sr.running_sessions(), ("gone",), sessions.names())
                (row,) = doing.mac(doing.registry(), rows, jobs, [], NOW, lambda _t: False)
                self.assertEqual((row.name, len(row.jobs), row.context), (name, 1, 40 if evs else None))
            self.assertEqual(job_record.condition(job, sr.running_sessions(), (), NOW), "")
            self.assertTrue(session_line.line(NEW, self.tmp).startswith(f"This session: {name} [{NEW}]"))

    def test_a_later_takeover_by_another_session_wins(self) -> None:
        transcript(self.projects, NEW, [(OLD, "clear")])
        running = sr.running_sessions(self.registry(NEW))
        evs = [took("process-followups", OLD, 30), took("process-followups", OTHER, 10, name="hart-9")]
        self.assertEqual(len(self.warnings(evs, running)), 1)
        coord = lanes.coordinator("process-followups", PAGE, evs)
        assert coord is not None
        self.assertNotIn(coord.session, sr.lineage(NEW))

    def test_a_chain_broken_by_a_missing_file_loses_the_match(self) -> None:
        transcript(self.projects, NEW, [(MID, "clear")])
        running = sr.running_sessions(self.registry(NEW))
        self.assertEqual(len(self.warnings([took("process-followups", OLD, 30)], running)), 1)

    def test_no_derived_from_record_behaves_as_before(self) -> None:
        transcript(self.projects, NEW, [])
        running = sr.running_sessions(self.registry(NEW))
        self.assertEqual(running, {"hart-7": os.getpid(), NEW: os.getpid()})
        self.assertEqual(len(self.warnings([took("process-followups", OLD, 30)], running)), 1)
        self.assertEqual(self.warnings([took("process-followups", NEW, 30)], running), [])


class Statusline(Case):
    def takeover(self, project: str, session: str, minutes_ago: int) -> None:
        ev = took(project, session, minutes_ago)
        events.append(
            "coordinator",
            f"x takes over {project}",
            at=datetime.fromisoformat(ev["at"]),
            **{k: ev[k] for k in ("project", "name", "session")},
        )

    def record(self, session: str) -> list[str]:
        return sl.record({"session_id": session, "context_window": {"used_percentage": 40}}, NOW)

    def test_a_two_step_clear_chain(self) -> None:
        transcript(self.projects, NEW, [(MID, "clear")])
        transcript(self.projects, MID, [(OLD, "clear")])
        self.takeover("pf", OLD, 30)
        self.takeover("rt", MID, 20)
        self.assertEqual(self.record(NEW), ["pf", "rt"])

    def test_a_later_takeover_by_another_session_wins(self) -> None:
        transcript(self.projects, NEW, [(OLD, "clear")])
        self.takeover("pf", OLD, 30)
        self.takeover("pf", OTHER, 10)
        self.assertEqual(self.record(NEW), [])


if __name__ == "__main__":
    unittest.main()
