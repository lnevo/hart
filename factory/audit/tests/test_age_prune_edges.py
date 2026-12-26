"""factory/agent/age_prune.py: a feed that cannot be read keeps the land pairs; saved work survives every prune."""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import age_prune  # noqa: E402
import session_registry  # noqa: E402
import test_age_prune as T  # noqa: E402

DEEP = '{"series": ' + "[" * 100_000 + "]" * 100_000 + "}"


class Edges(unittest.TestCase):
    base: Path
    cache: Path

    def setUp(self) -> None:
        T.AgePrune.setUp(self)  # type: ignore[arg-type]

    write = T.AgePrune.write
    day = T.AgePrune.day
    pair = T.AgePrune.pair
    prune = T.AgePrune.prune
    left = T.AgePrune.left
    gone = T.AgePrune.gone

    def test_has_series_wants_a_finite_number_where_the_feed_puts_the_timing(self) -> None:
        feed = self.cache / age_prune.FEED
        one = '{"series": [{"id": "a", "points": [["2026-12-01T00:00:00Z", %s, "full"]]}]}'
        texts = {
            one % "5.5": True,
            one % "7": True,
            '{"series": [{"id": "a", "points": []}, {"id": "b", "points": [["t", 2]]}]}': True,
            one % "1e999": False,
            one % "null": False,
            one % "true": False,
            one % '"5"': False,
            one % "NaN": False,
            one % "-Infinity": False,
            '{"series": [{"id": "a", "points": [["t"]]}]}': False,
            '{"series": [{"id": "a"}]}': False,
            '{"series": [1.5]}': False,
        }
        for text, want in texts.items():
            self.write(feed, T.NOW, text)
            self.assertEqual(age_prune.has_series(feed), want, text)

    def test_a_feed_with_nan_beside_a_finite_point_allows_no_pruning(self) -> None:
        feed = self.cache / age_prune.FEED
        self.write(feed, T.NOW, '{"series": [{"id": "a", "points": [["t", NaN], ["t", 2]]}]}')
        self.assertFalse(age_prune.has_series(feed))

    def test_a_feed_too_deep_to_parse_is_a_failed_read_and_the_other_prunes_go_on(self) -> None:
        self.write(self.cache / age_prune.FEED, T.NOW, DEEP)
        self.pair(1)
        self.write(self.cache / "housekeeping/reconcile-land-7.log", T.OLD)
        with mock.patch.object(age_prune.json, "loads", side_effect=RecursionError):
            ok, lines = self.prune()
        self.assertTrue(ok, lines)
        self.assertIn(
            "old land logs: left alone: no build-times feed built in the last 30 days holds their times", lines
        )
        self.assertTrue((self.cache / "land/1.log").exists())
        self.assertFalse((self.cache / "housekeeping/reconcile-land-7.log").exists())

    def test_rescue_patches_fix_forward_and_held_worktrees_survive_every_prune(self) -> None:
        saved = [
            self.day("2026-10-20", note="rescue-abc.patch") / "rescue-abc.patch",
            self.write(self.cache / "land/fix_forward.json", T.OLD),
            self.write(self.cache / "held-worktrees", T.OLD),
            self.write(self.cache / "held-worktrees.d/one", T.OLD),
        ]
        os.utime(self.archive / "2026-10-20", (T.OLD, T.OLD))
        self.pair(1)
        for dry in (True, False):
            ok, lines = self.prune(dry)
            self.assertTrue(ok, lines)
        self.assertEqual([p for p in saved if not p.exists()], [])
        self.assertFalse((self.cache / "land/1.log").exists())

    def note(self, name: str, at: float = T.OLD, text: str = "x") -> Path:
        return self.write(self.main / ".claude/progress" / name, at, text)

    def kept(self, name: str, at: float = T.OLD) -> Path:
        job = self.cache / "codex-jobs" / name
        self.write(job / "src/a.py", at)
        self.write(job / "b.txt", at)
        for part in (job, job / "src"):
            os.utime(part, (at, at))
        return job

    def test_a_note_goes_to_the_dated_archive_at_31_days_and_stays_at_29(self) -> None:
        old, edge = self.note("old.md", text="old"), self.note("edge.md", T.NOW - 29 * T.DAY)
        self.note("fresh.md", T.NOW)
        ok, lines = self.prune()
        self.assertTrue(ok, lines)
        today = self.archive / time.strftime("%Y-%m-%d", time.localtime(T.NOW))
        self.assertEqual(((today / "old.md").read_text(), (today / "old.md").stat().st_mtime), ("old", T.OLD))
        self.assertEqual((old.exists(), edge.exists()), (False, True))
        self.assertEqual(sorted(p.name for p in old.parent.iterdir() if p.is_file()), ["edge.md", "fresh.md"])
        self.assertIn("old loose notes: moved 1 over 30 days old", lines)

    def test_a_note_a_worktree_or_a_running_session_uses_stays_and_so_does_one_nobody_can_tell_about(self) -> None:
        for name in ("lane-wt-one.md", "same.md", "sess-name.md", "plain.md"):
            self.note(name)
        self.trees = [SimpleNamespace(path=str(self.base / "wt-one"), branch="agent/x/wt-two")]
        self.write(self.base / "wt-one/.claude/progress/same.md", T.NOW)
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

    def test_a_note_replaced_just_before_the_rename_has_its_text_in_the_archive(self) -> None:
        note, day, real = self.note("n.md", text="old"), self.archive / "day", os.rename

        def replace(src: Path, dst: Path) -> None:
            self.write(note, T.OLD, "new")
            real(src, dst)

        with mock.patch.object(age_prune.os, "rename", replace):
            self.assertTrue(age_prune.move_note(note, day, T.EDGE))
        self.assertEqual(((day / "n.md").read_text(), note.exists()), ("new", False))

    def test_a_short_name_keeps_a_note_that_holds_it_as_a_whole_word_and_a_longer_name_anywhere(self) -> None:
        names = ("abc-1.md", "a-xy.md", "xy.md", "abcd.md", "xyz.md", "plain.md", "my-longname-x.md")
        for name in names:
            self.note(name)
        self.trees = [SimpleNamespace(path=str(self.base / "abc"), branch="agent/x/longname")]
        self.live = {"xy": 3, "": 4}
        self.prune()
        left = sorted(p.name for p in (self.main / ".claude/progress").iterdir() if p.is_file())
        self.assertEqual(left, ["a-xy.md", "abc-1.md", "my-longname-x.md", "xy.md"])

    def test_a_name_matches_a_note_in_any_letter_case(self) -> None:
        self.assertTrue(age_prune.holds("Lane-WT-One.md", "wt-one"))
        self.assertTrue(age_prune.holds("a-xy.md", "XY"))
        self.assertFalse(age_prune.holds("a-xyz.md", "XY"))

    def test_a_branch_tail_alone_keeps_a_note(self) -> None:
        self.note("lane-wt-two.md")
        self.note("plain.md")
        self.trees = [SimpleNamespace(path=str(self.base / "wt-one"), branch="agent/x/wt-two")]
        self.prune()
        self.assertEqual(
            [p.name for p in (self.main / ".claude/progress").iterdir() if p.is_file()], ["lane-wt-two.md"]
        )

    def test_a_registry_entry_that_cannot_be_read_leaves_all_notes(self) -> None:
        reg = self.base / "sessions"
        self.write(reg / "1.json", T.NOW, json.dumps({"pid": os.getpid(), "name": "other"}))
        self.write(reg / "2.json", T.NOW, '{"pid": 7, "na')
        self.note("lost.md")
        with (
            mock.patch.dict(os.environ, {"HART_SESSIONS_DIR": str(reg)}),
            mock.patch.object(age_prune, "running_sessions", session_registry.running_sessions),
        ):
            ok, lines = self.prune()
        self.assertIn("old loose notes: left alone: cannot tell which sessions run", lines)
        self.assertTrue((self.main / ".claude/progress/lost.md").exists())

    def test_a_note_that_is_a_link_is_never_moved_and_neither_is_one_into_a_linked_folder(self) -> None:
        real = self.write(self.base / "elsewhere/real.md", T.OLD)
        link = self.main / ".claude/progress/link.md"
        link.symlink_to(real)
        os.utime(link, (T.OLD, T.OLD), follow_symlinks=False)
        self.assertEqual(list(age_prune.loose_notes(self.main, T.EDGE)), [])
        self.assertFalse(age_prune.move_note(link, self.archive / "day", T.EDGE))
        self.assertTrue(link.is_symlink() and real.exists())
        note = self.note("n.md")
        (self.base / "away").mkdir()
        (self.archive / "linked").symlink_to(self.base / "away")
        with self.assertRaises(OSError):
            age_prune.move_note(note, self.archive / "linked", T.EDGE)
        self.archive.rename(self.base / "arch")
        self.archive.symlink_to(self.base / "arch")
        with self.assertRaises(OSError):
            age_prune.move_note(note, self.archive / "day", T.EDGE)
        self.assertEqual((note.exists(), list((self.base / "away").iterdir())), (True, []))

    def test_a_note_a_session_claims_after_the_listing_and_before_the_move_is_kept(self) -> None:
        note = self.note("plain.md")
        _, move = next(age_prune.loose_notes(self.main, T.EDGE))
        self.live = {"plain": 7}
        self.assertFalse(move())
        self.assertTrue(note.exists())
        self.live = None
        with self.assertRaises(age_prune.LeftAlone):
            move()
        self.assertTrue(note.exists())

    def test_a_left_alone_in_the_middle_of_a_run_keeps_the_report_of_what_was_done(self) -> None:
        def items() -> age_prune.Items:
            yield "a", lambda: True
            yield "b", lambda: (_ for _ in ()).throw(OSError("bad"))
            raise age_prune.LeftAlone("no list")

        self.assertEqual(
            age_prune.run_job("kind", items(), False),
            (False, ["kind: kept b: bad", "kind: left alone after 1: no list"]),
        )
        self.assertEqual(age_prune.run_job("kind", iter(()), False)[1], ["kind: deleted 0 over 30 days old"])

    def test_a_note_made_fresh_after_the_listing_is_kept(self) -> None:
        note = self.note("n.md")
        _, move = next(age_prune.loose_notes(self.main, T.EDGE))
        os.utime(note, (T.NOW, T.NOW))
        self.assertFalse(move())
        self.assertTrue(note.exists())

    def test_the_same_note_name_twice_overwrites_nothing(self) -> None:
        today = self.archive / time.strftime("%Y-%m-%d", time.localtime(T.NOW))
        self.write(today / "n.md", T.OLD, "first")
        for text in ("second", "third"):
            self.note("n.md", text=text)
            self.assertTrue(self.prune()[0])
        self.assertEqual(sorted(p.read_text() for p in today.iterdir()), ["first", "second", "third"])

    def test_a_dry_run_changes_neither_notes_nor_codex_jobs(self) -> None:
        self.note("old.md")
        self.kept("job")
        before = self.left()
        ok, lines = self.prune(dry_run=True)
        self.assertTrue(ok, lines)
        self.assertEqual(self.left(), before)
        self.assertFalse((self.archive / time.strftime("%Y-%m-%d", time.localtime(T.NOW))).exists())
        self.assertIn("would move .claude/progress/old.md", lines)
        self.assertIn("would delete codex-jobs/job", lines)

    def test_a_failure_in_the_notes_leaves_the_other_prunes(self) -> None:
        self.note("old.md")
        self.pair(1)
        with mock.patch.object(age_prune.os, "rename", side_effect=PermissionError("no")):
            ok, lines = self.prune()
        self.assertFalse(ok)
        self.assertIn("old loose notes: kept .claude/progress/old.md: no", lines)
        self.assertIn("old land logs: deleted 1 over 30 days old", lines)
        self.assertTrue((self.main / ".claude/progress/old.md").exists())

    def test_a_codex_job_goes_whole_at_31_days_and_stays_at_29(self) -> None:
        self.kept("old")
        self.kept("edge", T.NOW - 29 * T.DAY)
        self.write(self.cache / "codex-jobs/loose.txt", T.OLD)
        ok, lines = self.prune()
        self.assertTrue(ok, lines)
        self.assertEqual(sorted(p.name for p in (self.cache / "codex-jobs").iterdir()), ["edge", "loose.txt"])
        self.assertIn("old codex jobs: deleted 1 over 30 days old", lines)

    def test_a_fresh_job_folder_alone_or_one_fresh_file_alone_keeps_the_codex_job(self) -> None:
        os.utime(self.kept("own"), (T.NOW, T.NOW))
        deep = self.kept("deep")
        self.write(deep / "src/deep/new.txt", T.NOW)
        for part in (deep, deep / "src", deep / "src/deep"):
            os.utime(part, (T.OLD, T.OLD))
        self.assertEqual(list(age_prune.codex_jobs(self.cache, T.EDGE)), [])
        self.assertEqual(self.gone(), set())

    def test_a_codex_jobs_folder_swapped_for_a_link_after_the_age_read_costs_no_other_job(self) -> None:
        self.kept("job")
        other = self.write(self.base / "other/job/b.txt", T.OLD)
        _, delete = next(age_prune.codex_jobs(self.cache, T.EDGE))
        real = age_prune.job_newest

        def swap(job: Path) -> float:
            age = real(job)
            (self.cache / "codex-jobs").rename(self.base / "away")
            (self.cache / "codex-jobs").symlink_to(self.base / "other")
            return age

        with mock.patch.object(age_prune, "job_newest", swap):
            self.assertTrue(delete())
        self.assertTrue(other.exists())

    def test_a_link_a_git_and_an_unreadable_part_keep_the_codex_job(self) -> None:
        for name in ("file-link", "dir-link", "git-file", "git-dir", "unreadable", "top-link"):
            self.kept(name)
        jobs = self.cache / "codex-jobs"
        for link, target in ((jobs / "file-link/l", jobs / "file-link/b.txt"), (jobs / "dir-link/d", self.base)):
            link.symlink_to(target)
        self.write(jobs / "git-file/.git", T.OLD)
        self.write(jobs / "git-dir/.git/HEAD", T.OLD)
        for job in jobs.iterdir():
            for part in (*job.rglob("*"), job):
                os.utime(part, (T.OLD, T.OLD), follow_symlinks=False)
        (jobs / "top-link").rename(self.base / "away")
        (jobs / "top-link").symlink_to(self.base / "away")
        real = os.scandir

        def refuse(path: str | Path = ".") -> object:
            if "unreadable" in str(path):
                raise PermissionError("no")
            return real(path)

        with mock.patch.object(age_prune.os, "scandir", refuse):
            self.assertEqual(self.gone(), set())
        self.assertTrue((self.base / "away/b.txt").exists())

    def test_a_job_that_gets_a_fresh_file_after_the_look_is_kept(self) -> None:
        job = self.kept("job")
        _, delete = next(age_prune.codex_jobs(self.cache, T.EDGE))
        self.write(job / "late.txt", T.NOW)
        self.assertFalse(delete())
        self.assertTrue(job.exists())

    def test_only_an_old_job_folder_is_listed(self) -> None:
        self.kept("old")
        self.kept("fresh", T.NOW)
        self.write(self.cache / "codex-jobs/loose.txt", T.OLD)
        self.assertEqual([label for label, _ in age_prune.codex_jobs(self.cache, T.EDGE)], ["codex-jobs/old"])

    def test_a_job_is_kept_when_codex_jobs_becomes_a_link_after_the_look(self) -> None:
        self.kept("job")
        _, delete = next(age_prune.codex_jobs(self.cache, T.EDGE))
        (self.cache / "codex-jobs").rename(self.base / "away")
        (self.cache / "codex-jobs").symlink_to(self.base / "away")
        with self.assertRaises(age_prune.LeftAlone):
            delete()
        self.assertTrue((self.base / "away/job/b.txt").exists())

    def test_a_part_that_is_not_readable_keeps_the_codex_job(self) -> None:
        self.kept("job")
        for blocked in ("b.txt", "src"):

            def access(path: str | Path, mode: int, blocked: str = blocked) -> bool:
                return Path(path).name != blocked

            with mock.patch.object(age_prune.os, "access", access):
                self.assertEqual(self.gone(), set())

    def test_a_git_in_any_case_keeps_the_job_and_a_folder_named_git_is_no_job(self) -> None:
        self.kept("file-job")
        self.write(self.cache / "codex-jobs/file-job/.GIT", T.OLD)
        self.kept("dir-job")
        self.write(self.cache / "codex-jobs/dir-job/.Git/HEAD", T.OLD)
        self.write(self.cache / "codex-jobs/.GIT/x.txt", T.OLD)
        for part in self.cache.rglob("*"):
            os.utime(part, (T.OLD, T.OLD))
        self.assertEqual(list(age_prune.codex_jobs(self.cache, T.EDGE)), [])
        self.assertEqual(self.gone(), set())

    def test_a_recursion_error_in_one_item_stops_neither_the_next_item_nor_the_next_kind(self) -> None:
        self.note("a.md")
        self.note("b.md")
        self.kept("a-job")
        self.kept("b-job")
        real_rename, real_rmtree = os.rename, age_prune.shutil.rmtree

        def rename(src: Path, dst: Path) -> None:
            if Path(src).name == "a.md":
                raise RecursionError("deep")
            real_rename(src, dst)

        def rmtree(path: Path, **kw: int) -> None:
            if Path(path).name == "a-job":
                raise RecursionError("deep")
            real_rmtree(path, **kw)

        with mock.patch.object(age_prune.os, "rename", rename), mock.patch.object(age_prune.shutil, "rmtree", rmtree):
            ok, lines = self.prune()
        self.assertFalse(ok)
        self.assertIn("old loose notes: kept .claude/progress/a.md: deep", lines)
        self.assertIn("old loose notes: moved 1 over 30 days old", lines)
        self.assertIn("old codex jobs: kept codex-jobs/a-job: deep", lines)
        self.assertEqual([p.name for p in (self.cache / "codex-jobs").iterdir()], ["a-job"])

    def test_a_failure_in_the_codex_jobs_leaves_the_notes(self) -> None:
        self.note("old.md")
        self.kept("job")
        with mock.patch.object(age_prune.shutil, "rmtree", side_effect=PermissionError("no")):
            ok, lines = self.prune()
        self.assertFalse(ok)
        self.assertIn("old loose notes: moved 1 over 30 days old", lines)
        self.assertIn("old codex jobs: kept codex-jobs/job: no", lines)


if __name__ == "__main__":
    unittest.main()
