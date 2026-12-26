"""factory/agent/age_prune.py: a feed that cannot be read keeps the land pairs; saved work survives every prune."""

from __future__ import annotations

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

    def test_a_note_goes_to_the_dated_archive_at_31_days_and_stays_at_29(self) -> None:
        old, edge = self.note("old.md", text="old"), self.note("edge.md", T.NOW - 29 * T.DAY)
        self.note("fresh.md", T.NOW)
        ok, lines = self.prune()
        self.assertTrue(ok, lines)
        today = self.archive / time.strftime("%Y-%m-%d", time.localtime(T.NOW))
        self.assertEqual(((today / "old.md").read_text(), (today / "old.md").stat().st_mtime), ("old", T.OLD))
        self.assertEqual((old.exists(), edge.exists()), (False, True))
        self.assertEqual([p.name for p in old.parent.iterdir() if p.is_file()], ["edge.md", "fresh.md"])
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

    def test_the_same_note_name_twice_overwrites_nothing(self) -> None:
        today = self.archive / time.strftime("%Y-%m-%d", time.localtime(T.NOW))
        self.write(today / "n.md", T.OLD, "first")
        for text in ("second", "third"):
            self.note("n.md", text=text)
            self.assertTrue(self.prune()[0])
        self.assertEqual(sorted(p.read_text() for p in today.iterdir()), ["first", "second", "third"])

    def test_a_dry_run_changes_no_note(self) -> None:
        self.note("old.md")
        before = self.left()
        ok, lines = self.prune(dry_run=True)
        self.assertTrue(ok, lines)
        self.assertEqual(self.left(), before)
        self.assertFalse((self.archive / time.strftime("%Y-%m-%d", time.localtime(T.NOW))).exists())
        self.assertIn("would move .claude/progress/old.md", lines)

    def test_a_failure_in_the_notes_leaves_the_other_prunes(self) -> None:
        self.note("old.md")
        self.pair(1)
        with mock.patch.object(age_prune.os, "link", side_effect=PermissionError("no")):
            ok, lines = self.prune()
        self.assertFalse(ok)
        self.assertIn("old loose notes: kept .claude/progress/old.md: no", lines)
        self.assertIn("old land logs: deleted 1 over 30 days old", lines)
        self.assertTrue((self.main / ".claude/progress/old.md").exists())


if __name__ == "__main__":
    unittest.main()
