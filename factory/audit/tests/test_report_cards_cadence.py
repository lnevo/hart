from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, UTC
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import report_cards_cadence as cadence  # noqa: E402
import report_cards_v2 as v2  # noqa: E402
import summary  # noqa: E402

TODAY = date(2026, 12, 9)
REC = {
    "provenance": {"commit": "abc123", "rubric": "r", "measures": "m"},
    "cards": {
        "code": {"value": 9.5, "letter": "A", "areas": [], "incomplete": []},
        "data": {"value": None, "letter": "incomplete", "areas": [], "incomplete": ["drift_clean_share"]},
    },
}


class Daily(unittest.TestCase):
    def setUp(self) -> None:
        self.out = Path(tempfile.mkdtemp(prefix="cards-daily-"))
        self.runs = 0

    def run_ok(self) -> dict:
        self.runs += 1
        return REC

    def run_fail(self) -> dict:
        self.runs += 1
        raise RuntimeError("measure failed")

    def test_runs_once_a_day(self) -> None:
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: measured abc123")
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: not due")
        self.assertEqual(self.runs, 1)
        self.assertEqual(cadence.daily(self.out, self.run_ok, date(2026, 12, 10)), "daily: measured abc123")
        self.assertEqual(self.runs, 2)

    def test_writes_what_the_portal_shows(self) -> None:
        cadence.daily(self.out, self.run_ok, TODAY)
        got = cadence.daily_cards(self.out)
        assert got is not None
        self.assertEqual(got["commit"], "abc123")
        self.assertEqual(got["cards"]["code"], {"value": 9.5, "letter": "A", "incomplete": []})
        self.assertEqual(got["cards"]["data"]["incomplete"], ["drift_clean_share"])
        self.assertNotIn("areas", got["cards"]["code"])

    def test_a_failed_run_waits_before_trying_again(self) -> None:
        with self.assertRaises(RuntimeError):
            cadence.daily(self.out, self.run_fail, TODAY)
        self.assertIsNone(cadence.daily_cards(self.out))
        self.assertFalse((self.out / "daily.lock").exists())
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: not due")
        stamp = self.out / "daily.stamp"
        got = json.loads(stamp.read_text())
        stamp.write_text(json.dumps({**got, "at": time.time() - cadence.RETRY_S - 1}))
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: measured abc123")

    def test_a_live_lock_skips_and_a_dead_one_is_taken(self) -> None:
        lock = self.out / "daily.lock"
        lock.mkdir(parents=True)
        (lock / "pid").write_text("1\n")
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: a run is still going")
        (lock / "pid").write_text("999999999\n")
        self.assertEqual(cadence.daily(self.out, self.run_ok, TODAY), "daily: measured abc123")

    def test_no_or_broken_daily_file_is_none(self) -> None:
        self.assertIsNone(cadence.daily_cards(self.out))
        (self.out / "daily.json").write_text("{not json")
        self.assertIsNone(cadence.daily_cards(self.out))


def drop(card: str, value: float, last: float) -> dict:
    return {"card": card, "value": value, "last": last, "measures_fell": []}


SCORES_TEXT = json.dumps({"categories": [{"id": "code", "scores": [{"value": 9.0}]}, {"id": "data", "scores": [{"value": 7.0}]}]})  # fmt: skip
NIGHT = datetime(2026, 12, 11, 0, 10, tzinfo=UTC)


