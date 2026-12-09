"""Owner notices, lane P-L29 of wiki/projects/process-reset.md."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
import events  # noqa: E402
import owner_notify as N  # noqa: E402

REAL_LOAD_DECISIONS = N.load_decisions

NOW = datetime.fromisoformat("2026-12-05T22:00:00-05:00")


def done(stdout: str = "", code: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


class Recorder:
    def __init__(self, answers: dict[str, subprocess.CompletedProcess[str]] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.answers = answers or {}

    def __call__(self, args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        for part, answer in self.answers.items():
            if part in " ".join(args):
                return answer
        return done()


class Decisions(unittest.TestCase):
    def test_no_list_gives_nothing(self) -> None:
        self.assertEqual(N.decisions_waiting(None), [])

    def test_each_waiting_decision_is_one_notice(self) -> None:
        found = N.decisions_waiting([{"id": "d1"}, "d2", {"question": "no id"}])
        self.assertEqual([n.key for n in found], ["decision:d1", "decision:d2"])
        self.assertTrue(all(n.trigger == "decision" for n in found))

    def test_the_p_l27_module_is_read_when_present_and_skipped_when_absent(self) -> None:
        with mock.patch.dict(sys.modules, {"decisions": None}):
            self.assertIsNone(N.load_decisions(NOW))
        fake = types.ModuleType("decisions")
        fake.waiting = lambda evs: [{"id": "d9", "seen": len(evs)}]  # type: ignore[attr-defined]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_EVENTS_DIR": tmp}):
            with mock.patch.dict(sys.modules, {"decisions": fake}):
                self.assertEqual(N.load_decisions(NOW), [{"id": "d9", "seen": 0}])

    def test_the_real_module_gets_the_event_log_and_lists_an_open_ask(self) -> None:
        import decisions

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_EVENTS_DIR": tmp}):
            with mock.patch.object(decisions, "name_check", return_value=lambda text: False):
                ask = {"id": "D1203-abcd", "project": "process-reset", "options": ["Yes", "No"]}
                events.append("ask", "Keep one answers file?", at=NOW - timedelta(days=2), **ask)
                old = {**ask, "id": "D1026-0000"}
                events.append("ask", "Older than the lookback", at=NOW - timedelta(days=40), **old)
                found = N.decisions_waiting(N.load_decisions(NOW))
                self.assertEqual([n.key for n in found], ["decision:D1203-abcd"])
                events.append("answer", "A", at=NOW - timedelta(days=1), id="D1203-abcd")
                self.assertEqual(N.load_decisions(NOW), [])

    def test_a_missing_import_inside_the_module_is_an_error_not_an_absent_list(self) -> None:
        inner = ModuleNotFoundError("No module named 'yaml'", name="yaml")
        with mock.patch.object(N.importlib, "import_module", side_effect=inner):
            with self.assertRaises(ModuleNotFoundError):
                N.load_decisions(NOW)
        with mock.patch.object(N.importlib, "import_module", side_effect=ImportError("cannot import name x")):
            with self.assertRaises(ImportError):
                N.load_decisions(NOW)


def run_of(ident: int, conclusion: str, event: str = "push") -> dict[str, Any]:
    return {"databaseId": ident, "conclusion": conclusion, "status": "completed", "event": event}


class MainRed(unittest.TestCase):
    def test_two_failures_in_a_row_notify_once_per_streak(self) -> None:
        found = N.main_red([run_of(3, "failure"), run_of(2, "failure"), run_of(1, "success")])
        self.assertEqual([n.key for n in found], ["main-red:2"])
        longer = N.main_red([run_of(4, "timed_out"), run_of(3, "failure"), run_of(2, "failure"), run_of(1, "success")])
        self.assertEqual([n.key for n in longer], ["main-red:2"])

    def test_one_failure_or_a_green_between_is_not_red(self) -> None:
        self.assertEqual(N.main_red([run_of(3, "failure"), run_of(2, "success"), run_of(1, "failure")]), [])
        self.assertEqual(N.main_red([run_of(1, "failure")]), [])

    def test_cancelled_running_and_pull_request_runs_do_not_count(self) -> None:
        runs = [run_of(5, ""), run_of(4, "failure"), run_of(3, "cancelled"), run_of(2, "failure")]
        self.assertEqual([n.key for n in N.main_red(runs)], ["main-red:2"])
        self.assertEqual(N.main_red([run_of(2, "failure"), run_of(1, "failure", "pull_request")]), [])


def block(session: str, rule: str, at: datetime = NOW, hook: str = "subagent_guard") -> dict[str, Any]:
    return {"at": at.isoformat(), "hook": hook, "rule": rule, "session": session, "command": "x"}


class GuardRepeats(unittest.TestCase):
    def test_one_rule_twice_in_one_session_today_notifies(self) -> None:
        rows = [block("s1", "git-write"), block("s1", "git-write"), block("s2", "git-write")]
        found = N.guard_repeats(rows, NOW)
        self.assertEqual([n.key for n in found], ["guard:2026-12-05:subagent_guard:git-write"])
        self.assertIn("1 session(s)", found[0].text)

    def test_once_per_session_yesterday_or_unreadable_rows_do_not(self) -> None:
        yesterday = NOW - timedelta(days=1)
        rows = [
            block("s1", "git-write"),
            block("s2", "git-write"),
            block("s3", "make-split", yesterday),
            block("s3", "make-split", yesterday),
            {"at": "not a time", "hook": "h", "rule": "r", "session": "s4"},
            {"hook": "h"},
        ]
        self.assertEqual(N.guard_repeats(rows, NOW), [])

    def test_the_block_log_is_read_line_by_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "blocks.jsonl"
            log.write_text(json.dumps(block("s1", "r")) + "\nnot json\n[]\n", encoding="utf-8")
            self.assertEqual(len(N.block_rows(log)), 1)
            self.assertEqual(N.block_rows(Path(tmp) / "missing"), [])


def note(lane: str, eta: str = "", text: str = "", at: datetime = NOW - timedelta(hours=2)) -> dict[str, Any]:
    ev = {"at": at.isoformat(), "kind": "note", "project": "process-reset", "lane": lane, "text": text}
    return {**ev, "eta": eta} if eta else ev


def pr(lane: str, state: str) -> dict[str, Any]:
    return {"number": 1, "state": state, "body": f"Lane {lane} of process-reset: x"}


class LanesLate(unittest.TestCase):
    running = {"process-reset"}

    def setUp(self) -> None:
        self.addCleanup(time.tzset)  # why: work.eta_at reads ETAs on the local clock, NOW is New York's, CI is UTC
        self.enterContext(mock.patch.dict(os.environ, {"TZ": "America/New_York"}))
        time.tzset()

    def late(self, evs: list[dict[str, Any]], prs: list[dict[str, Any]] | None = None) -> list[str]:
        return [n.lane for n in N.lanes_late(evs, prs or [], NOW, self.running)]

    def test_a_lane_past_its_eta_and_grace_notifies(self) -> None:
        found = N.lanes_late([note("P-L1", "21:00")], [], NOW, self.running)
        self.assertEqual([(n.trigger, n.project, n.lane) for n in found], [("lane-late", "process-reset", "P-L1")])
        self.assertIn("21:00", found[0].text)

    def test_within_the_grace_or_without_an_eta_it_does_not(self) -> None:
        self.assertEqual(self.late([note("P-L1", "21:45"), note("P-L2", text="started")]), [])

    def test_a_merged_lane_does_not(self) -> None:
        self.assertEqual(self.late([note("P-L1", "21:00")], [pr("P-L1", "MERGED")]), [])
        self.assertEqual(self.late([note("P-L1", "21:00"), note("P-L1", text="merged #12")]), [])
        lane_done = {
            "at": NOW.isoformat(),
            "kind": "lane",
            "project": "process-reset",
            "lane": "P-L1",
            "status": "done",
        }
        self.assertEqual(self.late([note("P-L1", "21:00"), lane_done]), [])

    def test_an_open_pr_beside_a_merged_one_is_still_late(self) -> None:
        self.assertEqual(self.late([note("P-L1", "21:00")], [pr("P-L1", "MERGED"), pr("P-L1", "OPEN")]), ["P-L1"])

    def test_a_project_not_running_is_skipped_and_a_new_eta_is_a_new_key(self) -> None:
        self.assertEqual(N.lanes_late([note("P-L1", "21:00")], [], NOW, set()), [])
        first = N.lanes_late([note("P-L1", "20:00")], [], NOW, self.running)[0].key
        second = N.lanes_late([note("P-L1", "20:00"), note("P-L1", "21:00")], [], NOW, self.running)[0].key
        self.assertNotEqual(first, second)

    def test_lane_ids_match_without_case_and_with_a_digit_prefix(self) -> None:
        self.assertEqual(self.late([note("p-l1", "21:00")], [pr("P-L1", "MERGED")]), [])
        self.assertEqual(self.late([note("P2-L1", "21:00")], [pr("P2-L1", "MERGED")]), [])
        found = N.lanes_late([note("P-L1", "21:00"), note("p-l1", "21:00")], [], NOW, self.running)
        self.assertEqual([n.lane for n in found], ["P-L1"])

    def test_a_branch_only_removal_ends_the_lane_its_worktree_named(self) -> None:
        start = {**note("P-L1"), "kind": "worktree", "branch": "agent/claude/p-l1", "status": "running"}
        removed = {"at": NOW.isoformat(), "kind": "worktree", "branch": "agent/claude/p-l1", "status": "done"}
        self.assertEqual(self.late([start, note("P-L1", "21:00"), removed]), [])
        other = {**removed, "branch": "agent/claude/other"}
        self.assertEqual(self.late([start, note("P-L1", "21:00"), other]), ["P-L1"])

    def test_an_eta_note_after_the_lane_ended_does_not_reopen_it(self) -> None:
        ended = {**note("P-L1"), "kind": "lane", "status": "done"}
        self.assertEqual(self.late([ended, note("P-L1", "21:00")]), [])
        self.assertEqual(self.late([note("P-L1", text="merged #12"), note("P-L1", "21:00")]), [])
        again = {**ended, "status": "running"}
        self.assertEqual(self.late([ended, again, note("P-L1", "21:00")]), ["P-L1"])

    def test_running_projects_come_from_the_status_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.md").write_text("# A\n\nStatus: active\n", encoding="utf-8")
            Path(tmp, "b.md").write_text("# B\n\nStatus: done\n", encoding="utf-8")
            self.assertEqual(N.running_projects(Path(tmp)), {"a"})


class Compaction(unittest.TestCase):
    def test_an_automatic_compaction_of_a_main_session_with_a_lane_running_notifies(self) -> None:
        found = N.compaction({"trigger": "auto", "session_id": "abcdef123456"}, True, NOW)
        self.assertEqual([n.key for n in found], ["compaction:abcdef12:20261205T2200"])

    def test_manual_subagent_idle_or_unreadable_does_not(self) -> None:
        for payload, running in (
            ({"trigger": "manual", "session_id": "s"}, True),
            ({"trigger": "auto", "session_id": "s", "agent_id": "a"}, True),
            ({"trigger": "auto", "session_id": "s"}, False),
            ({"trigger": "auto"}, True),
            ("not a payload", True),
        ):
            with self.subTest(payload=payload):
                self.assertEqual(N.compaction(payload, running, NOW), [])

    def test_the_hook_command_never_raises(self) -> None:
        self.assertIn("not checked", N.precompact("{not json", NOW, Recorder())[0])


class Deliver(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        patch = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.folder)})
        patch.start()
        self.addCleanup(patch.stop)

    def logged(self) -> list[dict[str, Any]]:
        return list(events.read(date(2000, 1, 1), self.folder))

    notices = [
        N.Notice("guard-repeat", "k1", "one @someone <!-- x -->"),
        N.Notice("lane-late", "k2", "two", "process-reset", "P-L1"),
        N.Notice("main-red", "k3", "red"),
    ]

    def test_a_dry_run_sends_and_logs_nothing(self) -> None:
        run = Recorder()
        lines = N.deliver(self.notices, set(), True, run)
        self.assertEqual(len(lines), 3)
        self.assertEqual((run.calls, self.logged()), ([], []))

    def test_new_notices_are_portal_lines_and_one_workflow_run(self) -> None:
        run = Recorder()
        N.deliver(self.notices, {"k2"}, False, run)
        self.assertEqual(len(run.calls), 1)
        call = run.calls[0]
        self.assertEqual(call[:4], ["gh", "workflow", "run", N.WORKFLOW])
        self.assertIn("keys=k1 k3", call)
        self.assertNotIn("@", " ".join(call))
        logged = self.logged()
        self.assertEqual(
            [(e["kind"], e["key"], e["github"]) for e in logged], [("notice", "k1", "sent"), ("notice", "k3", "sent")]
        )
        self.assertEqual(N.given(logged), {"k1", "k3"})

    def test_main_red_found_by_check_goes_through_the_workflow_and_its_resend(self) -> None:
        red = N.main_red([run_of(3, "failure"), run_of(2, "failure")])
        run = Recorder()
        N.deliver(red, set(), False, run)
        self.assertIn("keys=main-red:2", run.calls[0])
        evs = [{**e, "at": (NOW - timedelta(hours=2)).isoformat()} for e in self.logged()]
        self.assertEqual(N.given(evs, set(), NOW), set())

    def test_only_whole_notices_that_fit_one_comment_are_sent_and_marked(self) -> None:
        many = [N.Notice("decision", f"d{i}", str(i) * 290) for i in range(5)]
        run = Recorder()
        lines = N.deliver(many, set(), False, run)
        text = next(a for a in run.calls[0] if a.startswith("text="))[5:]
        self.assertEqual(text.split(" | "), [str(i) * 290 for i in range(3)])
        self.assertIn("keys=d0 d1 d2", run.calls[0])
        self.assertEqual([e["key"] for e in self.logged()], ["d0", "d1", "d2"])
        self.assertTrue(any("2 more wait" in ln for ln in lines), lines)
        run = Recorder()
        N.deliver(many, N.given(self.logged()), False, run)
        self.assertIn("keys=d3 d4", run.calls[0])

    def test_a_key_with_spaces_travels_as_one_key(self) -> None:
        run = Recorder()
        N.deliver(N.decisions_waiting(["pick a\tcolour <x>"]), set(), False, run)
        self.assertIn("keys=decision:pick_a_colour_x_", run.calls[0])
        self.assertEqual(N.given(self.logged()), {"decision:pick_a_colour_x_"})
        again = Recorder()
        N.deliver(N.decisions_waiting(["pick a\tcolour <x>"]), N.given(self.logged()), False, again)
        self.assertEqual(again.calls, [])

    def test_a_failed_workflow_run_is_tried_again_next_time(self) -> None:
        N.deliver(self.notices[:1], set(), False, Recorder({"workflow": done(code=1, stderr="offline")}))
        self.assertEqual(N.given(self.logged()), set())
        run = Recorder()
        N.deliver(self.notices[:1], N.given(self.logged()), False, run)
        self.assertEqual(len(run.calls), 1)
        self.assertEqual(N.given(self.logged()), {"k1"})

    def test_nothing_new_sends_nothing(self) -> None:
        run = Recorder()
        self.assertEqual(N.deliver(self.notices, {"k1", "k2", "k3"}, False, run), ["owner notices: none new"])
        self.assertEqual(run.calls, [])

    def test_notice_is_an_event_kind(self) -> None:
        self.assertIn("notice", events.KINDS)


def notice_ev(key: str, github: str, ago: timedelta) -> dict[str, Any]:
    return {"at": (NOW - ago).isoformat(), "kind": "notice", "key": key, "github": github}


class Given(unittest.TestCase):
    def test_a_sent_key_not_on_the_issue_an_hour_later_is_sent_again(self) -> None:
        evs = [notice_ev("old", "sent", timedelta(hours=2)), notice_ev("new", "sent", timedelta(minutes=10))]
        self.assertEqual(N.given(evs, set(), NOW), {"new"})
        self.assertEqual(N.given(evs, {"old"}, NOW), {"old", "new"})

    def test_without_the_issue_read_a_sent_key_counts_as_delivered(self) -> None:
        self.assertEqual(N.given([notice_ev("old", "sent", timedelta(hours=2))], None, NOW), {"old"})

    def test_a_key_on_the_issue_is_seen_after_its_event_left_the_window(self) -> None:
        self.assertEqual(N.given([], {"decision:d1"}, NOW), {"decision:d1"})

    def test_local_and_failed_keys_are_unchanged_by_the_issue(self) -> None:
        evs = [notice_ev("loc", "local", timedelta(hours=2)), notice_ev("bad", "failed", timedelta(minutes=1))]
        self.assertEqual(N.given(evs, set(), NOW), {"loc"})


class WorktreesKept(unittest.TestCase):
    def kept(self, ago: timedelta, action: str = "kept") -> dict[str, Any]:
        path = "/Users/x/hart/.claude/worktrees/hk-x"
        return {"action": action, "path": path, "reason": "stray", "since": (NOW - ago).isoformat()}

    def test_a_worktree_kept_over_a_day_is_one_notice_named_by_its_folder_only(self) -> None:
        found = N.worktrees_kept([self.kept(timedelta(hours=25))], NOW)
        self.assertEqual([n.trigger for n in found], ["worktree-kept"])
        self.assertIn("Worktree hk-x has been kept over 24 hours (stray)", found[0].text)
        self.assertNotIn("/Users", found[0].text + found[0].key)

    def test_under_a_day_waiting_or_unreadable_entries_are_not(self) -> None:
        entries = [
            self.kept(timedelta(hours=23)),
            self.kept(timedelta(days=3), action="waiting"),
            self.kept(timedelta(days=3), action="removed"),
            {"action": "kept", "since": None},
            {"action": "kept", "since": "not a time"},
            "not an entry",
        ]
        self.assertEqual(N.worktrees_kept(entries, NOW), [])

    def test_a_report_older_than_a_few_hours_or_unreadable_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sweep.json"
            self.assertEqual(N.read_report(path, NOW), [])
            path.write_text(json.dumps([self.kept(timedelta(days=2))]), encoding="utf-8")
            stamp = (NOW - timedelta(minutes=50)).timestamp()
            os.utime(path, (stamp, stamp))
            self.assertEqual(len(N.read_report(path, NOW)), 1)
            stamp = (NOW - N.REPORT_FRESH - timedelta(minutes=1)).timestamp()
            os.utime(path, (stamp, stamp))
            self.assertEqual(N.read_report(path, NOW), [])
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(N.read_report(path, datetime.now().astimezone()), [])


class Check(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        env = {"HART_EVENTS_DIR": str(self.folder), "HART_BLOCK_LOG": str(self.folder / "none.jsonl")}
        for patch in (
            mock.patch.dict(os.environ, env),
            mock.patch.object(N, "running_projects", return_value=set()),
            mock.patch.object(N, "load_decisions", return_value=[{"id": "d1"}]),
            mock.patch.object(N, "SWEEP_REPORT", self.folder / "sweep.json"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_worktree_kept_over_a_day_is_sent_once(self) -> None:
        kept = {
            "action": "kept",
            "path": "/r/.claude/worktrees/hk-x",
            "reason": "dirty",
            "since": "2026-12-04T10:00:00+00:00",
        }
        (self.folder / "sweep.json").write_text(json.dumps([kept]), encoding="utf-8")
        first = self.run_check("")
        keys = next(c for c in first.calls if c[:3] == ["gh", "workflow", "run"])[-1]
        self.assertIn("worktree-kept:hk-x:2026-12-04T10:00:00+00:00", keys)
        self.assertFalse(self.dispatched(self.run_check("")))

    def run_check(self, marks: str) -> Recorder:
        run = Recorder(
            {
                "state=all": done("12\n"),
                "comments?per_page": done(marks),
                "pr list": done("[]"),
                "run list": done("[]"),
            }
        )
        N.check(False, NOW, run, "o/r")
        return run

    def dispatched(self, run: Recorder) -> bool:
        return any(c[:3] == ["gh", "workflow", "run"] for c in run.calls)

    def test_a_dispatch_the_workflow_dropped_is_sent_again(self) -> None:
        events.append("notice", "x", at=NOW - timedelta(hours=2), key="decision:d1", github="sent")
        self.assertTrue(self.dispatched(self.run_check("")))

    def test_a_notice_on_the_issue_is_not_sent_again_after_the_window(self) -> None:
        run = self.run_check("<!-- owner-notice key=decision:d1 -->")
        self.assertFalse(self.dispatched(run))

    def test_an_open_ask_in_the_event_log_reaches_the_owner(self) -> None:
        import decisions

        events.append("ask", "Keep one answers file?", at=NOW - timedelta(days=1), id="D1204-beef", options=["A", "B"])
        with (
            mock.patch.object(N, "load_decisions", REAL_LOAD_DECISIONS),
            mock.patch.object(decisions, "name_check", return_value=lambda text: False),
        ):
            lines = N.check(True, NOW, Recorder({"pr list": done("[]"), "run list": done("[]")}), "o/r")
        self.assertFalse(any("decisions not read" in ln for ln in lines), lines)
        self.assertTrue(any("D1204-beef" in ln for ln in lines), lines)

    def test_a_broken_decisions_module_is_reported(self) -> None:
        with mock.patch.object(N, "load_decisions", side_effect=ModuleNotFoundError("yaml", name="yaml")):
            lines = N.check(True, NOW, Recorder({"pr list": done("[]"), "run list": done("[]")}), "o/r")
        self.assertTrue(any("decisions not read" in ln for ln in lines), lines)
        self.assertFalse(any("no decision list" in ln for ln in lines), lines)

    def test_an_unreadable_issue_keeps_sent_keys_delivered(self) -> None:
        events.append("notice", "x", at=NOW - timedelta(hours=2), key="decision:d1", github="sent")
        run = Recorder({"state=all": done(code=1, stderr="403"), "pr list": done("[]"), "run list": done("[]")})
        lines = N.check(False, NOW, run, "o/r")
        self.assertFalse(self.dispatched(run))
        self.assertTrue(any("issue not read" in ln for ln in lines), lines)

    def test_a_closed_issue_still_counts_its_keys(self) -> None:
        events.append("notice", "x", at=NOW - timedelta(hours=2), key="decision:d1", github="sent")
        run = self.run_check("<!-- owner-notice key=decision:d1 -->")
        self.assertTrue(any("issues?state=all" in " ".join(c) for c in run.calls), run.calls)
        self.assertFalse(self.dispatched(run))

    def test_without_any_issue_sent_keys_are_not_sent_again(self) -> None:
        events.append("notice", "x", at=NOW - timedelta(hours=2), key="decision:d1", github="sent")
        run = Recorder({"state=all": done(""), "pr list": done("[]"), "run list": done("[]")})
        N.check(False, NOW, run, "o/r")
        self.assertFalse(self.dispatched(run))
        self.assertIsNone(N.posted_keys("o/r", Recorder({"state=all": done("")})))


class Post(unittest.TestCase):
    def setUp(self) -> None:
        patch = mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"})
        patch.start()
        self.addCleanup(patch.stop)

    def test_post_outside_the_workflow_is_refused_before_any_gh_call(self) -> None:
        run = Recorder({"state=all": done(""), "repos/o/r/issues -f": done("40\n")})
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):
            with self.assertRaises(RuntimeError):
                N.post("t", ["k"], "o/r", run)
            self.assertEqual(N.main(["post", "--text", "t", "--keys", "k"]), 1)
        self.assertEqual(run.calls, [])

    def test_a_new_key_is_posted_with_the_mention_and_its_marker(self) -> None:
        run = Recorder({"state=all": done("12\n"), "comments?per_page": done("<!-- owner-notice key=old -->\n")})
        self.assertEqual(N.post("main @x is <b>red</b>", ["old", "new"], "o/r", run), "posted on #12")
        body = next(a for a in run.calls[-1] if a.startswith("body="))
        self.assertTrue(body.startswith(f"body=@{N.OWNER_LOGIN} main  x is  b red"), body)
        self.assertIn("<!-- owner-notice key=new -->", body)
        self.assertNotIn("key=old", body)

    def test_keys_already_on_the_issue_post_nothing(self) -> None:
        run = Recorder({"state=all": done("12\n"), "comments?per_page": done("<!-- owner-notice key=k -->")})
        self.assertEqual(N.post("t", ["k"], "o/r", run), "already on #12")
        self.assertEqual(len(run.calls), 2)

    def test_the_issue_is_opened_when_there_is_none(self) -> None:
        run = Recorder({"state=all": done(""), "repos/o/r/issues -f": done("40\n")})
        self.assertEqual(N.post("t", ["k"], "o/r", run), "posted on #40")
        self.assertIn(f"title={N.ISSUE_TITLE}", run.calls[1])

    def test_a_failed_read_raises_so_the_workflow_fails(self) -> None:
        with self.assertRaises(RuntimeError):
            N.post("t", ["k"], "o/r", Recorder({"state=all": done(code=1, stderr="403")}))


if __name__ == "__main__":
    unittest.main()
