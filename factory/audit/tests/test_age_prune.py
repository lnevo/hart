"""factory/agent/age_prune.py: what is over 30 days old goes; saved work, fresh files, links and other names stay."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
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
    "old progress notes",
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
        self.day("2026-12-01")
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
                ".claude/progress/archive/2026-12-01",
                "land/7.result 7.log",
                "housekeeping/reconcile-land-7.log",
                "logs/orient-agent-a1.log",
                f"statusline/{SID}.json",
                f"context-monitor/{SID}.json",
            ],
        )
        self.assertEqual(self.prune(), (True, [f"{name}: deleted 1 over 30 days old" for name in COUNTS] + LATER))
        self.assertEqual(self.left(), {f"cache/{age_prune.FEED}"})
        self.assertFalse((self.archive / "2026-12-01").exists())

    def test_the_archive_loses_only_old_dated_folders(self) -> None:
        for name in ("rescue-x-20260101-010101.patch", "2026-01-01", "note.md"):
            self.write(self.archive / name, OLD)
        self.day("2026-11-02", at=EDGE)
        self.day("2027-01-10")  # why: the name is fresh though the files' times are not
        self.day("2026-11-03-more")
        self.day("notes")
        os.utime(self.write(self.archive / "2026-11-04/deep/new.md", NOW).parents[1], (OLD, OLD))
        self.day("2026-11-05")
        self.assertEqual(self.gone(), {f"main/{age_prune.ARCHIVE}/2026-11-05/note.md"})

    def test_a_dated_folder_goes_only_when_every_file_in_it_is_a_note_or_a_log(self) -> None:
        for n, name in enumerate(("a.patch", "deep/b.tar.gz", "deep/er/rescue-c.patch", "noext", "d.md.bak"), 10):
            self.day(f"2026-10-{n}")
            self.day(f"2026-10-{n}", note=name)
            for part in (self.archive / f"2026-10-{n}").rglob("*"):
                os.utime(part, (OLD, OLD))
        self.day("2026-10-20")
        (self.archive / "2026-10-20/linked").symlink_to(self.base)
        os.utime(self.archive / "2026-10-20/linked", (OLD, OLD), follow_symlinks=False)
        os.utime(self.archive / "2026-10-20", (OLD, OLD))
        for name in ("a.md", "B.MD", "c.Log", "d.txt", "deep/e.JSON"):
            self.day("2026-10-21", note=name)
        os.utime(self.archive / "2026-10-21/deep", (OLD, OLD))
        os.utime(self.archive / "2026-10-21", (OLD, OLD))
        gone = self.gone()
        self.assertEqual({path.split("/")[4] for path in gone}, {"2026-10-21"})
        self.assertEqual(len(gone), 5)

    def test_the_land_folder_loses_only_whole_old_pairs(self) -> None:
        self.pair(1)
        self.pair(2, log=EDGE)
        self.pair(3, result=NOW)
        for name in ("fix_forward.json", "4.log", "5.result", "x.log", "x.result", "6.log.bak"):
            self.write(self.cache / "land" / name, OLD)
        self.assertEqual(self.gone(), {"cache/land/1.log", "cache/land/1.result"})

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
        self.assertTrue(self.prune()[1][1].startswith("old land logs: left alone: no build-times feed"))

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
        for name in ("2026-11-01/note.md", "7.log"):
            self.write(away / name, OLD)
        self.write(self.cache / "land/7.result", OLD)
        (self.cache / "land/7.log").symlink_to(away / "7.log")
        (self.archive / "2026-11-01").symlink_to(away / "2026-11-01")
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
        self.day("2026-11-01")
        self.day("2026-11-02")
        self.pair(1)
        real = shutil.rmtree

        def refuse(path: Path) -> None:
            if path.name == "2026-11-01":
                raise PermissionError("no")
            real(path)

        with mock.patch.object(age_prune.shutil, "rmtree", refuse):
            ok, lines = self.prune()
        self.assertFalse(ok)
        self.assertEqual(
            lines[:3],
            [
                f"old progress notes: kept {age_prune.ARCHIVE}/2026-11-01: no",
                "old progress notes: deleted 1 over 30 days old",
                "old land logs: deleted 1 over 30 days old",
            ],
        )
        with mock.patch.object(age_prune.os, "listdir", side_effect=OSError("bad disk")):
            ok, lines = self.prune()
        self.assertFalse(ok)
        self.assertEqual(lines[1:], [f"{name}: stopped: bad disk" for name in COUNTS[1:]] + LATER)

    def test_a_bad_time_stops_only_its_own_prune(self) -> None:
        for error in (OverflowError("bad time"), ValueError("bad time")):
            self.pair(1)
            with self.subTest(error=error), mock.patch.object(age_prune.time, "localtime", side_effect=error):
                ok, lines = self.prune()
                self.assertFalse(ok)
                self.assertEqual(
                    lines[:2], ["old progress notes: stopped: bad time", "old land logs: deleted 1 over 30 days old"]
                )
        self.day("2026-11-01")
        with mock.patch.object(age_prune, "drop_folder", side_effect=OverflowError("bad time")):
            self.assertEqual(self.prune()[1][0], f"old progress notes: kept {age_prune.ARCHIVE}/2026-11-01: bad time")

    def test_a_missing_folder_is_no_failure(self) -> None:
        ok, lines = age_prune.prune(self.base / "none", self.base / "none", NOW, False)
        self.assertTrue(ok)
        self.assertEqual(len(lines), len(COUNTS) + 2)


if __name__ == "__main__":
    unittest.main()
