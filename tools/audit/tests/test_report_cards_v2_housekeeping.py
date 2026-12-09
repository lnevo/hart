"""The v2 Housekeeping area scores leftovers only: lane HK-L3 of wiki/projects/housekeeping-rest.md."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent", "tools/audit")

import capacity  # noqa: E402
import report_cards_page as page  # noqa: E402
import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402
import worktree_rules  # noqa: E402

NOW = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
LEFTOVERS = ("worktree_leftovers", "progress_leftovers", "stale_rows", "passed_etas", "questions_unprompted")


def entry(action: str, code: str, since: datetime | None, path: str = "/x/.claude/worktrees/t") -> dict:
    return worktree_rules.entry(action, path, "agent/claude/t", worktree_rules.Note(code, since), "why")


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def aged(self, path: Path, age: timedelta) -> Path:
        stamp = (NOW - age).timestamp()
        os.utime(path, (stamp, stamp))
        return path


class WorktreeLeftovers(TempCase):
    def test_a_kept_entry_counts_whatever_its_age(self) -> None:
        self.assertEqual(m2.worktree_leftovers([entry("kept", "dirty", NOW - timedelta(minutes=5))], NOW), 1)

    def test_a_waiting_entry_counts_only_past_24_hours(self) -> None:
        late = entry("waiting", "locked", NOW - timedelta(hours=25))
        fresh = entry("waiting", "grace", NOW - timedelta(minutes=5))
        self.assertEqual(m2.worktree_leftovers([late, fresh], NOW), 1)

    def test_a_removal_or_an_entry_with_no_time_is_no_leftover(self) -> None:
        got = [entry("would remove", "merged", NOW - timedelta(days=3)), entry("waiting", "busy", None), "junk"]
        self.assertEqual(m2.worktree_leftovers(got, NOW), 0)

    def test_a_planted_stray_counts_and_a_live_worktree_does_not(self) -> None:
        home = self.tmp / ".claude/worktrees"
        live, stray = home / "hk-live", home / "left-behind"
        live.mkdir(parents=True)
        stray.mkdir()
        found = [entry("kept", "stray", since, str(p)) for p, since in worktree_rules.strays(str(home), [str(live)])]
        self.assertEqual([e["path"] for e in found], [str(stray)])
        self.assertEqual(m2.worktree_leftovers(found, NOW), 1)

    def test_a_sweep_report_that_does_not_read_is_not_measured(self) -> None:
        with mock.patch.object(m2, "run", return_value="not json"):
            self.assertIsNone(m2.sweep_entries(self.tmp))
        with mock.patch.object(m2, "run", return_value=json.dumps({"lines": [], "entries": [entry("kept", "x", NOW)]})):
            self.assertEqual(len(m2.sweep_entries(self.tmp) or []), 1)


class ProgressLeftovers(TempCase):
    def test_files_and_folders_over_a_day_count_and_archive_dotfiles_and_fresh_ones_do_not(self) -> None:
        self.plant("old-lane.md", timedelta(days=2))
        self.plant("mockups/a.json", timedelta(days=3))
        self.aged(self.tmp / "mockups", timedelta(days=3))
        self.plant("archive/2026-12-01/x.md", timedelta(days=9))
        self.aged(self.tmp / "archive", timedelta(days=9))
        self.plant(".dash", timedelta(days=9))
        self.plant("hk-live.md", timedelta(minutes=5))
        self.assertEqual(m2.progress_leftovers(self.tmp, NOW), 2)

    def plant(self, rel: str, age: timedelta) -> None:
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        self.aged(path, age)

    def test_no_progress_folder_is_no_leftover(self) -> None:
        self.assertEqual(m2.progress_leftovers(self.tmp / "missing", NOW), 0)


class ReconcileCounts(TempCase):
    def test_the_dry_run_counts_are_read(self) -> None:
        raw = json.dumps({"github": True, "stale_rows": 2, "passed_etas": 1})
        with mock.patch.object(m2, "run", return_value=raw):
            self.assertEqual(m2.reconcile_counts(self.tmp), {"stale_rows": 2, "passed_etas": 1})

    def test_github_not_read_leaves_both_out(self) -> None:
        raw = json.dumps({"github": False, "stale_rows": None, "passed_etas": None})
        for got in (raw, "", "[1]"):
            with mock.patch.object(m2, "run", return_value=got):
                self.assertEqual(m2.reconcile_counts(self.tmp), {})


class QuestionsUnprompted(TempCase):
    def ask(self, did: str, age: timedelta) -> None:
        ev = {"at": (NOW - age).isoformat(), "kind": "ask", "id": did, "text": "Pick one", "options": ["a", "b"]}
        with (self.tmp / "events" / f"{NOW.date().isoformat()}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(ev) + "\n")

    def test_a_question_waiting_over_an_hour_never_shown_counts(self) -> None:
        (self.tmp / "events").mkdir()
        (self.tmp / "shown").mkdir()
        self.ask("D0001-aaaa", timedelta(hours=2))
        self.ask("D0002-bbbb", timedelta(hours=2))
        self.ask("D0003-cccc", timedelta(minutes=5))
        (self.tmp / "shown" / "session-1").write_text("D0002-bbbb\n", encoding="utf-8")
        got = m2.questions_unprompted(NOW, self.tmp / "events", self.tmp / "shown")
        self.assertEqual(got, 1)

    def test_no_shown_folder_counts_every_late_question(self) -> None:
        (self.tmp / "events").mkdir()
        self.ask("D0001-aaaa", timedelta(hours=2))
        self.assertEqual(m2.questions_unprompted(NOW, self.tmp / "events", self.tmp / "none"), 1)


class LiveWorktrees(unittest.TestCase):
    PORCELAIN = "worktree /r\nHEAD 1\n\nworktree /r/.claude/worktrees/a\nlocked worktree in use\n\nworktree /r/b\n"

    def test_the_live_count_leaves_out_the_main_checkout(self) -> None:
        self.assertEqual(capacity.worktrees_live(lambda *a: (0, self.PORCELAIN)), 2)
        self.assertIsNone(capacity.worktrees_live(lambda *a: (128, "")))

    def test_make_capacity_shows_the_count_as_unscored(self) -> None:
        self.assertEqual(capacity.worktrees_line(2), "worktrees: 2 live besides the main checkout (unscored)")
        self.assertEqual(capacity.worktrees_line(None), "worktrees: not read")


class Rubric(unittest.TestCase):
    def test_housekeeping_scores_the_leftovers_and_not_the_live_count(self) -> None:
        rubric, _ = v2.load()
        self.assertEqual(sorted(rubric["ax"]["Housekeeping"]), sorted(LEFTOVERS))
        self.assertNotIn("worktrees_live", json.dumps(rubric))

    def test_the_new_rubric_is_kept_under_its_hash(self) -> None:
        _, digest = v2.load()
        self.assertEqual(v2.load(v2.KEPT / "rubrics" / f"{digest}.toml")[1], digest)

    def test_no_leftovers_score_10_and_the_dropped_worktrees_key_is_ignored(self) -> None:
        rubric, _ = v2.load()
        area = {"ax": {"Housekeeping": rubric["ax"]["Housekeeping"]}}
        got = v2.score({**dict.fromkeys(LEFTOVERS, 0), "worktrees": 40, "worktrees_live": 30}, area)
        self.assertEqual(got["ax"]["value"], 10.0)

    def test_old_measures_under_the_new_rubric_leave_housekeeping_unmeasured(self) -> None:
        rubric, _ = v2.load()
        got = v2.score({"worktrees": 10, "progress_older_than_a_day": 0}, {"ax": {"H": rubric["ax"]["Housekeeping"]}})
        self.assertIsNone(got["ax"]["value"])
        self.assertEqual(got["ax"]["incomplete"], sorted(LEFTOVERS))


class SlippageAcrossARubricChange(TempCase):
    OLD = "[ax.Session]\norient_seconds = [[1, 10], [21, 0]]\n\n[ax.Housekeeping]\nworktrees = [[5, 10], [45, 6]]\n"
    NEW = "[ax.Session]\norient_seconds = [[1, 10], [21, 0]]\n\n[ax.Housekeeping]\nworktree_leftovers = [[0, 10], [10, 0]]\n"

    def point(self, rubric: str, machine: dict, day: str, name: str) -> dict:
        path = self.tmp / f"{name}.toml"
        path.write_text(rubric, encoding="utf-8")
        got = {"commit": name * 40, "window": None, "measures": {"machine": machine}}
        prov = v2.provenance(got, v2.load(path)[1])
        v2.keep(got, path, prov, self.tmp)
        value = round(v2.score(v2.flat(got), v2.load(path)[0])["ax"]["value"], 3)
        return {"date": day, "value": value, "method": "v2", "provenance": prov}

    def lines(self, orient_now: float) -> list[str]:
        before = self.point(self.OLD, {"orient_seconds": 1, "worktrees": 5}, "2026-12-09", "a")
        now = self.point(self.NEW, {"orient_seconds": orient_now, "worktree_leftovers": 5}, "2026-12-10", "b")
        cat = {"id": "ax", "title": "AX", "scale": 10, "scores": [before, now]}
        return page.slippage({"categories": [cat]}, self.tmp)

    def test_a_drop_from_the_changed_area_alone_is_no_slip(self) -> None:
        line = self.lines(1)[0]
        self.assertFalse(line.startswith("SLIP"), line)
        self.assertIn("(-2.5; rubric", line)
        self.assertIn("the 1 areas both score: +0", line)

    def test_a_drop_in_an_area_both_rubrics_score_is_a_slip(self) -> None:
        line = self.lines(3)[0]
        self.assertTrue(line.startswith("SLIP AX"), line)
        self.assertIn("the 1 areas both score: -1", line)


if __name__ == "__main__":
    unittest.main()
