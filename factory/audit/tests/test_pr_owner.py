"""The land-log readers and the unlanded-PR sweep (factory/agent/pr_owner.py, pr_unlanded.py; wiki/AGENTS_GIT.md)."""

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

hartlib.root.use("factory/agent", "factory/repo")
hartlib.root.use("factory/audit/tests")
import events  # noqa: E402
import job_record  # noqa: E402
import owner_notify  # noqa: E402
import pr_owner as P  # noqa: E402
import pr_unlanded as U  # noqa: E402

NOW = datetime.fromisoformat("2026-12-09T17:00:00-05:00")


def done(stdout: Any = None, code: int = 0) -> subprocess.CompletedProcess[str]:
    text = stdout if isinstance(stdout, str) else json.dumps(stdout)
    return subprocess.CompletedProcess([], code, text, "" if code == 0 else "gh failed")


class Gh:
    def __init__(self, answer: subprocess.CompletedProcess[str]) -> None:
        self.answer = answer

    def __call__(self, args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        return self.answer


PASSED = [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS"}]
RED = [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"}]


class Folders(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.owners, self.land = self.tmp / "owners", self.tmp / "land"
        env = {
            P.OWNERS_ENV: str(self.owners),
            "HART_LAND_LOGS": str(self.land),
            "HART_EVENTS_DIR": str(self.tmp / "events"),
            "HART_JOBS_DIR": str(self.tmp / "jobs"),
        }
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)


class Failing(unittest.TestCase):
    def test_a_check_still_in_progress_does_not_count_as_failing(self) -> None:
        self.assertFalse(P.failing([{"__typename": "CheckRun", "status": "IN_PROGRESS", "conclusion": ""}]))


class LandLog(Folders):
    def test_a_land_log_without_a_result_is_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        self.assertTrue(P.landing(7))

    def test_a_land_log_nobody_wrote_to_for_hours_is_not_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        old = time.time() - P.LOG_FRESH - 60
        os.utime(self.land / "7.log", (old, old))
        self.assertFalse(P.landing(7))

    def test_a_land_log_with_a_result_is_not_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        (self.land / "7.result").write_text("{}")
        self.assertFalse(P.landing(7))

    def test_no_log_is_not_landing(self) -> None:
        self.land.mkdir()
        self.assertFalse(P.landing(7))

    def test_a_log_pruned_between_the_two_reads_is_not_landing(self) -> None:
        self.land.mkdir()
        log = self.land / "7.log"
        log.write_text("x")
        exists = Path.exists

        def pruned(path: Path) -> bool:
            if path.suffix == ".result":
                log.unlink()
            return exists(path)

        with mock.patch.object(Path, "exists", pruned):
            self.assertFalse(P.landing(7))
        self.assertFalse(log.exists())


def listed(number: int, hours: float, rollup: list[dict[str, str]], branch: str = "") -> dict[str, Any]:
    pushed = (NOW - timedelta(hours=hours)).isoformat()
    return {
        "number": number,
        "headRefName": branch or f"agent/claude/t{number}",
        "statusCheckRollup": rollup,
        "updatedAt": pushed,
    }


class Sweep(Folders):
    def test_an_old_passing_pr_with_no_land_job_is_listed(self) -> None:
        found = U.unlanded([listed(2025, 6, PASSED)], NOW, is_landing=lambda _n: False)
        self.assertEqual([2025], [n for n, _ in found])
        self.assertIn("last push 6 h ago: make land PR=2025", found[0][1])

    def test_young_failing_landing_or_non_agent_prs_are_not_listed(self) -> None:
        prs = [listed(1, 1, PASSED), listed(2, 6, RED), listed(3, 6, PASSED), listed(4, 6, PASSED, "dependabot/x")]
        self.assertEqual([], U.unlanded(prs, NOW, is_landing=lambda n: n == 3))

    def test_cancelled_stale_or_failed_status_checks_are_not_listed(self) -> None:
        for end in ({"conclusion": "CANCELLED"}, {"conclusion": "STALE"}, {"state": "ERROR"}):
            self.assertEqual([], U.unlanded([listed(5, 6, [end])], NOW, is_landing=lambda _n: False), end)

    def lane_pr(self, due: str | None, body: str = "Lane: rerail W10c-16\nBrief: x", **more: Any) -> dict[str, Any]:
        if due is not None:
            begun = {"started": NOW.isoformat(), "updated": NOW.isoformat(), "due": due, "state": "review", "pr": 7}
            (self.tmp / "jobs").mkdir(exist_ok=True)
            (self.tmp / "jobs/a.json").write_text(json.dumps(job_record.BLANK | begun | {"id": "a"} | more))
        return {**listed(7, 6, PASSED), "body": body, "isDraft": True}

    def alarms(self, pr: dict[str, Any]) -> list[int]:
        return [n for n, _ in U.unlanded([pr], NOW, is_landing=lambda _n: False)]

    def test_a_job_still_ahead_of_its_due_time_raises_no_alarm_and_a_late_one_does(self) -> None:
        ahead = (NOW + timedelta(hours=1)).isoformat()
        self.assertEqual([], self.alarms(self.lane_pr(ahead)))
        named: dict[str, Any] = {"pr": 0, "state": "running", "project": "rerail", "lane": "w10c-16"}
        self.assertEqual([7], self.alarms(self.lane_pr(ahead, **named)), "another job of the lane, not this PR's")
        self.assertEqual([7], self.alarms(self.lane_pr(ahead, pr=8)), "another PR's job")
        self.assertEqual([7], self.alarms(self.lane_pr(ahead, state="ended", ended=NOW.isoformat())))
        self.assertEqual([7], self.alarms(self.lane_pr((NOW - timedelta(minutes=30)).isoformat())))

    def test_two_records_of_one_pr_that_disagree_keep_the_alarm(self) -> None:
        late = (NOW - timedelta(hours=3)).isoformat()
        pr = self.lane_pr(late, blocked_on={"kind": "owner", "why": "his look first"})
        first = json.loads((self.tmp / "jobs/a.json").read_text())
        (self.tmp / "jobs/b.json").write_text(json.dumps(first | {"id": "b"}))
        self.assertEqual([], self.alarms(pr))
        (self.tmp / "jobs/b.json").write_text(json.dumps(first | {"id": "b", "blocked_on": {}}))
        self.assertEqual([7], self.alarms(pr))

    def test_a_late_job_with_a_blocked_reason_raises_no_alarm_and_adds_no_line(self) -> None:
        pr = self.lane_pr((NOW - timedelta(hours=3)).isoformat(), blocked_on={"kind": "owner", "why": "his look first"})
        self.assertEqual([], self.alarms(pr))
        self.assertEqual([], U.sweep(NOW, 8, Gh(done([pr]))))
        self.assertEqual([], list(events.read(NOW.date(), kinds=("notice",))))

    def test_the_alarm_comes_back_once_the_blocked_reason_is_cleared(self) -> None:
        late = (NOW - timedelta(hours=3)).isoformat()
        self.assertEqual([], self.alarms(self.lane_pr(late, blocked_on={"kind": "review", "why": "his look first"})))
        with mock.patch.object(job_record, "here", return_value=("agent/claude/t7", "t7")):
            self.lane_pr(late, blocked_on={"kind": "review", "why": "his look first"}, branch="agent/claude/t7")
            job_record.block("", "review")
        self.assertEqual([7], self.alarms(listed(7, 6, PASSED)))
        self.assertEqual([7], self.alarms(self.lane_pr(late, blocked_on={"kind": "review"})), "a kind with no reason")

    def test_a_draft_with_no_record_or_a_due_time_nobody_can_read_still_alarms(self) -> None:
        self.assertEqual([7], self.alarms(self.lane_pr(None)))
        self.assertEqual([7], self.alarms(self.lane_pr("soonish")))
        self.assertEqual([7], self.alarms(self.lane_pr(None, body="")))

    def test_a_pr_with_the_hold_label_is_not_listed_and_raises_no_alarm(self) -> None:
        gh = mock.Mock(return_value=done([listed(7, 6, PASSED) | {"labels": [{"name": "rerail"}, {"name": "hold"}]}]))
        self.assertEqual([], U.sweep(NOW, 8, gh))
        self.assertIn("labels", gh.call_args.args[0][-1].split(","), "gh is asked for the labels")
        self.assertEqual([], list(events.read(NOW.date(), kinds=("notice",))))

    def test_a_draft_without_the_hold_label_still_alarms(self) -> None:
        draft = listed(7, 6, PASSED) | {"isDraft": True}
        self.assertEqual([7], self.alarms(draft | {"labels": []}))
        self.assertEqual([7], self.alarms(draft | {"labels": [{"name": "on hold"}]}))

    def test_missing_or_odd_labels_keep_the_alarm(self) -> None:
        self.assertEqual([7], self.alarms(listed(7, 6, PASSED)))
        odd_labels: list[Any] = [None, "hold", 5, {"name": "hold"}, ["hold"], [None], [{}], [{"name": ["hold"]}]]
        for odd in odd_labels:
            with self.subTest(labels=odd):
                self.assertEqual([7], self.alarms(listed(7, 6, PASSED) | {"labels": odd}))

    def test_an_error_while_reading_the_records_keeps_the_alarm(self) -> None:
        pr = self.lane_pr((NOW + timedelta(hours=1)).isoformat())
        with mock.patch.object(job_record, "read_all", side_effect=OSError("gone")):
            self.assertEqual([7], self.alarms(pr))

    def test_a_full_page_writes_no_open_list(self) -> None:
        full = [listed(n, 0.5, PASSED) for n in range(1, U.LIST_LIMIT + 1)]
        U.sweep(NOW, 8, Gh(done(full)))
        self.assertIsNone(P.open_numbers())

    def test_the_sweep_prints_raises_one_alarm_per_pr_and_writes_the_open_list(self) -> None:
        gh = Gh(done([listed(2025, 6, PASSED)]))
        lines, again = U.sweep(NOW, 8, gh), U.sweep(NOW, 8, gh)
        self.assertTrue(lines[0].startswith("Unlanded PRs"))
        self.assertIn("make land PR=2025", lines[1])
        self.assertEqual(lines, again)
        notices = [e for e in events.read(NOW.date(), kinds=("notice",)) if e.get("trigger") == "pr-unlanded"]
        self.assertEqual(["pr-unlanded:2025"], [e["key"] for e in notices])
        self.assertEqual((NOW, frozenset({2025})), P.open_numbers())

    def test_a_dry_run_lists_but_writes_no_open_list_and_raises_no_alarm(self) -> None:
        cancelled = [{"__typename": "CheckRun", "status": "COMPLETED", "conclusion": "CANCELLED"}]
        gh = Gh(done([listed(2025, 6, PASSED), listed(2026, 6, cancelled)]))
        lines = U.sweep(NOW, 8, gh, dry_run=True)
        self.assertEqual(2, len(lines), "the cancelled PR is not listed as unlanded")
        self.assertIn("make land PR=2025", lines[1])
        self.assertIsNone(P.open_numbers())
        self.assertEqual([], list(events.read(NOW.date(), kinds=("notice",))))

    def test_a_failed_pr_list_is_one_line_and_writes_no_open_list(self) -> None:
        self.assertIn("not read", U.sweep(NOW, 8, Gh(done("", code=1)))[0])
        self.assertIsNone(P.open_numbers())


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
        for code, holds in ((0, False), (6, False), (1, True)):
            with self.subTest(code=code):
                (self.land / "2025.result").write_text(json.dumps({"code": code, "at": NOW.timestamp()}))
                self.assertEqual(holds, self.holds(NOW - timedelta(minutes=30)))

    def test_pr_unlanded_is_an_alarm_sessions_are_shown(self) -> None:
        self.assertIn("pr-unlanded", owner_notify.ALARMS)


if __name__ == "__main__":
    unittest.main()
