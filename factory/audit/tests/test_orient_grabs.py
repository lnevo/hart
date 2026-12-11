from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo", "factory/agent")
import orient_grabs as g  # noqa: E402

NOW = datetime(2026, 12, 11, 3, 0).astimezone()
QUEUE = """# Dispatch launch queue
Holder: hart-70 (Dispatch)
Running: ML-L1 (#2160), PMR-L4 (#2164)

Edit queue:
GIVEN: ML-L2
3. ML-L3 (after ML-L2)
5. UC-L5
"""


class DeskTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "desk-queue.md"

    def write(self, text: str, age: timedelta) -> None:
        self.path.write_text(text, encoding="utf-8")
        at = (NOW - age).timestamp()
        os.utime(self.path, (at, at))

    def test_a_missing_file_means_no_desk(self) -> None:
        self.assertEqual([g.DESK_NONE], g.desk_lines(self.path, NOW))
        self.assertEqual("Desk: none (first-come on make capacity)", g.DESK_NONE)

    def test_a_queue_older_than_90_minutes_means_no_desk(self) -> None:
        self.write(QUEUE, timedelta(minutes=91))
        self.assertEqual([g.DESK_NONE], g.desk_lines(self.path, NOW))

    def test_a_fresh_queue_prints_the_holder_and_the_first_lines(self) -> None:
        self.write(QUEUE, timedelta(minutes=5))
        out = g.desk_lines(self.path, NOW)
        self.assertEqual(
            f"Desk: hart-70 (Dispatch), queue of {NOW - timedelta(minutes=5):%H:%M} (leads ask", out[0][:51]
        )
        self.assertEqual("  Running: ML-L1 (#2160), PMR-L4 (#2164)", out[1])
        self.assertEqual(f"  and 1 more: {self.path}", out[-1])
        self.assertEqual(1 + g.DESK_LINES + 1, len(out))

    def test_no_holder_line_names_dispatch_and_long_lines_are_cut(self) -> None:
        self.write("# q\n" + "x" * 300 + "\n", timedelta(minutes=1))
        out = g.desk_lines(self.path, NOW)
        self.assertTrue(out[0].startswith("Desk: Dispatch, queue of"))
        self.assertEqual(2 + g.DESK_WIDTH, len(out[1]))
        self.assertTrue(out[1].endswith("..."))

    def test_an_empty_or_binary_queue_means_no_desk_and_a_future_time_counts_as_fresh(self) -> None:
        self.write("# only a heading\n\n```\n<!-- a note -->\n", timedelta(minutes=1))
        self.assertEqual([g.DESK_NONE], g.desk_lines(self.path, NOW))
        self.path.write_bytes(b"\xff\xfe queue line\n")
        at = (NOW + timedelta(minutes=10)).timestamp()
        os.utime(self.path, (at, at))
        self.assertEqual(2, len(g.desk_lines(self.path, NOW)))

    def test_the_default_path_is_the_desks_cache_file(self) -> None:
        with mock.patch.dict(os.environ, {g.DESK_ENV: ""}):
            self.assertEqual(Path.home() / ".cache/hart/desk-queue.md", g.desk_path())


def ev(kind: str, minute: int, **fields: object) -> dict:
    return {"kind": kind, "at": (NOW - timedelta(minutes=60 - minute)).isoformat(), **fields}