class SameDay(unittest.TestCase):
    # why: R62: a same-day record on main refreshes the daily cache for the cards it measured in full
    def setUp(self) -> None:
        self.out = Path(tempfile.mkdtemp(prefix="cards-same-day-"))
        (self.out / "scores.json").write_text(SCORES_TEXT)
        self.enterContext(mock.patch.object(v2, "SCORES", self.out / "scores.json"))
        cached = {
            "at": NIGHT.isoformat(),
            "commit": "night",
            "cards": {
                "code": {"value": 8.0, "letter": "B", "incomplete": []},
                "data": {"value": 6.0, "letter": "C", "incomplete": []},
            },
            "drops": [drop("code", 8.0, 9.0), drop("data", 6.0, 7.0)],
        }
        (self.out / "daily.json").write_text(json.dumps(cached))
        self.cat = {"id": "code", "scores": [{"date": "2026-12-10", "value": 9.0}]}

    def lines(self) -> list[str]:
        return cadence.drop_lines(self.out)

    def record(self, value: float | None, drops: list, off: str | None = None, incomplete: list | None = None) -> str:
        body = {
            "provenance": {"commit": "fix1"},
            "cards": {"code": {"value": value, "letter": "A", "incomplete": incomplete or []}},
            "drops": drops,
        }
        return cadence.refresh(self.out, body, off, NIGHT + timedelta(hours=15))

    def test_a_record_moves_the_headline_and_replaces_the_drops_of_the_cards_it_measured(self) -> None:
        self.assertEqual(len(self.lines()), 2)
        self.assertIn("refreshed code", self.record(9.0, []))
        lines = self.lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("data fell", lines[0])
        head = summary.card_now(self.cat, cadence.daily_cards(self.out))
        self.assertEqual(head, {"value": 9.0, "date": "2026-12-11", "measured": True})

    def test_a_partial_or_off_main_run_changes_nothing(self) -> None:
        before = (self.out / "daily.json").read_bytes()
        self.assertIn("fix1 is not on origin/main", self.record(9.5, [], off="fix1 is not on origin/main"))
        self.assertIn("in full", self.record(None, [], incomplete=["drift_clean_share"]))
        self.assertIn("in full", self.record(9.5, [], incomplete=["drift_clean_share"]))
        self.assertEqual((self.out / "daily.json").read_bytes(), before)

    def test_another_cards_entry_is_untouched(self) -> None:
        old = cadence.daily_cards(self.out)
        assert old is not None
        self.record(9.0, [])
        got = cadence.daily_cards(self.out)
        assert got is not None
        self.assertEqual(got["cards"]["data"], old["cards"]["data"])
        self.assertEqual([d for d in got["drops"] if d["card"] == "data"], [drop("data", 6.0, 7.0)])
        self.assertEqual(got["at"], old["at"])

    def test_a_cache_that_cannot_be_read_or_written_is_one_line_and_no_error(self) -> None:
        (self.out / "daily.json").write_text("{not json")
        said = self.record(9.0, [])
        self.assertIn("could not be read or written", said)
        self.assertEqual(len(said.splitlines()), 1)
        blocked = self.out / "file"
        blocked.write_text("")
        said = cadence.refresh(blocked, {"provenance": {}, "cards": {"code": {"value": 9.0}}}, None)
        self.assertIn("could not be read or written", said)

    def test_record_refreshes_the_cache_it_is_given_for_a_commit_on_main(self) -> None:
        rec = {"provenance": {"commit": "fix1"}, "cards": {"code": {"value": 9.0, "letter": "A", "incomplete": []}}}
        with (
            mock.patch.object(v2, "OUT", self.out),
            mock.patch.object(v2, "record_points", return_value=v2.Recorded([], [])),
            mock.patch.object(cadence, "off_main", return_value=None),
            contextlib.redirect_stdout(io.StringIO()) as said,
        ):
            v2.record(rec, "after fix", None)
        self.assertIn("daily cache: refreshed code from fix1", said.getvalue())
        self.assertEqual([x for x in self.lines() if "code fell" in x], [])

    def test_a_card_refreshed_after_a_scores_change_reaches_the_portal(self) -> None:
        # why: scores.json changed at 12:00, after the 00:10 run; the record at 15:10 re-measured code at 8.5
        self.record(8.5, [drop("code", 8.5, 9.0)])
        got = cadence.current_daily(self.out, lambda _: (SCORES_TEXT, NIGHT + timedelta(hours=12)), Path("."))
        assert got is not None
        self.assertEqual(sorted(got["cards"]), ["code"])
        self.assertIn("superseded", got)
        self.assertEqual(summary.card_now(self.cat, got), {"value": 8.5, "date": "2026-12-11", "measured": True})
        # why: a scores change after the record supersedes the refreshed card too
        later = cadence.current_daily(self.out, lambda _: (SCORES_TEXT, NIGHT + timedelta(hours=16)), Path("."))
        assert later is not None
        self.assertEqual(later["cards"], {})

    def test_a_dirty_tree_at_the_tip_changes_nothing_and_says_why_in_one_line(self) -> None:
        before = (self.out / "daily.json").read_bytes()
        rec = {"provenance": {"commit": "fix1"}, "cards": {"code": {"value": 9.5, "letter": "A", "incomplete": []}}}
        dirty = "the tree at fix1 has uncommitted or untracked changes"
        with (
            mock.patch.object(v2, "OUT", self.out),
            mock.patch.object(v2, "record_points", return_value=v2.Recorded([], [])),
            mock.patch.object(cadence, "off_main", return_value=dirty),
            contextlib.redirect_stdout(io.StringIO()) as said,
        ):
            v2.record(rec, "after fix", None)
        lines = [x for x in said.getvalue().splitlines() if x.startswith("daily cache")]
        self.assertEqual(lines, [f"daily cache: not refreshed, {dirty} (R62 counts full runs on main only)"])
        self.assertEqual((self.out / "daily.json").read_bytes(), before)

    def test_record_checks_the_tree_before_it_writes_a_point_into_it(self) -> None:
        order: list[str] = []

        def write(*_a: object) -> v2.Recorded:
            order.append("write")
            return v2.Recorded([], [])

        def check(*_a: object, **_kw: object) -> None:
            order.append("check")

        rec = {"provenance": {"commit": "fix1"}, "cards": {"code": {"value": 9.5, "letter": "A", "incomplete": []}}}
        with (
            mock.patch.object(v2, "OUT", self.out),
            mock.patch.object(v2, "record_points", side_effect=write),
            mock.patch.object(cadence, "off_main", side_effect=check),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            v2.record(rec, "after fix", None)
        self.assertEqual(order, ["check", "write"])

    def test_a_record_newer_than_the_scores_change_stays_the_headline_and_an_older_card_gives_way(self) -> None:
        # why: R62: the headline shows the latest measure (8.5, below the stored 9.0); data, cached at 00:10
        # why: before the 12:00 scores change, is dropped; a cache with no per-card 'at' is test_report_cards_record's
        self.record(8.5, [drop("code", 8.5, 9.0)])
        got = cadence.current_daily(self.out, lambda _: (SCORES_TEXT, NIGHT + timedelta(hours=12)), Path("."))
        assert got is not None
        self.assertEqual(got["cards"]["code"]["value"], 8.5)
        self.assertNotIn("data", got["cards"])
        self.assertEqual(summary.card_now(self.cat, got)["value"], 8.5)


def git_stub(
    tip: str, known: dict[str, str], fetch_rc: int = 0, status: tuple[int, str] = (0, "")
) -> tuple[list[list[str]], object]:
    calls: list[list[str]] = []

    def run(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if cmd[1] == "status":
            return subprocess.CompletedProcess(cmd, status[0], status[1], "")
        if cmd[1] == "fetch":
            return subprocess.CompletedProcess(cmd, fetch_rc, "", "")
        ref = cmd[-1].removesuffix("^{commit}")
        full = tip if ref == "origin/main" else known.get(ref)
        return subprocess.CompletedProcess(cmd, 0 if full else 128, f"{full}\n" if full else "", "")

    return calls, run


class OffMain(unittest.TestCase):
    TIP, OLD = "a" * 40, "b" * 40

    def test_the_current_tip_with_a_clean_tree_counts_after_a_fetch(self) -> None:
        calls, run = git_stub(self.TIP, {self.TIP[:12]: self.TIP})
        self.assertIsNone(cadence.off_main(Path("."), self.TIP[:12], run))
        self.assertEqual(calls[0][1:], ["status", "--porcelain", "--untracked-files=all"])
        self.assertEqual(calls[1][1:], ["fetch", "--quiet", "origin", "main"])

    def test_a_dirty_tree_at_the_tip_does_not_count(self) -> None:
        _, run = git_stub(self.TIP, {self.TIP: self.TIP}, status=(0, " M factory/agent/x.py\n"))
        self.assertIn("uncommitted or untracked", cadence.off_main(Path("."), self.TIP, run) or "")

    def test_a_failed_git_status_does_not_count(self) -> None:
        _, run = git_stub(self.TIP, {self.TIP: self.TIP}, status=(128, ""))
        self.assertIn("git status failed", cadence.off_main(Path("."), self.TIP, run) or "")

    def test_an_older_main_commit_from_a_stale_tree_does_not_count(self) -> None:
        _, run = git_stub(self.TIP, {self.OLD[:12]: self.OLD})
        self.assertIn("is not on origin/main", cadence.off_main(Path("."), self.OLD[:12], run) or "")

    def test_an_unknown_commit_a_failed_fetch_or_no_commit_does_not_count(self) -> None:
        self.assertIsNotNone(cadence.off_main(Path("."), "0" * 40, git_stub(self.TIP, {})[1]))
        failed = cadence.off_main(Path("."), self.TIP, git_stub(self.TIP, {self.TIP: self.TIP}, 1)[1])
        self.assertEqual(failed, "git fetch origin main failed")
        self.assertEqual(cadence.off_main(Path("."), "", git_stub(self.TIP, {})[1]), "the record names no commit")

        def broken(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(cmd, 60)

        self.assertIsNotNone(cadence.off_main(Path("."), self.TIP, broken))


class OffMainRealTree(unittest.TestCase):
    # why: a clone of a local repo, so origin/main is real; no network
    def setUp(self) -> None:
        top = Path(tempfile.mkdtemp(prefix="cards-off-main-"))
        self.src, self.tree = top / "src", top / "tree"
        self.git(top, "init", "-q", "-b", "main", str(self.src))
        (self.src / "a.txt").write_text("a\n")
        (self.src / ".gitignore").write_text("*.log\n")
        self.git(self.src, "add", "a.txt", ".gitignore")
        self.git(self.src, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "a")
        self.git(top, "clone", "-q", str(self.src), str(self.tree))
        self.head = self.git(self.tree, "rev-parse", "HEAD")

    @staticmethod
    def git(cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()

    def test_a_clean_tree_at_the_tip_counts(self) -> None:
        self.assertIsNone(cadence.off_main(self.tree, self.head))

    def test_an_edited_or_untracked_file_does_not_count_and_an_ignored_one_does(self) -> None:
        (self.tree / "run.log").write_text("ignored\n")
        self.assertIsNone(cadence.off_main(self.tree, self.head))
        (self.tree / "new.txt").write_text("untracked\n")
        self.assertIn("uncommitted or untracked", cadence.off_main(self.tree, self.head) or "")
        (self.tree / "new.txt").unlink()
        (self.tree / "a.txt").write_text("edited\n")
        self.assertIn("uncommitted or untracked", cadence.off_main(self.tree, self.head) or "")

    def commit_on(self, cwd: Path, name: str) -> str:
        (cwd / name).write_text(f"{name}\n")
        self.git(cwd, "add", name)
        self.git(cwd, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", name)
        return self.git(cwd, "rev-parse", "HEAD")

    def merge_on_main(self, branch_file: str) -> str:
        self.git(self.src, "checkout", "-q", "-b", f"lane-{branch_file}")
        side = self.commit_on(self.src, branch_file)
        self.git(self.src, "checkout", "-q", "main")
        self.git(self.src, "-c", "user.name=t", "-c", "user.email=t@t", "merge", "-q", "--no-ff", "-m", "m", side)
        return side

    def test_a_main_commit_that_main_moved_past_during_the_run_counts(self) -> None:
        self.merge_on_main("b.txt")
        self.assertIsNone(cadence.off_main(self.tree, self.head))
        self.assertNotEqual(self.git(self.tree, "rev-parse", "origin/main"), self.head)

    def test_a_main_commit_main_moved_past_longer_ago_than_the_bound_does_not_count(self) -> None:
        self.merge_on_main("b.txt")
        later = time.time() + cadence.MAIN_MOVED_S + 60
        got = cadence.off_main(self.tree, self.head, now=later) or ""
        self.assertIn("1 main commit(s) behind origin/main", got)

    def test_an_older_commit_counts_for_a_card_whose_inputs_no_later_merge_touched(self) -> None:
        # why: a docs-only merge long after a UX run leaves it standing; a www/ merge or a whole-tree card does not
        self.merge_on_main("notes.md")
        later = time.time() + cadence.MAIN_MOVED_S + 60
        ux = cadence.card_inputs(["ux"])
        self.assertIsNone(cadence.off_main(self.tree, self.head, now=later, inputs=ux))
        self.assertIsNone(cadence.card_inputs(["ux", "project"]))
        self.assertIn("touch what the card reads", cadence.off_main(self.tree, self.head, now=later) or "")
        (self.src / "www").mkdir()
        self.merge_on_main("www/page.html")
        got = cadence.off_main(self.tree, self.head, now=later, inputs=ux) or ""
        self.assertIn("2 main commit(s) behind origin/main", got)

    def test_a_worktree_commit_does_not_count_even_once_merged_into_main(self) -> None:
        own = self.commit_on(self.tree, "own.txt")
        self.assertIn("is not on origin/main", cadence.off_main(self.tree, own) or "")
        side = self.merge_on_main("c.txt")
        self.git(self.tree, "fetch", "-q", "origin", "main")
        self.assertIn("first-parent line", cadence.off_main(self.tree, side) or "")


class HandCheck(unittest.TestCase):
    GRADES = {f"tools/f{i}.py": i / 10 for i in range(40)}

    def test_the_draw_is_fixed_for_a_month_and_sorted_lowest_first(self) -> None:
        a = cadence.hand_sample(self.GRADES, "2026-12")
        self.assertEqual(a, cadence.hand_sample(self.GRADES, "2026-12"))
        self.assertNotEqual(a, cadence.hand_sample(self.GRADES, "2027-01"))
        self.assertEqual(len(a), cadence.HAND_FILES)
        self.assertEqual([g for _, g in a], sorted(g for _, g in a))

    def test_fewer_files_than_the_draw(self) -> None:
        self.assertEqual(len(cadence.hand_sample({"a.py": 3.0}, "2026-12")), 1)

    def test_due_from_the_first_date_when_never_done_or_a_month_after_the_last(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="cards-hand-"))
        log = root / cadence.HAND_LOG
        log.parent.mkdir(parents=True)
        log.write_text(",".join(cadence.HAND_COLUMNS) + "\n")
        self.assertIsNone(cadence.hand_check_line(root, date(2026, 12, 30)))
        self.assertIn("last never", cadence.hand_check_line(root, cadence.HAND_FIRST_DUE) or "")
        log.write_text(log.read_text() + "2026-11-20,abc,10,9,none\n")
        self.assertIsNone(cadence.hand_check_line(root, TODAY))
        self.assertIn("last 2026-11-20", cadence.hand_check_line(root, date(2026, 12, 21)) or "")

    def test_the_log_is_tracked_with_its_columns(self) -> None:
        log = hartlib.root.REPO_ROOT / cadence.HAND_LOG
        self.assertEqual(log.read_text(encoding="utf-8").splitlines()[0], ",".join(cadence.HAND_COLUMNS))


if __name__ == "__main__":
    unittest.main()
