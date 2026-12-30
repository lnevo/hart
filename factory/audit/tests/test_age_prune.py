"""factory/agent/age_prune.py: what is over 30 days old goes; saved work, fresh files, links and other names stay."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import age_prune  # noqa: E402

DAY = 86400
NOW = 1_800_000_000.0  # 2027-01-15
OLD = NOW - 31 * DAY
EDGE = NOW - 30 * DAY
COUNTS = [
    "old land logs",
    "old reconcile logs",
    "old orient logs",
    "old context readings",
    "old context trends",
]
LATER = ["old loose notes: moved 0 over 30 days old", "old codex jobs: deleted 0 over 30 days old"]
SID = "aaaa1111-bbbb-2222-cccc-333333333333"


class AgePrune(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.main, self.cache = self.base / "main", self.base / "cache"
        self.archive = self.main / age_prune.ARCHIVE
        self.archive.mkdir(parents=True)
        for name in ("land", "housekeeping", "logs", "statusline", "context-monitor", "codex-jobs"):
            (self.cache / name).mkdir(parents=True)
        self.write(
            self.cache / age_prune.FEED, NOW, '{"series": [{"id": "land-total", "points": [["2026-12-01", 5]]}]}'
        )
        self.trees: list[SimpleNamespace] = []
        self.live: dict[str, int] | None = {}
        for name, fake in (
            ("worktrees", lambda cwd=None: [SimpleNamespace(path=str(self.main), branch="main"), *self.trees]),
            ("running_sessions", lambda strict=False: self.live),
        ):
            patch = mock.patch.object(age_prune, name, fake, create=True)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, path: Path, at: float, text: str = "x") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (at, at))
        return path

    def day(self, name: str, at: float = OLD, note: str = "note.md") -> Path:
        self.write(self.archive / name / note, at)
        os.utime(self.archive / name, (at, at))
        return self.archive / name

    def pair(self, number: int, log: float = OLD, result: float = OLD) -> None:
        self.write(self.cache / f"land/{number}.log", log)
        self.write(self.cache / f"land/{number}.result", result)

    def prune(self, dry_run: bool = False) -> tuple[bool, list[str]]:
        return age_prune.prune(self.main, self.cache, NOW, dry_run)

    def left(self) -> set[str]:
        return {str(p.relative_to(self.base)) for p in self.base.rglob("*") if p.is_symlink() or not p.is_dir()}

    def gone(self) -> set[str]:
        before = self.left()
        ok, lines = self.prune()
        self.assertTrue(ok, lines)
        return before - self.left()

    def test_a_dry_run_lists_what_goes_and_the_run_deletes_that_with_a_line_each(self) -> None:
        self.pair(7)
        self.write(self.cache / "housekeeping/reconcile-land-7.log", OLD)
        self.write(self.cache / "logs/orient-agent-a1.log", OLD)
        for folder in ("statusline", "context-monitor"):
            self.write(self.cache / folder / f"{SID}.json", OLD)
        before = self.left()
        ok, lines = self.prune(dry_run=True)
        self.assertTrue(ok)
        self.assertEqual(self.left(), before)
        self.assertEqual(
            [line.removeprefix("would delete ") for line in lines if line.startswith("would delete ")],
            [
                "land/7.result 7.log",
                "housekeeping/reconcile-land-7.log",
                "logs/orient-agent-a1.log",
                f"statusline/{SID}.json",
                f"context-monitor/{SID}.json",
            ],
        )
        self.assertEqual(self.prune(), (True, [f"{name}: deleted 1 over 30 days old" for name in COUNTS] + LATER))
        self.assertEqual(self.left(), {f"cache/{age_prune.FEED}"})

    def test_an_old_day_folder_in_the_archive_is_kept_for_good(self) -> None:
        folder = self.day("2026-10-17", at=NOW - 90 * DAY)
        for dry in (True, False):
            ok, lines = self.prune(dry_run=dry)
            self.assertTrue(ok, lines)
            self.assertEqual([line for line in lines if "2026-10-17" in line], [])
        self.assertTrue((folder / "note.md").is_file())

    def test_the_land_folder_loses_only_whole_old_pairs(self) -> None:
        self.pair(1)
        self.pair(2, log=EDGE)
        self.pair(3, result=NOW)
        self.write(self.cache / "land/1.armed", OLD)
        for name in ("fix_forward.json", "4.armed", "4.log", "5.result", "x.log", "x.result", "6.log.bak"):
            self.write(self.cache / "land" / name, OLD)
        self.assertEqual(self.gone(), {"cache/land/1.armed", "cache/land/1.log", "cache/land/1.result"})

    def test_the_log_folders_lose_only_the_two_names(self) -> None:
        for name in ("housekeeping/housekeeping.log", "housekeeping/sweep.json", "logs/orient-main.log"):
            self.write(self.cache / name, OLD)
        self.write(self.cache / "logs/orient-agent-new.log", EDGE)
        self.write(self.cache / "logs/reconcile-land-1.log", OLD)
        self.assertEqual(self.gone(), set())

    def test_the_session_folders_lose_only_old_files_named_by_a_session_id(self) -> None:
        for folder in ("statusline", "context-monitor"):
            for name in ("plan-usage.json", "claude-weekly.json", f"{SID}.json.tmp", f"x{SID}.json", "aaaa1111.json"):
                self.write(self.cache / folder / name, OLD)
            self.write(self.cache / folder / f"{SID}.json", OLD)
            self.write(self.cache / folder / f"b{SID[1:]}.json", EDGE)
        self.assertEqual(self.gone(), {f"cache/statusline/{SID}.json", f"cache/context-monitor/{SID}.json"})

    def test_land_logs_wait_for_a_feed_that_has_read_them(self) -> None:
        self.pair(1)
        feed = self.cache / age_prune.FEED
        os.utime(feed, (OLD, OLD))
        self.assertEqual(self.gone(), set())
        feed.unlink()
        self.assertEqual(self.gone(), set())
        self.assertTrue(self.prune()[1][0].startswith("old land logs: left alone: no build-times feed"))

    def test_a_fresh_feed_that_holds_no_series_keeps_the_land_logs(self) -> None:
        self.pair(1)
        for text in ("", "{broken", "[]", "{}", '{"series": []}', '{"series": "x"}'):
            with self.subTest(text=text):
                self.write(self.cache / age_prune.FEED, NOW, text)
                self.assertEqual(self.gone(), set())
        (self.cache / age_prune.FEED).write_bytes(b"\xff")
        self.assertEqual(self.gone(), set())

    def test_a_pair_written_or_gone_after_the_look_is_skipped(self) -> None:
        for number in (1, 2, 3):
            self.pair(number)
        land = self.cache / "land"
        items = age_prune.land_pairs(self.cache, EDGE)
        _, delete = next(items)
        self.write(land / "1.log", NOW)
        self.assertFalse(delete())
        _, delete = next(items)
        (land / "2.log").unlink()
        self.assertTrue(delete())
        _, delete = next(items)
        real = os.unlink

        def retry(name: str, **kw: int) -> None:
            real(name, **kw)
            self.write(land / "3.log", NOW)

        with mock.patch.object(age_prune.os, "unlink", retry):
            delete()
        items.close()
        self.assertEqual({p.name for p in land.iterdir()}, {"1.log", "1.result", "3.log"})

    def test_links_are_never_followed(self) -> None:
        away = self.base / "away"
        for name in ("7.log",):
            self.write(away / name, OLD)
        self.write(self.cache / "land/7.result", OLD)
        (self.cache / "land/7.log").symlink_to(away / "7.log")
        self.write(away / "reconcile-land-1.log", OLD)
        shutil.rmtree(self.cache / "housekeeping")
        (self.cache / "housekeeping").symlink_to(away)
        self.assertEqual(self.gone(), set())
        self.assertIn(
            "old reconcile logs: left alone: housekeeping is a link, lies elsewhere or is no folder", self.prune()[1]
        )
        (self.main / ".claude").rename(self.base / "claude")
        (self.main / ".claude").symlink_to(self.base / "claude")
        self.day("2026-11-02")
        self.assertEqual(self.gone(), set())

    def test_a_folder_swapped_for_a_link_does_not_redirect_the_delete(self) -> None:
        self.pair(1)
        items = age_prune.land_pairs(self.cache, EDGE)
        _, delete = next(items)
        (self.cache / "land").rename(self.cache / "was")
        for name in ("1.log", "1.result"):
            self.write(self.base / "away" / name, OLD)
        (self.cache / "land").symlink_to(self.base / "away")
        self.assertTrue(delete())
        items.close()
        self.assertEqual(len(list((self.base / "away").iterdir())), 2)

    def test_a_failure_in_one_leaves_the_others(self) -> None:
        self.pair(1)
        self.write(self.cache / "housekeeping/reconcile-land-7.log", OLD)
        real = os.unlink

        def refuse(name: str, **kw: int) -> None:
            if name.endswith(".result"):
                raise PermissionError("no")
            real(name, **kw)

        with mock.patch.object(age_prune.os, "unlink", refuse):
            ok, lines = self.prune()
        self.assertFalse(ok)
        self.assertEqual(
            lines[:3],
            [
                "old land logs: kept land/1.result 1.log: no",
                "old land logs: deleted 0 over 30 days old",
                "old reconcile logs: deleted 1 over 30 days old",
            ],
        )
        with mock.patch.object(age_prune.os, "listdir", side_effect=OSError("bad disk")):
            ok, lines = self.prune()
        self.assertFalse(ok)
        self.assertEqual(lines, [f"{name}: stopped: bad disk" for name in COUNTS] + LATER)

    def test_a_bad_time_stops_only_its_own_prune(self) -> None:
        for error in (OverflowError("bad time"), ValueError("bad time")):
            self.pair(1)
            with self.subTest(error=error), mock.patch.object(age_prune.time, "localtime", side_effect=error):
                ok, lines = self.prune()
                self.assertFalse(ok)
                self.assertEqual(lines[0], "old land logs: deleted 1 over 30 days old")
                self.assertIn("old loose notes: stopped: bad time", lines)
        self.pair(1)
        with mock.patch.object(age_prune, "drop_files", side_effect=OverflowError("bad time")):
            self.assertEqual(self.prune()[1][0], "old land logs: kept land/1.result 1.log: bad time")

    def test_a_missing_folder_is_no_failure(self) -> None:
        ok, lines = age_prune.prune(self.base / "none", self.base / "none", NOW, False)
        self.assertTrue(ok)
        self.assertEqual(len(lines), len(COUNTS) + 2)

    def note(self, name: str, at: float = OLD, text: str = "x") -> Path:
        return self.write(self.main / ".claude/progress" / name, at, text)

    def kept(self, name: str, at: float = OLD) -> Path:
        job = self.cache / "codex-jobs" / name
        self.write(job / "src/a.py", at)
        self.write(job / "b.txt", at)
        for part in (job, job / "src"):
            os.utime(part, (at, at))
        return job

    def test_a_note_a_worktree_or_a_running_session_uses_stays_and_so_does_one_nobody_can_tell_about(self) -> None:
        for name in ("lane-wt-one.md", "same.md", "sess-name.md", "plain.md"):
            self.note(name)
        self.trees = [SimpleNamespace(path=str(self.base / "wt-one"), branch="agent/x/wt-two")]
        self.write(self.base / "wt-one/.claude/progress/same.md", NOW)
        self.live = {"sess-name": 7}
        ok, lines = self.prune()
        self.assertTrue(ok, lines)
        self.assertEqual(
            sorted(p.name for p in (self.main / ".claude/progress").iterdir() if p.is_file()),
            sorted(["lane-wt-one.md", "same.md", "sess-name.md"]),
        )
        self.note("lost.md")
        for self.live in (None, {}):
            if self.live is None:
                ok, lines = self.prune()
            else:
                with mock.patch.object(age_prune, "worktrees", side_effect=age_prune.GitCommandError("no git")):
                    ok, lines = self.prune()
            self.assertIn("lost.md", [p.name for p in (self.main / ".claude/progress").iterdir()])
            self.assertTrue(any(line.startswith("old loose notes: left alone: ") for line in lines), lines)

    def test_the_same_note_name_twice_overwrites_nothing(self) -> None:
        today = self.archive / time.strftime("%Y-%m-%d", time.localtime(NOW))
        self.write(today / "n.md", OLD, "first")
        for text in ("second", "third"):
            self.note("n.md", text=text)
            self.assertTrue(self.prune()[0])
        self.assertEqual(sorted(p.read_text() for p in today.iterdir()), ["first", "second", "third"])

    def test_a_codex_job_goes_whole_at_31_days_and_stays_at_29(self) -> None:
        self.kept("old")
        self.kept("edge", NOW - 29 * DAY)
        self.write(self.cache / "codex-jobs/loose.txt", OLD)
        ok, lines = self.prune()
        self.assertTrue(ok, lines)
        self.assertEqual(sorted(p.name for p in (self.cache / "codex-jobs").iterdir()), ["edge", "loose.txt"])
        self.assertIn("old codex jobs: deleted 1 over 30 days old", lines)

    def test_a_git_in_any_case_keeps_the_job_and_a_folder_named_git_is_no_job(self) -> None:
        self.kept("file-job")
        self.write(self.cache / "codex-jobs/file-job/.GIT", OLD)
        self.kept("dir-job")
        self.write(self.cache / "codex-jobs/dir-job/.Git/HEAD", OLD)
        self.write(self.cache / "codex-jobs/.GIT/x.txt", OLD)
        for part in self.cache.rglob("*"):
            os.utime(part, (OLD, OLD))
        self.assertEqual(list(age_prune.codex_jobs(self.cache, EDGE)), [])
        self.assertEqual(self.gone(), set())


if __name__ == "__main__":
    unittest.main()