class GrabsTest(unittest.TestCase):
    def test_main_red_follows_the_latest_land_or_notice(self) -> None:
        red = ev("land", 10, pr=5, exit=g.MAIN_RED_EXIT)
        self.assertIn("land of #5", g.main_red([red]))
        self.assertEqual("", g.main_red([red, ev("land", 20, pr=6, exit=0)]))
        self.assertIn(
            "failed", g.main_red([ev("land", 5, exit=0), ev("notice", 30, trigger="main-red", text="failed")])
        )
        self.assertEqual("", g.main_red([ev("land", 40, exit=1)]))

    def test_a_fixes_main_red_pr_takes_main_red_off_the_list(self) -> None:
        self.assertTrue(g.fixing([{"body": "Lane x\nFixes main red: https://github.com/o/r/actions/runs/1\n"}]))
        self.assertFalse(g.fixing([{"body": "no such line"}, {}]))

    def test_unlanded_lists_open_prs_with_an_alarm_and_no_live_owner(self) -> None:
        evs = [ev("notice", 1, trigger="pr-unlanded", key=f"pr-unlanded:{n}") for n in (7, 8, 9, 7)]
        evs.append(ev("notice", 2, trigger="pr-unlanded", key="pr-unlanded:x"))
        prs = [{"number": 7, "headRefName": "agent/claude/a"}, {"number": 8, "headRefName": "agent/claude/b"}]
        out = g.unlanded(evs, prs, NOW, gone=lambda o, at: "owner process 4 gone", is_landing=lambda n: n == 8)
        self.assertEqual(["  PR #7 agent/claude/a: owner process 4 gone: make land PR=7, or hand it off"], out)
        self.assertEqual([], g.unlanded(evs, prs, NOW, gone=lambda o, at: "", is_landing=lambda n: False))

    def test_kept_worktrees_leave_out_live_work(self) -> None:
        entries = [
            {"action": "kept", "path": "/r/.claude/worktrees/old/", "reason": "stopped-rebase"},
            {"action": "kept", "path": "/r/.claude/worktrees/busy", "reason": "open-pr"},
            {"action": "waiting", "path": "/r/.claude/worktrees/w", "reason": "idle"},
            "junk",
        ]
        self.assertEqual(
            ["  worktree old kept by the sweep (stopped-rebase): look, then make wt-rm WT=old"],
            g.kept_worktrees(entries),
        )

    def test_grab_lines_collect_every_kind_or_say_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / f"{NOW.date().isoformat()}.jsonl").write_text(
                '{"kind": "land", "at": "%s", "pr": 3, "exit": %d}\n' % (NOW.isoformat(), g.MAIN_RED_EXIT)
            )
            with (
                mock.patch.object(g, "drop_lines", return_value=["Report cards: x fell"]),
                mock.patch.object(g.owner_notify, "read_report", return_value=[]),
            ):
                out = g.grab_lines([], NOW, folder, green=lambda: False)
                self.assertTrue(out[0].startswith("Up for grabs (2; cross-project work nobody owns"))
                self.assertIn("  main is red (land of #3", out[1])
                self.assertEqual("  Report cards: x fell", out[2])
                self.assertEqual(2, len(g.grab_lines("not read", NOW, folder, green=lambda: False)))
                # why: a re-run or a merge outside make land turns main green with no land event
                self.assertEqual(2, len(g.grab_lines([], NOW, folder, green=lambda: True)))
            with (
                mock.patch.object(g, "drop_lines", return_value=[]),
                mock.patch.object(g.owner_notify, "read_report", return_value=[]),
            ):
                self.assertEqual(["Up for grabs: none"], g.grab_lines([], NOW, Path(tmp) / "none"))

    def test_main_green_reads_the_newest_finished_push_or_scheduled_run(self) -> None:
        run = {"status": "completed", "event": "push"}
        ok, bad = {**run, "conclusion": "success"}, {**run, "conclusion": "failure"}
        going = {"status": "in_progress", "event": "push", "conclusion": ""}
        pr_run = {"status": "completed", "event": "pull_request", "conclusion": "success"}
        self.assertTrue(g.main_green(lambda: [going, pr_run, ok, bad]))
        self.assertFalse(g.main_green(lambda: [bad, ok]))
        self.assertFalse(g.main_green(lambda: []))

        def gh_fails() -> list:
            raise RuntimeError("gh run list: 1")

        self.assertFalse(g.main_green(gh_fails))

    def test_an_unlanded_notice_older_than_two_days_still_lists_the_pr(self) -> None:
        old = NOW - timedelta(days=3)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / f"{old.date().isoformat()}.jsonl").write_text(
                '{"kind": "notice", "at": "%s", "trigger": "pr-unlanded", "key": "pr-unlanded:7"}\n' % old.isoformat()
            )
            with (
                mock.patch.object(g, "drop_lines", return_value=[]),
                mock.patch.object(g.owner_notify, "read_report", return_value=[]),
                mock.patch.object(g.pr_owner, "landing", return_value=False),
                mock.patch.object(g.pr_owner, "read", return_value=None),
            ):
                out = g.grab_lines([{"number": 7, "headRefName": "agent/claude/a"}], NOW, folder)
        self.assertIn("  PR #7 agent/claude/a: no owner recorded: make land PR=7, or hand it off", out)

    def test_grab_lines_stay_local_and_quick(self) -> None:
        start = time.monotonic()
        with mock.patch.object(g.pr_owner, "run_cmd", side_effect=AssertionError("no command")):
            g.grab_lines([], NOW, Path("/nonexistent"))
        self.assertLess(time.monotonic() - start, 5)


if __name__ == "__main__":
    unittest.main()
