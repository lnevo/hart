"""PR owner records, the Stop hook and the unlanded-PR sweep (factory/agent/pr_owner.py; wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
hartlib.root.use("factory/audit/tests")
import events  # noqa: E402
import land_job  # noqa: E402
import owner_notify  # noqa: E402
import pr_owner as P  # noqa: E402
import pr_unlanded as U  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HOOK = ROOT / ".claude/hooks/pr_owner_stop.py"
NOW = datetime.fromisoformat("2026-12-09T17:00:00-05:00")
SESSION = "11111111-2222-3333-4444-555555555555"
ENV = {"CLAUDE_CODE_SESSION_ID": SESSION, "CLAUDE_PID": "4242"}


def done(stdout: Any = None, code: int = 0) -> subprocess.CompletedProcess[str]:
    text = stdout if isinstance(stdout, str) else json.dumps(stdout)
    return subprocess.CompletedProcess([], code, text, "" if code == 0 else "gh failed")


class Gh:
    def __init__(self, answer: subprocess.CompletedProcess[str] | Exception) -> None:
        self.answer = answer
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


PASSED = [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS"}]
RUNNING = [{"__typename": "CheckRun", "status": "IN_PROGRESS", "conclusion": ""}]
RED = [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"}]


class Folders(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.owners, self.land, self.projects = self.tmp / "owners", self.tmp / "land", self.tmp / "projects"
        env = {
            P.OWNERS_ENV: str(self.owners),
            P.LAND_ENV: str(self.land),
            U.PROJECTS_ENV: str(self.projects),
            "HART_EVENTS_DIR": str(self.tmp / "events"),
        }
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)

    def own(self, pr: int = 7, session: str = SESSION, pid: int = 4242, reminded: str = "") -> P.Owner:
        owner = P.Owner(pr, f"agent/claude/t{pr}", "a" * 40, session, pid, NOW.isoformat(), "/wt", reminded)
        P.save(owner)
        return owner


class Record(Folders):
    def test_make_ready_records_the_session_and_process_it_runs_under(self) -> None:
        line = P.record(7, "agent/claude/t", "b" * 40, Path("/wt"), ENV)
        owner = P.read(7)
        assert owner is not None
        self.assertEqual((SESSION, 4242, "agent/claude/t"), (owner.session, owner.pid, owner.branch))
        self.assertIn("make highball PR=7", line)

    def test_a_second_ready_by_the_same_session_keeps_the_reminder_spent(self) -> None:
        self.own(reminded="2026-12-09T16:00:00-05:00")
        P.record(7, "agent/claude/t7", "c" * 40, Path("/wt"), ENV)
        self.assertTrue(P.read(7).reminded)  # type: ignore[union-attr]

    def test_another_session_taking_the_pr_over_is_reminded_afresh(self) -> None:
        self.own(session="other", reminded="2026-12-09T16:00:00-05:00")
        P.record(7, "agent/claude/t7", "c" * 40, Path("/wt"), ENV)
        owner = P.read(7)
        self.assertEqual((SESSION, ""), (owner.session, owner.reminded))  # type: ignore[union-attr]


class Stop(Folders):
    def reason(self, gh: Gh, active: bool = False, landing: bool = False) -> str:
        payload = {"session_id": SESSION, "stop_hook_active": active}
        return P.stop_reason(payload, ENV, run=gh, is_landing=lambda _n: landing)

    def test_an_open_passing_pr_blocks_the_stop_once_with_the_next_step(self) -> None:
        self.own()
        gh = Gh(done({"state": "OPEN", "statusCheckRollup": PASSED}))
        why = self.reason(gh)
        self.assertIn("make highball PR=7", why)
        self.assertIn("hand it off", why)
        self.assertEqual("", self.reason(gh), "the second stop goes: once per PR")
        self.assertEqual(1, len(gh.calls))

    def test_pending_checks_still_name_the_pr(self) -> None:
        self.own()
        self.assertIn("PR #7", self.reason(Gh(done({"state": "OPEN", "statusCheckRollup": RUNNING}))))

    def test_stop_hook_active_never_blocks_again(self) -> None:
        self.own()
        gh = Gh(done({"state": "OPEN", "statusCheckRollup": PASSED}))
        self.assertEqual("", self.reason(gh, active=True))
        self.assertEqual([], gh.calls)

    def test_a_running_land_job_lets_the_stop_go_without_github(self) -> None:
        self.own()
        gh = Gh(done({"state": "OPEN", "statusCheckRollup": PASSED}))
        self.assertEqual("", self.reason(gh, landing=True))
        self.assertEqual([], gh.calls)

    def test_failing_checks_let_the_stop_go(self) -> None:
        self.own()
        self.assertEqual("", self.reason(Gh(done({"state": "OPEN", "statusCheckRollup": RED}))))
        self.assertEqual("", P.read(7).reminded)  # type: ignore[union-attr]

    def test_cancelled_or_stale_checks_let_the_stop_go(self) -> None:
        self.own()
        for end in ("CANCELLED", "STALE"):
            rollup = [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": end}]
            self.assertEqual("", self.reason(Gh(done({"state": "OPEN", "statusCheckRollup": rollup}))), end)
        self.assertEqual("", P.read(7).reminded)  # type: ignore[union-attr]

    def test_offline_github_is_silent_and_asks_again_next_stop(self) -> None:
        self.own()
        self.assertEqual("", self.reason(Gh(subprocess.TimeoutExpired("gh", 5))))
        self.assertEqual("", self.reason(Gh(done("", code=1))))
        self.assertIn("PR #7", self.reason(Gh(done({"state": "OPEN", "statusCheckRollup": PASSED}))))

    def test_a_merged_pr_drops_its_record(self) -> None:
        self.own()
        self.assertEqual("", self.reason(Gh(done({"state": "MERGED", "statusCheckRollup": PASSED}))))
        self.assertIsNone(P.read(7))

    def test_another_sessions_pr_is_not_this_sessions(self) -> None:
        self.own(session="other", pid=1)
        gh = Gh(done({"state": "OPEN", "statusCheckRollup": PASSED}))
        self.assertEqual("", self.reason(gh))
        self.assertEqual([], gh.calls)

    def test_a_highball_log_without_a_result_is_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        self.assertTrue(P.landing(7, job=lambda n, folder: None))

    def test_a_highball_log_nobody_wrote_to_for_hours_is_not_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        old = time.time() - P.LOG_FRESH - 60
        os.utime(self.land / "7.log", (old, old))
        self.assertFalse(P.landing(7, job=lambda n, folder: None))

    def test_a_highball_log_with_a_result_is_not_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        (self.land / "7.result").write_text("{}")
        self.assertFalse(P.landing(7, job=lambda n, folder: None))

    def test_no_log_and_no_pid_is_not_landing(self) -> None:
        self.land.mkdir()
        self.assertFalse(P.landing(7, job=lambda n, folder: None))

    def test_the_old_pid_file_is_landing_even_with_a_result(self) -> None:
        self.land.mkdir()
        (self.land / "7.result").write_text("{}")
        self.assertTrue(P.landing(7, job=lambda n, folder: 99))

    def test_landing_asks_land_for_its_job(self) -> None:
        self.assertTrue(P.landing(7, job=lambda n, folder: 99 if (n, folder) == (7, self.land) else None))
        self.assertFalse(P.landing(8, job=lambda n, folder: None))

    def test_a_pid_running_land_py_is_the_land_job(self) -> None:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "land.py"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        self.land.mkdir()
        (self.land / "7.pid").write_text(str(proc.pid))
        self.assertEqual(proc.pid, land_job.job_pid(7, self.land))
        self.assertTrue(P.landing(7))

    def test_a_reused_pid_in_the_land_pid_file_is_not_a_land_job(self) -> None:
        self.land.mkdir()
        (self.land / "7.pid").write_text(str(os.getpid()))  # why: a live process that is not land.py
        self.assertFalse(P.landing(7))
        (self.land / "7.pid").write_text("not a pid")
        self.assertFalse(P.landing(7))


class StopHook(Folders):
    def run_hook(self, payload: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "CLAUDE_PID": "4242", "PATH": str(self.tmp / "bin"), "CLAUDE_PROJECT_DIR": str(ROOT)}
        (self.tmp / "bin").mkdir(exist_ok=True)
        gh = self.tmp / "bin/gh"
        gh.write_text('#!/bin/sh\necho \'{"state": "OPEN", "statusCheckRollup": []}\'\n')
        gh.chmod(0o755)
        return subprocess.run(
            [sys.executable, str(HOOK)], input=payload, capture_output=True, text=True, env=env, timeout=60
        )

    def test_the_hook_prints_a_block_decision_once(self) -> None:
        self.own()
        first = self.run_hook(json.dumps({"session_id": SESSION, "stop_hook_active": False}))
        self.assertEqual(0, first.returncode, first.stderr)
        self.assertEqual("block", json.loads(first.stdout)["decision"])
        second = self.run_hook(json.dumps({"session_id": SESSION, "stop_hook_active": False}))
        self.assertEqual(("", 0), (second.stdout, second.returncode))

    def test_an_unreadable_payload_lets_the_stop_go(self) -> None:
        self.own()
        out = self.run_hook("not json")
        self.assertEqual(("", 0), (out.stdout, out.returncode))


def listed(number: int, hours: float, rollup: list[dict[str, str]], branch: str = "") -> dict[str, Any]:
    pushed = (NOW - timedelta(hours=hours)).isoformat()
    return {
        "number": number,
        "headRefName": branch or f"agent/claude/t{number}",
        "statusCheckRollup": rollup,
        "updatedAt": pushed,
    }


class Sweep(Folders):
    def test_an_old_passing_pr_with_no_owner_is_listed(self) -> None:
        found = U.unlanded([listed(2025, 6, PASSED)], NOW, is_landing=lambda _n: False)
        self.assertEqual([2025], [n for n, _ in found])
        self.assertIn("no owner recorded: make highball PR=2025", found[0][1])

    def test_young_failing_landing_or_non_agent_prs_are_not_listed(self) -> None:
        prs = [listed(1, 1, PASSED), listed(2, 6, RED), listed(3, 6, PASSED), listed(4, 6, PASSED, "dependabot/x")]
        self.assertEqual([], U.unlanded(prs, NOW, is_landing=lambda n: n == 3))

    def test_a_live_active_owner_keeps_its_pr_off_the_list(self) -> None:
        self.own(2024, pid=os.getpid())
        transcript = self.projects / "slug" / f"{SESSION}.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("{}\n")
        self.assertEqual("", U.owner_gone(P.read(2024), datetime.now().astimezone()))

    def test_an_idle_owner_session_counts_as_no_owner(self) -> None:
        self.own(2024, pid=os.getpid())
        transcript = self.projects / "slug" / SESSION / "subagents" / "a.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("{}\n")
        old = time.time() - 3 * 3600
        os.utime(transcript, (old, old))
        self.assertIn("idle since", U.owner_gone(P.read(2024), datetime.now().astimezone()))

    def test_a_record_with_no_pid_is_judged_by_its_transcript(self) -> None:
        self.own(2024, pid=0)
        self.assertEqual("owner session not found", U.owner_gone(P.read(2024), NOW))
        transcript = self.projects / "slug" / f"{SESSION}.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("{}\n")
        self.assertEqual("", U.owner_gone(P.read(2024), datetime.now().astimezone()))

    def test_a_record_younger_than_the_list_or_a_full_page_drops_nothing(self) -> None:
        P.save(P.Owner(98, "agent/claude/t98", "a" * 40, SESSION, 1, NOW.isoformat()))
        self.assertEqual([], U.sweep(NOW + timedelta(minutes=1), 8, Gh(done([]))))
        self.assertIsNotNone(P.read(98))
        full = [listed(n, 0.5, PASSED) for n in range(1, U.LIST_LIMIT + 1)]
        U.sweep(NOW + timedelta(hours=1), 8, Gh(done(full)))
        self.assertIsNotNone(P.read(98))
        U.sweep(NOW + timedelta(hours=1), 8, Gh(done([])))
        self.assertIsNone(P.read(98))

    def test_a_dead_owner_process_counts_as_no_owner(self) -> None:
        self.own(2024, pid=4242)
        self.assertIn("gone", U.owner_gone(P.read(2024), NOW, alive=lambda _p: False))

    def test_the_sweep_prints_raises_one_alarm_per_pr_and_drops_closed_records(self) -> None:
        P.save(P.Owner(99, "agent/claude/t99", "a" * 40, SESSION, 1, (NOW - timedelta(hours=1)).isoformat()))
        gh = Gh(done([listed(2025, 6, PASSED)]))
        lines, again = U.sweep(NOW, 8, gh), U.sweep(NOW, 8, gh)
        self.assertTrue(lines[0].startswith("Unlanded PRs"))
        self.assertIn("make highball PR=2025", lines[1])
        self.assertEqual(lines, again)
        notices = [e for e in events.read(NOW.date(), kinds=("notice",)) if e.get("trigger") == "pr-unlanded"]
        self.assertEqual(["pr-unlanded:2025"], [e["key"] for e in notices])
        self.assertIsNone(P.read(99))
        self.assertEqual((NOW, frozenset({2025})), P.open_numbers())

    def test_a_dry_run_lists_but_writes_no_record_and_raises_no_alarm(self) -> None:
        P.save(P.Owner(99, "agent/claude/t99", "a" * 40, SESSION, 1, (NOW - timedelta(hours=1)).isoformat()))
        cancelled = [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "CANCELLED"}]
        gh = Gh(done([listed(2025, 6, PASSED), listed(2026, 6, cancelled)]))
        lines = U.sweep(NOW, 8, gh, dry_run=True)
        self.assertEqual(2, len(lines), "the cancelled PR is not listed as unlanded")
        self.assertIn("make highball PR=2025", lines[1])
        self.assertIsNotNone(P.read(99))
        self.assertIsNone(P.open_numbers())
        self.assertEqual([], list(events.read(NOW.date(), kinds=("notice",))))

    def test_a_failed_pr_list_is_one_line_and_drops_nothing(self) -> None:
        self.own(99)
        self.assertIn("not read", U.sweep(NOW, 8, Gh(done("", code=1)))[0])
        self.assertIsNotNone(P.read(99))


class AlarmRecheck(Folders):
    def holds(self, raised: datetime) -> bool:
        ev = {"trigger": "pr-unlanded", "key": "pr-unlanded:2025", "at": raised.isoformat()}
        where = owner_notify.Recheck(self.tmp, self.tmp / "stamp.json")
        return owner_notify.still_holds(ev, where, NOW)

    def test_the_alarm_holds_while_the_pr_is_open_or_unknown(self) -> None:
        raised = NOW - timedelta(minutes=30)
        self.assertTrue(self.holds(raised))
        P.write_json(self.owners / P.OPEN_FILE, {"at": NOW.isoformat(), "open": [2025]})
        self.assertTrue(self.holds(raised))

    def test_the_alarm_drops_once_a_later_sweep_does_not_list_the_pr(self) -> None:
        P.write_json(self.owners / P.OPEN_FILE, {"at": NOW.isoformat(), "open": [1]})
        self.assertFalse(self.holds(NOW - timedelta(minutes=30)))

    def test_an_older_open_list_cannot_drop_it(self) -> None:
        P.write_json(self.owners / P.OPEN_FILE, {"at": (NOW - timedelta(hours=1)).isoformat(), "open": [1]})
        self.assertTrue(self.holds(NOW - timedelta(minutes=30)))

    def test_the_alarm_drops_once_a_land_job_merged_it(self) -> None:
        self.land.mkdir()
        (self.land / "2025.result").write_text(json.dumps({"code": 0, "at": NOW.timestamp()}))
        self.assertFalse(self.holds(NOW - timedelta(minutes=30)))

    def test_pr_unlanded_is_an_alarm_sessions_are_shown(self) -> None:
        self.assertIn("pr-unlanded", owner_notify.ALARMS)


if __name__ == "__main__":
    unittest.main()
