from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import report_cards_cadence as cadence  # noqa: E402
import report_cards_ratchet as ratchet  # noqa: E402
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
    return {"card": card, "value": value, "last": last, "measures_fell": [], "code": True,
            "baseline": "b", "seen": "2026-12-11", "verdict": ""}  # fmt: skip


SCORES_TEXT = json.dumps({"categories": [{"id": "code", "scores": [{"value": 9.0}]}, {"id": "data", "scores": [{"value": 7.0}]}]})  # fmt: skip
NIGHT = datetime(2026, 12, 11, 0, 10, tzinfo=timezone.utc)


class SameDay(unittest.TestCase):
    # why: R62: a card's score for the day is its best full run on main; a same-day record refreshes the daily cache
    def setUp(self) -> None:
        # why: no later runs on main here; the LaterRuns class tests those
        self.enterContext(mock.patch.object(cadence, "later_runs", return_value=cadence.Later((), ())))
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
        # why: scores.json last changed before the daily run, so only the cache decides
        return cadence.drop_lines(self.out, lambda _: (SCORES_TEXT, NIGHT - timedelta(hours=1)), Path("."))

    def record(self, value: float | None, drops: list, off: str | None = None, incomplete: list | None = None) -> str:
        body = {
            "provenance": {"commit": "fix1"},
            "cards": {"code": {"value": value, "letter": "A", "incomplete": incomplete or []}},
            "drops": drops,
        }
        return cadence.refresh(self.out, body, off, NIGHT + timedelta(hours=15))

    def test_a_record_at_or_above_the_point_clears_the_drop_and_moves_the_headline(self) -> None:
        self.assertEqual(len(self.lines()), 2)
        self.assertIn("refreshed code", self.record(9.0, []))
        lines = self.lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("data fell", lines[0])
        head = summary.card_now(self.cat, cadence.daily_cards(self.out))
        self.assertEqual(head, {"value": 9.0, "date": "2026-12-11", "measured": True})

    def test_a_later_lower_measure_during_work_is_shown_to_the_lead_and_not_recorded(self) -> None:
        # why: R62 (2026-12-12): the 13:58 ux run on 9c13fc96 scored below the day value and showed as a drop
        self.record(9.2, [])
        before = (self.out / "daily.json").read_bytes()
        said = self.record(8.5, [drop("code", 8.5, 9.0)])
        self.assertEqual(
            said.splitlines(),
            [
                "code measured 8.5 < 9.2 (its day value): shown here only (R62), not recorded",
                "daily cache: not refreshed, each card measured lower (R62: only the daily run records it)",
            ],
        )
        self.assertEqual((self.out / "daily.json").read_bytes(), before)
        self.assertEqual([x for x in self.lines() if "code fell" in x], [])
        self.assertEqual(summary.card_now(self.cat, cadence.daily_cards(self.out))["value"], 9.2)

    def test_a_lower_card_with_no_day_value_and_a_drop_is_held_too(self) -> None:
        (self.out / "daily.json").unlink()
        said = cadence.refresh(self.out, {"provenance": {"commit": "fix1"}, "cards": {"code": {"value": 8.5}},
                                          "drops": [drop("code", 8.5, 9.0)]}, None)  # fmt: skip
        self.assertIn("code measured 8.5 below its stored point: shown here only (R62), not recorded", said)
        self.assertFalse((self.out / "daily.json").exists())

    def test_a_higher_or_equal_measure_during_work_still_updates_and_clears(self) -> None:
        self.assertIn("refreshed code", self.record(8.0, []))
        self.assertEqual([x for x in self.lines() if "code fell" in x], [])
        said = self.record(8.5, [drop("code", 8.5, 9.0)])
        self.assertEqual(said, "daily cache: refreshed code from fix1")
        self.assertIn("9.0 -> 8.5", next(x for x in self.lines() if "code fell" in x))
        self.assertIn("refreshed code", self.record(9.0, []))
        self.assertEqual([x for x in self.lines() if "code fell" in x], [])
        self.assertEqual(summary.card_now(self.cat, cadence.daily_cards(self.out))["value"], 9.0)

    def test_the_daily_run_still_records_a_lower_value_as_a_drop(self) -> None:
        self.record(9.2, [])
        body = {
            "provenance": {"commit": "night2"},
            "cards": {"code": {"value": 8.5, "letter": "B", "incomplete": []}},
            "drops": [drop("code", 8.5, 9.0)],
        }
        self.assertEqual(cadence.refresh(self.out, body, None, daily=True), "daily cache: refreshed code from night2")
        lines = [x for x in self.lines() if "code fell" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn("9.0 -> 8.5", lines[0])
        self.assertIn("record --card code", lines[0])
        self.assertEqual(summary.card_now(self.cat, cadence.daily_cards(self.out))["value"], 8.5)
        # why: the stored point is the day's best: a lower measure never becomes a point
        ledger = ratchet.Ledger([], TODAY)
        got = ratchet.decide(ratchet.Measured("code", 8.5, (), True), {"value": 9.0}, ledger, "after fix")
        self.assertIsInstance(got, ratchet.Drop)

    def test_record_during_work_passes_no_lower_card_to_record_points_and_the_daily_run_does(self) -> None:
        cards = {
            "code": {"value": 7.5, "letter": "C", "incomplete": []},
            "data": {"value": 6.5, "letter": "C", "incomplete": []},
        }
        rec = {"provenance": {"commit": "fix1"}, "cards": cards}
        for daily, want in ((False, ["data"]), (True, ["code", "data"])):
            with (
                mock.patch.object(v2, "OUT", self.out),
                mock.patch.object(v2, "record_points", return_value=v2.Recorded([], [])) as points,
                mock.patch.object(cadence, "off_main", return_value=None),
                mock.patch.object(cadence, "_write_day", return_value="daily cache: refreshed"),
                contextlib.redirect_stdout(io.StringIO()) as said,
            ):
                v2.record(rec, "after fix", None, daily=daily)
            self.assertEqual(sorted(points.call_args.args[1]), want)
            self.assertEqual("code measured 7.5 < 8.0" in said.getvalue(), not daily)

    def test_record_with_no_day_value_holds_a_card_below_its_point_as_refresh_does(self) -> None:
        # why: R62 (F47 review): with no day value, record held nothing and passed the lower card to record_points,
        # why: which set its drops-seen date, while refresh said it was held and not recorded
        (self.out / "daily.json").unlink()
        cards = {
            "code": {"value": 8.5, "letter": "B", "incomplete": []},
            "data": {"value": 7.5, "letter": "B", "incomplete": []},
        }
        rec = {"provenance": {"commit": "fix1"}, "cards": cards}
        for daily, want in ((False, ["data"]), (True, ["code", "data"])):
            (self.out / "daily.json").unlink(missing_ok=True)
            with (
                mock.patch.object(v2, "OUT", self.out),
                mock.patch.object(v2, "record_points", return_value=v2.Recorded([], [])) as points,
                mock.patch.object(cadence, "off_main", return_value=None),
                contextlib.redirect_stdout(io.StringIO()) as said,
            ):
                v2.record(rec, "after fix", None, daily=daily)
            self.assertEqual(sorted(points.call_args.args[1]), want)
            line = "code measured 8.5 below its stored point: shown here only (R62), not recorded"
            self.assertEqual(line in said.getvalue(), not daily)
            got = cadence.daily_cards(self.out)
            assert got is not None
            self.assertEqual(sorted(got["cards"]), want)
        self.assertEqual(cadence.below_point(self.out / "scores.json", cards), [{"card": "code"}])

    def test_the_scheduled_run_records_with_the_daily_flag(self) -> None:
        calls: list[list[str]] = []

        def run(cmd: list[str], cwd: Path, **_kw: object) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            if "--result" in cmd:
                rec = {"provenance": {"commit": "abc"}, "cards": {}, "points": [], "drops": []}
                Path(cmd[cmd.index("--result") + 1]).write_text(json.dumps(rec))
            return subprocess.CompletedProcess(cmd, 0, "", "")

        cadence.measure_and_ship(self.out / "main", self.out, [], run)
        record = next(c for c in calls if "record" in c)
        self.assertIn("--daily", record)
        self.assertIn("--daily", [a.option_strings[0] for a in v2.parser()._actions if a.option_strings])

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

        def check(*_a: object) -> None:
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
        # why: before the 12:00 scores change, is dropped; a cache with no per-card 'at' is test_report_cards_ratchet's
        self.record(8.5, [drop("code", 8.5, 9.0)])
        got = cadence.current_daily(self.out, lambda _: (SCORES_TEXT, NIGHT + timedelta(hours=12)), Path("."))
        assert got is not None
        self.assertEqual(got["cards"]["code"]["value"], 8.5)
        self.assertNotIn("data", got["cards"])
        self.assertEqual(summary.card_now(self.cat, got)["value"], 8.5)


CACHED_AT = datetime.fromisoformat("2026-12-11T00:10:18-05:00")
NIGHT_SHA = "c8a9a0a4de9d7bfc2de8bc1aca6ea4ec30a50318"
LATER_SHA = "d47e8aa2ce8a0ff029d795dd182260055523b9cf"
OLDER_SHA = "44e91d5515e1b5bbdec8118a6caff80b5559b2d5"
MAIN = (LATER_SHA, "4dd9de4a0ae2558a2494b8319b1f3ccd0ef377cd", NIGHT_SHA, OLDER_SHA)


class LaterRuns(unittest.TestCase):
    # why: R62: a full run on main recorded after the cached daily run, at or above the drop's baseline, clears it with
    # why: no fix row; the 2026-12-11 ax drop (9.554 -> 9.358 at 00:10) stayed after d47e8aa scored 9.605 at 23:32
    def setUp(self) -> None:
        self.out = Path(tempfile.mkdtemp(prefix="cards-later-"))
        ax = {"card": "ax", "value": 9.358, "last": 9.554, "measures_fell": ["memory_dead_refs"], "code": False,
              "baseline": "21af5f2873e2/cc2033869116/22e9dce0d83d", "seen": "2026-12-11", "verdict": ""}  # fmt: skip
        cached = {"at": CACHED_AT.isoformat(), "commit": NIGHT_SHA[:12], "cards": {}, "drops": [ax]}
        (self.out / "daily.json").write_text(json.dumps(cached))

    def lines(self, *runs: cadence.LaterRun, scores_at: datetime | None = None) -> list[str]:
        changed = scores_at or CACHED_AT - timedelta(hours=1)
        later = cadence.Later(runs, MAIN)
        return cadence.drop_lines(self.out, lambda _: (SCORES_TEXT, changed), Path("."), lambda *_: later)

    @staticmethod
    def later(
        ax: float | None, commit: str = LATER_SHA, at: str = "2026-12-11T23:32:52-05:00", on_main: bool = True
    ) -> cadence.LaterRun:
        return cadence.LaterRun(commit, datetime.fromisoformat(at), {"ax": ax, "code": 9.0}, on_main)

    def test_a_run_kept_from_a_dirty_tree_keeps_the_drop(self) -> None:
        # why: a kept file with no on_main mark (a dirty tree or a stale main commit at record time) never clears
        self.assertEqual(len(self.lines(self.later(9.7, on_main=False))), 1)

    def test_a_scorer_timeout_keeps_the_drop_with_one_line(self) -> None:
        def slow(*_a: object) -> cadence.Later:
            raise subprocess.TimeoutExpired(["report_cards_v2.py", "kept"], 120)

        lines = cadence.drop_lines(self.out, lambda _: (SCORES_TEXT, CACHED_AT), Path("."), slow)
        self.assertEqual(len(lines), 2)
        self.assertIn("could not read the later runs", lines[1])
        self.assertIn("TimeoutExpired", lines[1])

    def test_record_marks_the_kept_measures_on_main_only_for_a_clean_tip(self) -> None:
        rec = {"provenance": {"commit": "fix1"}, "cards": {"ax": {"value": 9.7, "letter": "A", "incomplete": []}}}
        for off, want in ((None, True), ("the tree at fix1 has uncommitted or untracked changes", False)):
            with (
                mock.patch.object(v2, "OUT", self.out),
                mock.patch.object(v2, "record_points", return_value=v2.Recorded(["ax 9.7"], [])),
                mock.patch.object(v2, "keep") as keep,
                mock.patch.object(v2.tables, "refresh"),
                mock.patch.object(cadence, "off_main", return_value=off),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                v2.record(rec, "after fix", None)
            self.assertEqual(keep.call_args.kwargs["on_main"], want)

    def test_kept_measures_carry_the_mark_to_the_scorer_and_keep_their_provenance(self) -> None:
        rubric_file = self.out / "r.toml"
        rubric_file.write_text('name = "t"\n[ax.speed]\nfast = [[0, 0], [1, 10]]\n', encoding="utf-8")
        _, digest = v2.load(rubric_file)
        got = {"commit": LATER_SHA, "measures": {"m": {"fast": 1.0}}}
        prov = v2.provenance(got, digest)
        for on_main in (True, False):
            kept = self.out / f"kept-{on_main}"
            v2.keep(got, rubric_file, prov, kept, on_main=on_main)
            body = json.loads((kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text())
            self.assertEqual(v2.provenance(body, digest), prov)
            item = {"path": "p.json", "measures": body, "rubric": rubric_file.read_text()}
            self.assertIs(v2.score_kept([item])["p.json"]["on_main"], on_main)

    def test_a_later_full_main_run_above_the_baseline_clears_the_drop(self) -> None:
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(self.lines(self.later(9.7)), [])
        self.assertEqual(self.lines(self.later(9.554)), [])

    def test_a_later_run_below_the_baseline_keeps_the_drop(self) -> None:
        lines = self.lines(self.later(9.5))
        self.assertEqual(len(lines), 1)
        self.assertIn("ax fell 9.554 -> 9.358", lines[0])

    def test_a_partial_run_keeps_the_drop(self) -> None:
        self.assertEqual(len(self.lines(self.later(None))), 1)
        other = cadence.LaterRun(LATER_SHA, datetime.fromisoformat("2026-12-11T23:32:52-05:00"), {"code": 9.9})
        self.assertEqual(len(self.lines(other)), 1)

    def test_an_off_main_run_keeps_the_drop(self) -> None:
        self.assertEqual(len(self.lines(self.later(9.7, commit="d3f676a7d004"))), 1)

    def test_a_run_recorded_before_the_cache_or_of_an_older_commit_keeps_the_drop(self) -> None:
        self.assertEqual(len(self.lines(self.later(9.7, at="2026-12-10T23:00:00-05:00"))), 1)
        # why: an older run's measures file that a merge added again after the cache is not a later run
        self.assertEqual(len(self.lines(self.later(9.7, commit=OLDER_SHA))), 1)

    def test_the_2026_12_11_ax_case_clears(self) -> None:
        self.assertEqual(self.lines(self.later(9.605403062265372)), [])

    def test_a_beaten_drop_clears_after_a_scores_change_and_an_unbeaten_one_keeps_its_mark(self) -> None:
        later = CACHED_AT + timedelta(hours=12)
        self.assertEqual(self.lines(self.later(9.605), scores_at=later), [])
        lines = self.lines(self.later(9.5), scores_at=later)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].endswith("(cached 00:10, scores changed since)"))

    def test_later_runs_that_cannot_be_read_keep_the_drop_with_one_line(self) -> None:
        def broken(*_a: object) -> cadence.Later:
            raise subprocess.CalledProcessError(128, ["git", "log"])

        lines = cadence.drop_lines(self.out, lambda _: (SCORES_TEXT, CACHED_AT), Path("."), broken)
        self.assertEqual(len(lines), 2)
        self.assertIn("could not read the later runs", lines[1])

    def test_later_runs_scores_the_kept_d47e8aa_measures_by_their_rubric(self) -> None:
        # why: the measures file and rubric are tracked; git log, show and rev-list are stood in for
        root = hartlib.root.REPO_ROOT
        path = "docs/report-cards/measures/d47e8aa2ce8a-18e1803fbebc.json"

        def run(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
            if cmd[1] == "log":
                out = f"@2026-12-11T23:34:03-05:00\n\n{path}\n"
            elif cmd[1] == "show":
                out = (root / cmd[2].removeprefix("origin/main:")).read_text(encoding="utf-8")
            else:
                out = "\n".join(MAIN) + "\n"
            return subprocess.CompletedProcess(cmd, 0, out, "")

        scores = (root / "docs/report-cards/scores.json").read_text(encoding="utf-8")
        scored: list[list[str]] = []

        def score(items: list) -> dict:
            scored.append([i["path"] for i in items])
            return v2.score_kept(items)

        memo = self.out / "later-runs.json"
        with mock.patch.object(cadence.subprocess, "run", side_effect=run):
            got = cadence.later_runs(Path("."), scores, CACHED_AT, score, memo)
            again = cadence.later_runs(Path("."), scores, CACHED_AT, score, memo)
        self.assertEqual([r.commit for r in got.runs], [LATER_SHA])
        # why: d47e8aa's file was kept before the on_main mark, so it is read but does not clear a drop
        self.assertFalse(got.runs[0].on_main)
        self.assertEqual(round(got.runs[0].cards["ax"] or 0, 3), 9.605)
        self.assertGreater(got.position(LATER_SHA) or 0, got.position(NIGHT_SHA[:12]) or 0)
        self.assertIsNone(got.position("d3f676a7d004"))
        # why: the memo keeps each file's scores, so the second read scores nothing
        self.assertEqual(scored, [[path]])
        self.assertEqual(again.runs, got.runs)

    def test_v2_kept_scores_a_missing_measure_as_partial(self) -> None:
        rubric = 'name = "t"\n[ax.speed]\nfast = [[0, 0], [1, 10]]\nslow = [[0, 0], [1, 10]]\n'
        part: dict[str, float] = {"fast": 1.0}
        item = {"path": "p.json", "measures": {"commit": "abc", "measures": {"m": part}}, "rubric": rubric}
        got = v2.score_kept([item])
        self.assertEqual(got["p.json"]["commit"], "abc")
        self.assertIsNone(got["p.json"]["cards"]["ax"])
        part["slow"] = 0.5
        self.assertEqual(v2.score_kept([item])["p.json"]["cards"]["ax"], 7.5)
        with (
            mock.patch.object(sys, "stdin", io.StringIO(json.dumps([item]))),
            contextlib.redirect_stdout(io.StringIO()) as said,
        ):
            self.assertEqual(v2.main(["kept"]), 0)
        self.assertEqual(json.loads(said.getvalue())["p.json"]["cards"]["ax"], 7.5)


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
