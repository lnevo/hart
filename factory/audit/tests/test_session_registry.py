"""Lead liveness by session id or name, and the session registry reads: wiki/projects/multi-lead.md, its retro."""

from __future__ import annotations

import io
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

hartlib.root.use("factory/agent", "factory/repo")
import lanes  # noqa: E402
import session_line  # noqa: E402
import session_registry  # noqa: E402

NOW = datetime(2026, 12, 5, 20, 0).astimezone()
PAGE = "# Process reset\n\nStatus: active\nLead: hart-43, since 2026-12-05 19:20\n\nGoal: x.\n"


def pr(number: int, body: str) -> dict[str, Any]:
    return {"number": number, "body": body, "state": "OPEN", "isDraft": False, "mergedAt": "", "headRefName": "b"}


def ev(kind: str, minutes_ago: int = 10, **fields: Any) -> dict[str, Any]:
    return {"at": (NOW - timedelta(minutes=minutes_ago)).isoformat(), "kind": kind, **fields}


class Warnings(unittest.TestCase):
    def lines(self, page: str, prs: Any, evs: list[dict[str, Any]], running: Any) -> list[str]:
        return lanes.status_lines(lanes.Snapshot({"process-reset": page}, prs, evs, running, NOW))

    def test_a_renamed_lead_is_running_by_its_session_id(self) -> None:
        evs = [ev("coordinator", project="process-reset", name="hart-a7", session="sid-a7")]
        prs = [pr(3, "Lane P-L3 of process-reset")]
        renamed = {"passkey lead": 1, "sid-a7": 1}
        self.assertFalse([l for l in self.lines(PAGE, prs, evs, renamed) if "no longer running" in l])
        gone = [l for l in self.lines(PAGE, prs, evs, {"hart-b2": 2, "sid-b2": 2}) if "no longer running" in l]
        self.assertEqual(
            gone, ["  warning: process-reset's lead hart-a7 is no longer running; make takeover PROJECT=process-reset"]
        )
        self.assertEqual(lanes.coordinator("process-reset", PAGE, evs).session, "sid-a7")

    def test_a_lead_with_no_session_id_still_matches_by_name(self) -> None:
        prs = [pr(3, "Lane P-L3 of process-reset")]
        old_event = [ev("coordinator", project="process-reset", name="hart-a7")]
        self.assertFalse([l for l in self.lines(PAGE, prs, old_event, {"hart-a7": 1}) if "warning" in l])
        self.assertEqual(lanes.coordinator("process-reset", PAGE, []).session, "")
        self.assertFalse([l for l in self.lines(PAGE, prs, [], {"hart-43": 1}) if "warning" in l])


class Sessions(unittest.TestCase):
    def test_own_name_and_running_sessions_read_the_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / f"{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(), "name": "hart-43"}))
            (folder / "999999.json").write_text(json.dumps({"pid": 999999, "name": "hart-gone"}))
            (folder / "bad.json").write_text("{")
            with mock.patch.dict(os.environ, {"CLAUDE_PID": str(os.getpid())}):
                self.assertEqual(lanes.own_name(folder), "hart-43")
            self.assertEqual(lanes.running_sessions(folder), {"hart-43": os.getpid()})
            self.assertIsNone(lanes.running_sessions(folder / "missing"))
            with mock.patch.dict(os.environ, {"CLAUDE_PID": str(os.getpid())}):
                self.assertEqual(lanes.session_of("hart-43", folder), "", "an entry with no sessionId")
            with mock.patch.dict(os.environ, {"CLAUDE_PID": ""}):
                self.assertEqual(lanes.session_of("hart-43", folder), "")
            with mock.patch.dict(os.environ, {"CLAUDE_PID": ""}), self.assertRaises(lanes.LaneError):
                lanes.own_name(folder)
            with mock.patch.dict(os.environ, {"CLAUDE_PID": "1"}), self.assertRaises(lanes.LaneError):
                lanes.own_name(folder)


