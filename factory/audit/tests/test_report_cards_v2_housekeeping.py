"""The v2 Housekeeping area scores leftovers only: lane HK-L3 of wiki/projects/housekeeping-rest.md."""

from __future__ import annotations

import json
import os
import subprocess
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

hartlib.root.use("factory/agent", "factory/audit")

import capacity  # noqa: E402
import ready_tools  # noqa: E402
import report_cards_page as page  # noqa: E402
import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402
import worktree_rules  # noqa: E402
import worktrees  # noqa: E402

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

    def test_an_open_pr_or_a_no_pr_branch_with_work_is_live_work_not_a_leftover(self) -> None:
        # why: HK-L9 review: decision 2, many live lanes are no leftover, however long the PR waits for review
        old = NOW - timedelta(days=2)
        live = [entry("waiting", "open-pr", old), entry("kept", "no-pr-ahead", old), entry("kept", "no-pr-dirty", old)]
        self.assertEqual(m2.worktree_leftovers(live, NOW), 0)
        self.assertEqual(m2.worktree_leftovers(live + [entry("kept", "reused", old)], NOW), 1)

    def test_the_live_work_codes_match_the_sweeps(self) -> None:
        import owner_notify

        self.assertEqual(m2.LIVE_WORK, worktree_rules.LIVE_WORK)
        self.assertEqual(owner_notify.LIVE_WORK, worktree_rules.LIVE_WORK)

    def test_a_planted_stray_counts_and_a_live_worktree_does_not(self) -> None:
        home = self.tmp / ".claude/worktrees"
        live, stray = home / "hk-live", home / "left-behind"
        live.mkdir(parents=True)
        stray.mkdir()
        found = [entry("kept", "stray", since, str(p)) for p, since in worktree_rules.strays(str(home), [str(live)])]
        self.assertEqual([e["path"] for e in found], [str(stray)])
        self.assertEqual(m2.worktree_leftovers(found, NOW), 1)

    def test_a_sweep_report_that_does_not_read_or_is_partial_is_not_measured(self) -> None:
        kept = [entry("kept", "x", NOW)]
        for raw in ("not json", json.dumps({"lines": [], "entries": kept}), self.report(kept, False)):
            with mock.patch.object(m2, "run", return_value=raw):
                self.assertIsNone(m2.sweep_entries(self.tmp))
        with mock.patch.object(m2, "run", side_effect=subprocess.TimeoutExpired("sweep", 300)):
            self.assertIsNone(m2.sweep_entries(self.tmp))
        with mock.patch.object(m2, "run", return_value=self.report(kept, True)):
            self.assertEqual(len(m2.sweep_entries(self.tmp) or []), 1)

    def test_an_open_pr_lane_idle_three_hours_and_listed_as_waiting_is_no_leftover(self) -> None:
        # why: HK-L10 review finding 1: a lane waiting on review is live work however long it sits idle
        lane = entry("waiting", "open-pr", NOW - timedelta(hours=3), "/w/lane")
        self.assertEqual(m2.unaccounted([lane], {"/w/lane"}), [])
        self.assertEqual(m2.worktree_leftovers([lane], NOW, {"/w/lane"}), 0)

    def test_a_worktree_the_sweep_does_not_name_counts_at_any_age(self) -> None:
        # why: no idle-time rule, so a worktree made a minute ago and missing from the sweep counts at once
        named = [entry("would remove", "merged", NOW - timedelta(days=2), "/w/gone")]
        self.assertEqual(m2.unaccounted(named, {"/w/gone", "/w/silent"}), ["/w/silent"])
        self.assertEqual(m2.worktree_leftovers(named, NOW, {"/w/gone", "/w/silent"}), 1)
        self.assertEqual(m2.worktree_leftovers([], NOW, {"/w/new"}), 1)

    def test_a_kept_leftover_and_an_unaccounted_worktree_both_count(self) -> None:
        got = [entry("kept", "reused", None, "/w/kept"), entry("waiting", "busy", None, "/w/fresh")]
        self.assertEqual(m2.worktree_leftovers(got, NOW, {"/w/kept", "/w/fresh", "/w/silent"}), 2)

    def test_the_ground_truth_is_gits_list_and_the_folder(self) -> None:
        main = self.tmp / "repo"
        git = ["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        main.mkdir()
        subprocess.run([*git, "init", "-q", "-b", "main"], check=True, capture_output=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True, capture_output=True)
        home = main / ".claude/worktrees"
        subprocess.run([*git, "worktree", "add", "-q", str(home / "tree"), "-b", "t"], check=True, capture_output=True)
        (home / "left-behind").mkdir()
        (home / ".hidden").mkdir()
        got = m2.worktree_paths(home / "tree")
        self.assertEqual(sorted(Path(p).name for p in got or set()), ["left-behind", "tree"])
        self.assertIsNone(m2.worktree_paths(self.tmp))

    def test_housekeeping_records_the_unaccounted_count(self) -> None:
        actual = {"/w/silent", "/w/lane", "/w/named"}
        sweep = [entry("would remove", "merged", NOW, "/w/named"), entry("waiting", "open-pr", NOW, "/w/lane")]
        with (
            mock.patch.object(m2, "worktree_paths", return_value=actual),
            mock.patch.object(m2, "sweep_entries", return_value=sweep),
            mock.patch.object(m2, "progress_leftovers", return_value=None),
            mock.patch.object(m2, "reconcile_counts", return_value={}),
            mock.patch.object(m2, "questions_unprompted", return_value=0),
        ):
            got = m2.housekeeping(self.tmp, NOW)
        self.assertEqual((got["worktree_leftovers"], got["worktrees_unaccounted"]), (1, 1))

    def report(self, entries: list, whole: bool) -> str:
        return json.dumps({"lines": [], "entries": entries, "complete": whole})

    def test_a_skipped_sweep_or_a_left_submodule_is_not_complete(self) -> None:
        with mock.patch.object(worktrees.shutil, "which", return_value=None):
            lines = worktrees.sweep(dry_run=True)
        self.assertEqual(lines, ["worktree sweep skipped: gh is not installed"])
        self.assertFalse(worktrees.complete(lines))
        timed_out = "left this submodule for the next sweep: a git call timed out [submodule x]"
        self.assertFalse(worktrees.complete([timed_out]))
        self.assertTrue(worktrees.complete(["kept /x/.claude/worktrees/t (stray): look", "no merged worktrees"]))


class ProgressLeftovers(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.main = self.tmp / "repo"
        (self.main / "wiki/projects").mkdir(parents=True)
        (self.main / ".claude/agents").mkdir(parents=True)
        git = ["git", "-C", str(self.main), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run([*git, "init", "-q", "-b", "main"], check=True, capture_output=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True, capture_output=True)
        self.progress = self.main / ".claude/progress"
        self.progress.mkdir()
        prune = m2.progress_prune
        for name, value in (("open_pr_branches", lambda main: {"pr-lane"}), ("merged_prs", lambda *a, **k: None)):
            patch = mock.patch.object(prune, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def plant(self, rel: str, age: timedelta) -> None:
        path = self.progress / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        self.aged(path, age)

    def test_an_open_prs_file_or_a_handoff_under_two_days_is_kept_so_no_leftover(self) -> None:
        self.plant("old-lane.md", timedelta(hours=30))
        self.plant("pr-lane.md", timedelta(hours=30))
        self.plant("coordinator-handoff.md", timedelta(hours=30))
        self.plant("old-handoff.md", timedelta(days=3))
        self.plant("hk-live.md", timedelta(minutes=5))
        self.plant("archive/2026-12-01/x.md", timedelta(days=9))
        self.assertEqual(m2.progress_leftovers(self.main, NOW), 2)

    def test_open_prs_that_do_not_read_leave_the_measure_out(self) -> None:
        self.plant("old-lane.md", timedelta(hours=30))
        offline = m2.progress_prune.PruneError("gh pr list failed: offline")
        with mock.patch.object(m2.progress_prune, "open_pr_branches", side_effect=offline):
            self.assertIsNone(m2.progress_leftovers(self.main, NOW))

    def test_no_progress_folder_is_no_leftover(self) -> None:
        self.progress.rmdir()
        self.assertEqual(m2.progress_leftovers(self.main, NOW), 0)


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
        with mock.patch.object(m2, "run", side_effect=subprocess.TimeoutExpired("reconcile", 300)):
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

    def test_project_and_agent_experience_are_separate_cards(self) -> None:
        # why: owner D1213-7668 split the merged Process card back into Project overall and Agent experience
        rubric, _ = v2.load()
        self.assertEqual(v2.CARDS, ("project", "code", "data", "ux", "ax"))
        # why: owner 12-13 (Lane RC-A) added Reusable seams and Lean factory to Project, CI feedback to AX
        self.assertEqual(
            list(rubric["project"]),
            ["Workflow", "Subagents", "Privacy and security", "Reusable seams", "Lean factory"],
        )
        self.assertEqual(list(rubric["ax"]), ["Shipping and merging", "Housekeeping", "CI feedback"])
        measures = {k: band[0][0] for spec in rubric["ax"].values() for k, band in spec.items()}
        self.assertIsNone(v2.score(measures, rubric)["project"]["value"])
        self.assertEqual(v2.score(measures, rubric)["ax"]["value"], 10.0)

    def test_the_new_rubric_is_kept_under_its_hash(self) -> None:
        _, digest = v2.load()
        kept = v2.KEPT / "rubrics" / f"{digest}.toml"
        self.assertTrue(kept.is_file(), f"{kept} is not there: run `{v2.KEEP_RUBRIC}` and commit the new file")
        self.assertEqual(v2.load(kept)[1], digest)

    def test_keep_rubric_copies_the_rubric_under_its_hash_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "r.toml"
            src.write_text("[ax.Housekeeping]\nx = [[0, 10]]\n", encoding="utf-8")
            wrote = v2.keep_rubric(src, Path(tmp) / "kept")
            assert wrote is not None
            self.assertEqual(wrote, Path(tmp) / "kept/rubrics" / f"{v2.load(src)[1]}.toml")
            self.assertEqual(wrote.read_bytes(), src.read_bytes())
            self.assertIsNone(v2.keep_rubric(src, Path(tmp) / "kept"))

    def test_the_rubric_command_keeps_the_rubric(self) -> None:
        with mock.patch.object(v2, "keep_rubric", return_value=None) as keep, mock.patch("builtins.print") as out:
            self.assertEqual(v2.main(["rubric"]), 0)
        keep.assert_called_once_with()
        out.assert_called_once_with("the rubric is kept under its hash")

    def test_make_ready_keeps_a_changed_rubric_and_commits_the_copy(self) -> None:
        (step,) = [s for s in ready_tools.REGENERATE if s.argv[1:] == tuple(v2.KEEP_RUBRIC.split())[1:]]
        self.assertEqual(step.only_if_changed, v2.RUBRIC.relative_to(v2.ROOT).as_posix())
        self.assertEqual(step.outputs, ((v2.KEPT / "rubrics").relative_to(v2.ROOT).as_posix(),))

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
    OLD = "[ax.Session]\norient_cpu_seconds = [[1, 10], [21, 0]]\n\n[ax.Housekeeping]\nworktrees = [[5, 10], [45, 6]]\n"
    NEW = "[ax.Session]\norient_cpu_seconds = [[1, 10], [21, 0]]\n\n[ax.Housekeeping]\nworktree_leftovers = [[0, 10], [10, 0]]\n"

    def point(self, rubric: str, machine: dict, day: str, name: str) -> dict:
        path = self.tmp / f"{name}.toml"
        path.write_text(rubric, encoding="utf-8")
        got = {"commit": name * 40, "window": None, "measures": {"machine": machine}}
        prov = v2.provenance(got, v2.load(path)[1])
        v2.keep(got, path, prov, self.tmp)
        value = round(v2.score(v2.flat(got), v2.load(path)[0])["ax"]["value"], 3)
        return {"date": day, "value": value, "method": "v2", "provenance": prov}

    def lines(self, orient_now: float) -> list[str]:
        before = self.point(self.OLD, {"orient_cpu_seconds": 1, "worktrees": 5}, "2026-12-09", "a")
        now = self.point(self.NEW, {"orient_cpu_seconds": orient_now, "worktree_leftovers": 5}, "2026-12-10", "b")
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
