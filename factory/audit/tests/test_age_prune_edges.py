"""factory/agent/age_prune.py: a feed that cannot be read keeps the land pairs; saved work survives every prune."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