class SessionIds(unittest.TestCase):
    def registry(self, tmp: str) -> Path:
        folder = Path(tmp)
        me = {"pid": os.getpid(), "name": "passkey lead", "sessionId": "sid-live"}
        (folder / f"{os.getpid()}.json").write_text(json.dumps(me))
        (folder / "999999.json").write_text(json.dumps({"pid": 999999, "name": "hart-gone", "sessionId": "sid-dead"}))
        (folder / "list.json").write_text("[1]")
        return folder

    def test_a_live_session_is_keyed_by_name_and_id_and_a_dead_one_by_neither(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            running = lanes.running_sessions(self.registry(tmp))
        self.assertEqual(running, {"passkey lead": os.getpid(), "sid-live": os.getpid()})

    def test_a_renamed_lead_is_running_and_a_dead_pid_with_its_id_is_not(self) -> None:
        when = NOW
        with tempfile.TemporaryDirectory() as tmp:
            running = lanes.running_sessions(self.registry(tmp))
        assert running is not None
        renamed = lanes.Coordinator("Telling the dispatcher", when, "event", "sid-live")
        dead = lanes.Coordinator("Telling the dispatcher", when, "event", "sid-dead")
        by_name = lanes.Coordinator("passkey lead", when, "page")
        self.assertTrue(lanes.lead_running(renamed, running))
        self.assertFalse(lanes.lead_running(dead, running))
        self.assertTrue(lanes.lead_running(by_name, running))
        self.assertFalse(lanes.lead_running(lanes.Coordinator("hart-gone", when, "page"), running))
        reused = lanes.Coordinator("passkey lead", when, "event", "sid-dead")
        self.assertFalse(lanes.lead_running(reused, running), "a later session took the dead lead's name")

    def test_the_session_id_is_this_sessions_and_only_for_its_own_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.registry(tmp)
            with mock.patch.dict(os.environ, {"CLAUDE_PID": str(os.getpid())}):
                self.assertEqual(lanes.session_of("passkey lead", folder), "sid-live")
                self.assertEqual(lanes.session_of("hart-other", folder), "")

    def test_make_takeover_logs_this_sessions_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lanes, "takeover", return_value=[]) as took:
            folder = self.registry(tmp)
            env = {"CLAUDE_PID": str(os.getpid()), "HART_SESSIONS_DIR": str(folder), "HART_TITLES_DIR": f"{tmp}/titles"}
            with (
                mock.patch.dict(os.environ, env),
                mock.patch.object(lanes, "require_project", side_effect=str),
                mock.patch.object(lanes.tab_title, "set_title") as titled,
            ):  # why: never retitle the tty running the tests
                self.assertEqual(lanes.main(["takeover", "process-reset"]), 0)
                self.assertEqual(lanes.main(["takeover", "process-reset", "--name", "passkey lead"]), 0)
        self.assertEqual([c.args[0].session for c in took.call_args_list], ["sid-live", "sid-live"])
        self.assertEqual([c.args for c in titled.call_args_list], [("process-reset lead",)] * 2)
        self.assertEqual(took.call_args_list[0].args[0].name, "passkey lead")

    def test_make_takeover_with_another_sessions_name_stops_and_names_both(self) -> None:
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lanes, "takeover", return_value=[]) as took:
            env = {
                "CLAUDE_PID": str(os.getpid()),
                "HART_SESSIONS_DIR": str(self.registry(tmp)),
                "HART_TITLES_DIR": f"{tmp}/titles",
            }
            with (
                mock.patch.dict(os.environ, env),
                mock.patch.object(lanes, "require_project", side_effect=str),
                mock.patch.object(lanes.tab_title, "set_title") as titled,
                mock.patch.object(sys, "stderr", err),
            ):
                self.assertEqual(lanes.main(["takeover", "process-reset", "--name", "fresh"]), 2)
        took.assert_not_called()
        titled.assert_not_called()
        self.assertIn("NAME=fresh is not this session's name, passkey lead", err.getvalue())

    def test_a_name_the_registry_does_not_know_is_taken_as_given(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CLAUDE_PID": ""}):
            self.assertEqual(lanes.lead_name(" hart-9 ", "p", Path(tmp)), "hart-9")
            with self.assertRaises(lanes.LaneError):
                lanes.lead_name("", "p", Path(tmp))


class SessionLine(unittest.TestCase):
    def project(self, tmp: str, lead: str, status: str = "active") -> Path:
        pages = Path(tmp) / "project" / "wiki" / "projects"
        pages.mkdir(parents=True)
        (pages / "loose-ends.md").write_text(
            f"# Loose ends\n\nStatus: {status}\nLead: {lead}, since 2026-12-12 23:05\n"
        )
        (pages / "other.md").write_text("# Other\n\nStatus: active\nLead: ux-facts, since 2026-12-12 20:00\n")
        return pages.parents[1]

    def registry(self, tmp: str, **entry: Any) -> Path:
        folder = Path(tmp) / "sessions"
        folder.mkdir(parents=True)
        (folder / "4242.json").write_text(json.dumps({"pid": 4242, **entry}))
        return folder

    def test_a_renamed_lead_sees_its_name_id_and_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.registry(tmp, name="fresh", sessionId="old-id-before-clear")
            got = session_line.line("fb6f41a5-2131", self.project(tmp, "fresh"), {"CLAUDE_PID": "4242"}, folder)
        self.assertTrue(got.startswith("This session: fresh [fb6f41a5], lead of loose-ends ("), got)

    def test_without_claude_pid_the_hooks_session_id_finds_the_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.registry(tmp, name="hart-7", sessionId="abcdef0123")
            got = session_line.line("abcdef0123", self.project(tmp, "fresh"), {}, folder)
        self.assertTrue(got.startswith("This session: hart-7 [abcdef01], no project ("), got)

    def test_a_closed_page_does_not_make_the_session_its_lead(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.registry(tmp, name="fresh")
            got = session_line.line("", self.project(tmp, "fresh", "closed"), {"CLAUDE_PID": "4242"}, folder)
        self.assertTrue(got.startswith("This session: fresh, no project ("), got)

    def setUp(self) -> None:
        patch = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"})  # why: no test reads the real event log
        patch.start()
        self.addCleanup(patch.stop)

    def takeovers(self, tmp: str, *evs: dict[str, Any]) -> Path:
        folder = Path(tmp) / "events"
        folder.mkdir(parents=True)
        (folder / "2026-12-14.jsonl").write_text("".join(json.dumps({"kind": "coordinator", **e}) + "\n" for e in evs))
        return folder

    def test_a_cleared_lead_is_still_lead_by_its_takeover_event(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.registry(tmp, name="fresh", sessionId="old-id")
            project = self.project(tmp, "loose lead")
            env = {"CLAUDE_PID": "4242", "HART_TITLES_DIR": f"{tmp}/titles"}  # why: /clear removed the title record
            took = {"at": "2026-12-14T01:00:00+00:00", "project": "loose-ends", "name": "fresh", "title": "loose lead"}
            log = self.takeovers(tmp, {**took, "session": "old-id"})
            env["HART_EVENTS_DIR"] = str(log)
            by_name = session_line.line("new-id", project, env, folder)
            by_id = session_line.line("old-id", project, env, self.registry(tmp + "/b", name="renamed"))
            later = {**took, "at": "2026-12-14T02:00:00+00:00", "name": "other", "session": "x"}
            env["HART_EVENTS_DIR"] = str(self.takeovers(tmp + "/c", took, later))
            taken = session_line.line("new-id", project, env, folder)
            env["HART_EVENTS_DIR"] = str(Path(tmp) / "missing")
            none = session_line.line("new-id", project, env, folder)
        self.assertTrue(by_name.startswith("This session: fresh [new-id], lead of loose-ends ("), by_name)
        self.assertIn("lead of loose-ends (", by_id)
        self.assertIn(", no project (", taken)
        self.assertIn(", no project (", none)

    def test_a_takeover_event_does_not_outlast_a_newer_lead_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.registry(tmp, name="fresh")
            took = {"at": "2026-12-14T01:00:00+00:00", "project": "loose-ends", "name": "fresh", "title": "loose lead"}
            env = {"CLAUDE_PID": "4242", "HART_EVENTS_DIR": str(self.takeovers(tmp, took))}
            got = session_line.line("", self.project(tmp, "someone else"), env, folder)
        self.assertIn(", no project (", got)

    def test_no_name_says_so_and_how_to_find_the_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = self.project(tmp, "fresh")
            unnamed = session_line.line("abc", project, {"CLAUDE_PID": "4242"}, self.registry(tmp, sessionId="abc"))
            missing = session_line.line("zzz", project, {"CLAUDE_PID": "1"}, Path(tmp) / "sessions")
        self.assertIn("no name in Claude Code's session registry [abc]", unnamed)
        self.assertIn("not found in Claude Code's session registry [zzz]", missing)
        for got in (unnamed, missing):
            self.assertIn("no project known; ListAgents lists the names the desk can address", got)


class SessionStarted(unittest.TestCase):
    def run_start(self, tmp: str, source: str) -> tuple[mock.MagicMock, Path]:
        folder = Path(tmp) / "sessions"
        folder.mkdir(exist_ok=True)
        (folder / "4242.json").write_text(json.dumps({"pid": 4242, "name": "rt-lead", "sessionId": "8ad879e9-old"}))
        log = Path(tmp) / "session-events.log"
        env = {"CLAUDE_PID": "4242", "HART_SESSION_EVENTS": str(log), "HART_TITLES_DIR": f"{tmp}/titles"}
        with mock.patch.object(session_line.tab_title, "set_title") as tab:
            session_line.started("new-id", source, env, folder)
        return tab, log

    def test_a_clear_resets_the_tab_and_logs_one_line_for_the_desk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tab, log = self.run_start(tmp, "clear")
            tab.assert_called_once()
            self.assertEqual("new session", tab.call_args.args[0])
            fields = log.read_text().splitlines()[0].split("\t")
            self.assertEqual(["8ad879e9", "rt-lead", "cleared"], fields[1:])

    def test_a_startup_resets_the_tab_and_logs_a_new_session_for_the_desk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tab, log = self.run_start(tmp, "startup")
            tab.assert_called_once()
            fields = log.read_text().splitlines()[0].split("\t")
            self.assertEqual(["8ad879e9", "rt-lead", "new"], fields[1:])
            datetime.fromisoformat(fields[0])

    def test_the_desk_reads_the_newest_start_or_clear_per_session_after_its_last_brief(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "session-events.log"
            log.write_text(
                "2026-12-14T01:00:00+00:00\taaaa1111\trt-lead\tcleared\n"
                "not a line\n"
                "2026-12-14T02:10:00+00:00\tcccc3333\t-\tnew\n"
                "2026-12-14T02:20:00+00:00\tcccc3333\tops-lead\tcleared\n"
                "2026-12-14T02:30:00+00:00\tbbbb2222\tui-lead\tcleared\n"
                "2026-12-14T02:40:00+00:00\tdddd4444\t-\tresumed\n"
            )
            env = {"HART_SESSION_EVENTS": str(log)}
            brief = datetime.fromisoformat("2026-12-14T02:00:00+00:00")
            self.assertEqual(
                ["ops-lead [cccc3333] cleared", "ui-lead [bbbb2222] cleared"], session_line.idle_since(brief, env)
            )
            later = datetime.fromisoformat("2026-12-14T03:00:00+00:00")
            self.assertEqual([], session_line.idle_since(later, env))
            self.assertEqual([], session_line.idle_since(brief, {"HART_SESSION_EVENTS": str(Path(tmp) / "none")}))

    def test_a_resume_or_compact_changes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for source in ("resume", "compact"):
                tab, log = self.run_start(tmp, source)
                tab.assert_not_called()
                self.assertFalse(log.exists())


class Registry(unittest.TestCase):
    def test_an_entry_that_is_not_an_object_or_has_no_name_is_a_registry_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with mock.patch.dict(os.environ, {"CLAUDE_PID": "4242"}):
                (folder / "4242.json").write_text("[1]")
                with self.assertRaisesRegex(session_registry.RegistryError, "not a JSON object"):
                    session_registry.own_entry(folder)
                (folder / "4242.json").write_text(json.dumps({"pid": 4242, "sessionId": "sid-x"}))
                with self.assertRaisesRegex(session_registry.RegistryError, "has no name"):
                    session_registry.own_name(folder)
                self.assertEqual(session_registry.session_of("", folder), "")

    def test_no_registry_folder_is_none_not_an_empty_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(session_registry.running_sessions(Path(tmp) / "missing"))
            self.assertEqual(session_registry.running_sessions(Path(tmp)), {})


if __name__ == "__main__":
    unittest.main()
