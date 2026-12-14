"""Report cards v2 recorded on improvement, a drop fixed or decided: wiki/projects/report-card-ratchet.md."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

import report_cards_cadence as cadence  # noqa: E402
import report_cards_ratchet as ratchet  # noqa: E402
import report_cards_v2 as v2  # noqa: E402

TODAY = date(2026, 12, 9)
RUBRIC = (
    "[data.Drift]\ndrift_clean_share = [[1, 10], [0.5, 5]]\n[data.Keys]\nretired_key_problems = [[0, 10], [5, 5]]\n"
    "[ux.Links]\nux_links = [[10, 10], [0, 0]]\n"
)


def got(drift: float, retired: float = 0, ux: float = 10) -> dict:
    # why: drift is a window measure (not code), retired_key_problems a tree measure (code), ux_links a machine one
    return {"commit": "c" * 40, "window": None,
            "measures": {"tree": {"retired_key_problems": retired}, "window": {"drift_clean_share": drift},
                         "machine": {"ux_links": ux}}}  # fmt: skip


def category(card: str, point: dict) -> str:
    return (
        f'    {{\n      "id": "{card}",\n      "scores": [\n        {json.dumps(point)}\n      ],\n      "x": 1\n    }}'
    )


class Record(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.kept, self.out = self.dir / "kept", self.dir / "out"
        self.rubric_file = self.dir / "r.toml"
        self.rubric_file.write_text(RUBRIC, encoding="utf-8")
        self.rubric, digest = v2.load(self.rubric_file)
        base = got(0.8)  # why: Drift 8.0 and Keys 10.0 give the card 9.0
        prov = v2.provenance(base, digest)
        v2.keep(base, self.rubric_file, prov, self.kept)
        last = {"date": "2026-12-08", "value": 9.0, "label": "start", "method": "v2", "provenance": prov}
        self.scores = self.dir / "scores.json"
        ux_last = {**last, "value": 10.0}
        cats = category("data", last) + ",\n" + category("ux", ux_last)
        self.scores.write_text('{\n  "categories": [\n' + cats + "\n  ]\n}\n", encoding="utf-8")
        self.base = ratchet.baseline(last)
        for name, value in (
            ("SCORES", self.scores),
            ("KEPT", self.kept),
            ("OUT", self.out),
            ("RUBRIC", self.rubric_file),
        ):
            patch = mock.patch.object(v2, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def record(self, measured: dict, day: date = TODAY, label: str = "test") -> v2.Recorded:
        cards = v2.score(v2.flat(measured), self.rubric)
        _, digest = v2.load(self.rubric_file)
        return v2.record_points(measured, cards, v2.provenance(measured, digest), label, day)

    def points(self) -> list[dict]:
        return json.loads(self.scores.read_text())["categories"][0]["scores"][1:]

    def test_a_higher_value_is_recorded(self) -> None:
        self.assertEqual(["data 9.5"], self.record(got(0.9)).points)
        self.assertEqual([(9.5, "test")], [(p["value"], p["label"]) for p in self.points()])

    def test_an_equal_value_is_not_recorded(self) -> None:
        done = self.record(got(0.8))
        self.assertEqual(([], []), (done.points, done.drops))
        self.assertEqual([], self.points())

    def test_a_lower_value_is_not_recorded_and_names_the_measures_that_fell(self) -> None:
        done = self.record(got(0.7))
        self.assertEqual([], done.points)
        self.assertEqual([], self.points())
        drop = done.drops[0]
        want = ("data", 8.5, 9.0, ("drift_clean_share",), False)
        self.assertEqual(want, (drop.card, drop.value, drop.last, drop.measures_fell, drop.code))
        self.assertEqual("2026-12-09", drop.seen)

    def test_a_drop_on_the_day_of_the_last_point_is_not_recorded(self) -> None:
        self.record(got(0.9))
        self.assertEqual([], self.record(got(0.899)).points)
        self.assertEqual([9.5], [p["value"] for p in self.points()])

    def test_an_accept_row_records_the_drop_with_its_reason_and_is_then_spent(self) -> None:
        (self.kept / "drops.csv").write_text(
            ",".join(ratchet.COLUMNS) + f"\n2026-12-09,data,drift_clean_share,{self.base},accept,data source retired\n"
        )
        self.assertEqual(["data 8.5"], self.record(got(0.7)).points)
        self.assertEqual("data source retired", self.points()[-1]["label"])
        done = self.record(got(0.6))  # why: the row's baseline is no longer the last point
        self.assertEqual(([], 1), (done.points, len(done.drops)))

    def test_a_fix_or_reject_row_records_nothing(self) -> None:
        for verdict in ("fix", "reject"):
            (self.kept / "drops.csv").write_text(
                ",".join(ratchet.COLUMNS) + f"\n2026-12-09,data,drift_clean_share,{self.base},{verdict},why\n"
            )
            done = self.record(got(0.7))
            self.assertEqual(([], verdict), (done.points, done.drops[0].verdict))

    def test_a_drop_not_caused_by_code_is_recorded_7_days_after_it_was_first_seen(self) -> None:
        self.record(got(0.7))
        self.assertEqual([], self.record(got(0.7), TODAY + timedelta(days=6)).points)
        self.assertEqual(["data 8.5"], self.record(got(0.7), TODAY + timedelta(days=7)).points)
        self.assertIn("first seen on 2026-12-09", self.points()[-1]["label"])
        rows = ratchet.read_rows(self.kept / "drops.csv")
        self.assertEqual([("data", "drift_clean_share", self.base, "accept")],
                         [(r.card, r.measures_fell, r.baseline, r.verdict) for r in rows])  # fmt: skip

    def test_a_revoked_fix_is_a_drop_the_day_it_comes_back_and_the_7_day_rule_never_records_it(self) -> None:
        last = {"date": "2026-12-08", "value": 9.0, "provenance": {}}
        stale = {f"project {ratchet.baseline(last)}": "2026-12-01"}  # why: an older drop on this baseline
        fell = ("main_red_recurrences",)
        for revoked, want in ((True, ratchet.Drop), (False, ratchet.Point)):
            ledger = ratchet.Ledger([], TODAY, dict(stale))
            now = ratchet.Measured("project", 8.5, fell, False, revoked)
            self.assertIsInstance(ratchet.decide(now, last, ledger, "daily"), want)
        row = ratchet.Row("2026-12-09", "project", fell[0], ratchet.baseline(last), "accept", "owner accepted")
        now = ratchet.Measured("project", 8.5, fell, False, True)
        self.assertEqual("owner accepted", ratchet.decide(now, last, ratchet.Ledger([row], TODAY), "d").label)

    def test_a_drop_caused_by_code_is_never_recorded_by_the_7_day_rule(self) -> None:
        self.record(got(0.8, retired=1))
        done = self.record(got(0.8, retired=1), TODAY + timedelta(days=30))
        self.assertEqual(
            ([], True, ("retired_key_problems",)), (done.points, done.drops[0].code, done.drops[0].measures_fell)
        )

    def test_a_ux_drop_counts_as_caused_by_code_and_is_never_recorded_by_the_7_day_rule(self) -> None:
        self.record(got(0.8, ux=9))
        done = self.record(got(0.8, ux=9), TODAY + timedelta(days=30))
        self.assertEqual([], done.points)
        self.assertEqual([("ux", True, ("ux_links",))], [(d.card, d.code, d.measures_fell) for d in done.drops])

    def test_an_incomplete_card_is_skipped(self) -> None:
        measured = got(0.9)
        del measured["measures"]["tree"]["retired_key_problems"]
        done = self.record(measured)
        self.assertEqual(([], []), (done.points, done.drops))

    def test_two_runs_on_one_day_record_one_point(self) -> None:
        self.assertEqual(["data 9.5"], self.record(got(0.9)).points)
        self.assertEqual([], self.record(got(0.9)).points)
        self.assertEqual(1, len(self.points()))

    def test_a_row_with_an_unknown_verdict_stops_the_run(self) -> None:
        (self.kept / "drops.csv").write_text(",".join(ratchet.COLUMNS) + f"\n2026-12-09,data,x,{self.base},open,why\n")
        with self.assertRaises(ratchet.DropsError):
            self.record(got(0.7))

    def test_record_writes_the_result_the_daily_run_reads_and_keeps_the_measures(self) -> None:
        measured = got(0.9)
        _, digest = v2.load(self.rubric_file)
        rec = {
            **measured,
            "provenance": v2.provenance(measured, digest),
            "cards": v2.score(v2.flat(measured), self.rubric),
        }
        result = self.dir / "result.json"
        with mock.patch.object(v2.tables, "refresh", return_value=[]), mock.patch.object(v2, "date") as day:
            day.today.return_value = TODAY
            v2.record(rec, "daily run", result)
        body = json.loads(result.read_text())
        self.assertEqual((["data 9.5"], []), (body["points"], body["drops"]))
        self.assertEqual(9.5, body["cards"]["data"]["value"])
        self.assertEqual([], v2.verify(json.loads(self.scores.read_text()), self.kept))

    def rescale_under(self, extra: str, measured: dict) -> tuple[dict, str, list[str]]:
        path = self.dir / "r2.toml"
        path.write_text(RUBRIC + "[data.Seams]\nseams = [[0, 10], [10, 0]]\n" + extra, encoding="utf-8")
        rubric, digest = v2.load(path)
        rec = {**measured, "provenance": v2.provenance(measured, digest), "cards": v2.score(v2.flat(measured), rubric)}
        with (
            mock.patch.object(v2, "RUBRIC", path),
            mock.patch.object(v2.tables, "refresh", return_value=[]),
            mock.patch.object(v2.cadence, "off_main", return_value="a test tree"),
            mock.patch.object(v2, "date") as day,
        ):
            day.today.return_value = TODAY
            return rec, digest, v2.rescale(rec, "new areas", ["data"])

    def test_a_rubric_change_measured_under_the_floor_lands_at_the_floor_with_history_scaled(self) -> None:
        # why: R64 (owner D1214-05f7): the floor is the letter the last point earned (9.5 is A, 9.3); the new rubric
        # why: measures 8.0, so the card is recorded at 9.3 and every earlier point is scaled by 9.3 / 9.5
        self.record(got(0.9))
        v2.keep(got(0.9), self.rubric_file, v2.provenance(got(0.9), v2.load(self.rubric_file)[1]), self.kept)
        measured = got(0.9)
        measured["measures"]["machine"]["seams"] = 5  # why: (9 + 10 + 5) / 3 = 8.0
        before = self.scores.read_text()
        _, _, said = self.rescale_under("", measured)
        self.assertEqual(["data 8.0: its floor is 9.3; set [options.lift] data = 1.3"], said)
        self.assertEqual(before, self.scores.read_text())
        # why: review #2585: a mistyped lift would lift the card past its floor; it is refused the same way
        _, _, said = self.rescale_under("[options.lift]\ndata = 1.6\n", measured)
        self.assertEqual(["data 9.6: its floor is 9.3; set [options.lift] data = 1.3"], said)
        self.assertEqual(before, self.scores.read_text())
        rec, digest, said = self.rescale_under("[options.lift]\ndata = 1.3\n", measured)
        self.assertEqual(["data 9.3: earlier points scaled by 0.978947"], said)
        self.assertEqual({"Drift": 9.0, "Keys": 10.0, "Seams": 5.0},
                         {a["area"]: a["score"] for a in rec["cards"]["data"]["areas"]})  # fmt: skip
        series = json.loads(self.scores.read_text())["categories"][0]["scores"]
        self.assertEqual([(8.811, digest), (9.3, digest), (9.3, None)],
                         [(p["value"], p.get("scaled", {}).get("rubric")) for p in series])  # fmt: skip
        self.assertEqual([], v2.verify(json.loads(self.scores.read_text()), self.kept))
        # why: D1213-d0cd A: the ratchet sees no drop and needs no accept row
        done = v2.record_points(rec, rec["cards"], rec["provenance"], "daily", TODAY + timedelta(days=1))
        self.assertEqual(([], []), (done.points, done.drops))
        self.assertEqual([], ratchet.read_rows(self.kept / "drops.csv"))

    def test_a_rubric_change_at_or_over_the_floor_scales_to_its_own_value_and_a_lower_rerun_is_a_drop(self) -> None:
        measured = got(0.8)
        measured["measures"]["machine"]["seams"] = 1  # why: (8 + 10 + 9) / 3 = 9.0, the floor of the last 9.0
        rec, _, said = self.rescale_under("", measured)
        self.assertEqual(["data 9.0: equal to its series high, no point"], said)
        measured["measures"]["machine"]["seams"] = 0.5  # why: 9.167, above the high
        rec, digest, said = self.rescale_under("", measured)
        self.assertEqual(["data 9.167: above its series high, not scaled"], said)
        lower = {**rec, "cards": {"data": {**rec["cards"]["data"], "value": 7.0}}}
        with mock.patch.object(v2, "date") as day:
            day.today.return_value = TODAY
            self.assertIn("already under rubric", v2.rescale(lower, "flaky run", ["data"])[0])

    def test_each_tracked_drop_row_is_valid_and_complete(self) -> None:
        for row in ratchet.read_rows(hartlib.root.REPO_ROOT / "docs/report-cards/drops.csv"):
            with self.subTest(row=row.date + " " + row.card):
                self.assertRegex(row.date, r"^\d{4}-\d{2}-\d{2}$")
                self.assertTrue(row.card and row.measures_fell and row.baseline and row.reason)


class Ship(unittest.TestCase):
    def setUp(self) -> None:
        # why: drop_lines reads no later runs from the real origin/main here (test_report_cards_cadence.LaterRuns)
        self.enterContext(mock.patch.object(cadence, "later_runs", return_value=cadence.Later((), ())))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main, self.out = Path(tmp.name) / "main", Path(tmp.name) / "out"
        self.out.mkdir(parents=True)
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str]] = []  # why: a command run with no env= records {}, and the env test fails

    def fake(self, points: list[str], land_fails: bool = False, state: str = "OPEN"):  # noqa: ANN201
        def run(cmd: list[str], cwd: Path, **kw: object) -> subprocess.CompletedProcess[str]:
            self.calls.append(cmd)
            env = kw.get("env")
            self.envs.append(dict(env) if isinstance(env, dict) else {})
            if cmd[:2] == ["make", "land"] and land_fails:
                return subprocess.CompletedProcess(cmd, 1, "", "refused")
            if cmd[:3] == ["gh", "pr", "view"]:
                return subprocess.CompletedProcess(cmd, 0, state + "\n", "")
            if cmd[:2] == [sys.executable, "factory/agent/worktrees.py"]:
                (self.main / ".claude/worktrees" / cmd[3]).mkdir(parents=True)
            if "--result" in cmd:
                rec = {"provenance": {"commit": "abc"}, "cards": {}, "points": points, "drops": []}
                Path(cmd[cmd.index("--result") + 1]).write_text(json.dumps(rec))
            said = "PR #42 https://x (draft)\nhead 1\n" if cmd[:2] == ["make", "ready"] else ""
            return subprocess.CompletedProcess(cmd, 0, said, "")

        return run

    def test_points_ship_with_make_ready_and_make_land(self) -> None:
        rec = cadence.measure_and_ship(self.main, self.out, [], self.fake(["data 9.5"]))
        self.assertEqual(42, rec["pr"])
        made = [c[:2] for c in self.calls if c[0] == "make"]
        self.assertEqual([["make", "ready"], ["make", "land"]], made)
        self.assertIn("PR=42", self.calls[-1])
        self.assertFalse(any(c[:3] == ["git", "worktree", "remove"] for c in self.calls))

    def test_make_ready_and_make_land_get_gh_as_the_github_credential_helper(self) -> None:
        with tempfile.TemporaryDirectory() as bin_dir:
            gh = Path(bin_dir) / "gh"
            gh.write_text("#!/bin/sh\n")
            gh.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": bin_dir}, clear=True):
                cadence.measure_and_ship(self.main, self.out, [], self.fake(["data 9.5"]))
        sent = {c[1]: e for c, e in zip(self.calls, self.envs, strict=True) if c[0] == "make"}
        self.assertEqual({"ready", "land"}, set(sent))
        for env in sent.values():
            self.assertEqual("1", env["GIT_CONFIG_COUNT"])
            self.assertEqual(cadence.GH_HELPER_KEY, env["GIT_CONFIG_KEY_0"])
            self.assertEqual(f"!{shlex.quote(str(gh))} auth git-credential", env["GIT_CONFIG_VALUE_0"])
            self.assertEqual(bin_dir, env["PATH"])

    def test_the_gh_helper_goes_after_config_entries_already_in_the_environment(self) -> None:
        with tempfile.TemporaryDirectory() as bin_dir:
            (Path(bin_dir) / "gh").write_text("#!/bin/sh\n")
            (Path(bin_dir) / "gh").chmod(0o755)
            base = {"PATH": bin_dir, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "a.b", "GIT_CONFIG_VALUE_0": "c"}
            env = cadence.gh_git_env(base)
        self.assertEqual(
            ("2", "a.b", "c"), (env["GIT_CONFIG_COUNT"], env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"])
        )
        self.assertEqual(cadence.GH_HELPER_KEY, env["GIT_CONFIG_KEY_1"])
        self.assertEqual("1", base["GIT_CONFIG_COUNT"])

    def test_without_gh_on_path_the_environment_is_left_as_it_is(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual({"PATH": empty}, cadence.gh_git_env({"PATH": empty}))

    def test_a_retry_after_make_land_failed_lands_the_same_pr_and_opens_no_second(self) -> None:
        with self.assertRaises(cadence.ShipError):
            cadence.measure_and_ship(self.main, self.out, [], self.fake(["data 9.5"], land_fails=True))
        self.calls.clear()
        rec = cadence.measure_and_ship(self.main, self.out, [], self.fake(["data 9.5"]))
        self.assertEqual((42, ["data 9.5"]), (rec["pr"], rec["points"]))
        self.assertEqual([["gh", "pr", "view"], ["make", "land", "PR=42"]], [c[:3] for c in self.calls])
        self.assertFalse((self.out / cadence.PENDING).exists())

    def test_a_pending_pr_that_merged_or_closed_is_dropped_and_the_run_measures_again(self) -> None:
        (self.out / cadence.PENDING).write_text(json.dumps({"pr": 41, "rec": {}}))
        rec = cadence.measure_and_ship(self.main, self.out, [], self.fake([], state="MERGED"))
        self.assertNotIn("pr", rec)
        self.assertFalse(any(c[:2] == ["make", "land"] for c in self.calls))
        self.assertFalse((self.out / cadence.PENDING).exists())

    def test_no_points_open_no_pr_and_remove_the_worktree(self) -> None:
        rec = cadence.measure_and_ship(self.main, self.out, [], self.fake([]))
        self.assertNotIn("pr", rec)
        self.assertFalse(any(c[0] == "make" for c in self.calls))
        self.assertTrue(any(c[:3] == ["git", "worktree", "remove"] for c in self.calls))

    def test_the_daily_summary_carries_the_drops_for_make_orient(self) -> None:
        drop = {"card": "code", "value": 9.495, "last": 9.5, "measures_fell": ["tested_share"], "code": True,
                "baseline": "a/b/c", "seen": "2026-12-09", "verdict": ""}  # fmt: skip
        rec = {"provenance": {"commit": "abc"}, "cards": {}, "points": [], "drops": [drop]}
        cadence.daily(self.out, lambda: rec, TODAY)
        lines = cadence.drop_lines(self.out, self.scores_at(None))
        self.assertEqual(1, len(lines))
        self.assertIn("code fell 9.5 -> 9.495 against a/b/c (measures fell: tested_share; code", lines[0])

    @staticmethod
    def scores_at(when: datetime | None, ax: float = 9.455):
        text = json.dumps({"categories": [{"id": "ax", "scores": [{"value": 9.0}, {"value": ax}]}]})

        def read(_repo: Path) -> tuple[str, datetime]:
            if when is None:
                return text, datetime(2000, 1, 1).astimezone()
            return text, when

        return read

    def write_cache(self, last: float = 9.554) -> datetime:
        at = datetime(2026, 12, 11, 0, 10).astimezone()
        drop = {"card": "ax", "value": 9.358, "last": last, "measures_fell": [], "code": False,
                "baseline": "a/b/c", "seen": "2026-12-11", "verdict": ""}  # fmt: skip
        (self.out / "daily.json").write_text(json.dumps({"at": at.isoformat(), "cards": {}, "drops": [drop]}))
        return at

    def test_current_daily_keeps_the_measured_cards_while_scores_are_unchanged(self) -> None:
        self.write_cache()
        got = cadence.current_daily(self.out, self.scores_at(None))
        self.assertEqual({}, got["cards"])
        self.assertNotIn("superseded", got)

    def test_current_daily_leaves_the_cards_out_when_scores_changed_after_the_run(self) -> None:
        at = self.write_cache()
        cards = {"ax": {"value": 9.358, "letter": "A", "incomplete": []}}
        data = json.loads((self.out / "daily.json").read_text())
        (self.out / "daily.json").write_text(json.dumps({**data, "cards": cards}))
        self.assertEqual(cards, cadence.current_daily(self.out, self.scores_at(None))["cards"])
        got = cadence.current_daily(self.out, self.scores_at(at.replace(hour=12)))
        self.assertEqual({}, got["cards"])
        self.assertTrue(got["superseded"].startswith("2026-12-11T12:10"))

    def test_current_daily_keeps_the_cache_when_scores_cannot_be_read(self) -> None:
        self.write_cache()

        def broken(_repo: Path) -> tuple[str, datetime]:
            raise subprocess.CalledProcessError(128, ["git", "show"])

        self.assertNotIn("superseded", cadence.current_daily(self.out, broken))

    def test_scores_unchanged_since_the_cache_keeps_the_warning_as_is(self) -> None:
        self.write_cache()
        lines = cadence.drop_lines(self.out, self.scores_at(None))
        self.assertEqual(1, len(lines))
        self.assertNotIn("scores changed since", lines[0])

    def test_a_rebaseline_after_the_cache_drops_a_warning_when_the_stored_point_is_at_or_below_the_value(self) -> None:
        at = self.write_cache()
        later = at.replace(hour=12)
        self.assertEqual([], cadence.drop_lines(self.out, self.scores_at(later, ax=9.358)))
        self.assertEqual([], cadence.drop_lines(self.out, self.scores_at(later, ax=9.3)))

    def test_a_rebaseline_after_the_cache_marks_a_warning_when_the_stored_point_is_unchanged(self) -> None:
        at = self.write_cache(last=9.554)
        lines = cadence.drop_lines(self.out, self.scores_at(at.replace(hour=12), ax=9.554))
        self.assertEqual(1, len(lines))
        self.assertIn("scores changed since", lines[0])

    def test_a_rebaseline_after_the_cache_marks_a_warning_when_the_stored_point_rose_but_stays_above_the_value(
        self,
    ) -> None:
        at = self.write_cache(last=9.4)
        lines = cadence.drop_lines(self.out, self.scores_at(at.replace(hour=12), ax=9.455))
        self.assertEqual(1, len(lines))

    def test_a_rebaseline_after_the_cache_marks_a_warning_still_below(self) -> None:
        at = self.write_cache(last=9.554)
        lines = cadence.drop_lines(self.out, self.scores_at(at.replace(hour=12), ax=9.455))
        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].endswith("(cached 00:10, scores changed since)"))

    def test_unreadable_scores_keep_the_warning_with_one_line(self) -> None:
        self.write_cache()

        def broken(_repo: Path) -> tuple[str, datetime]:
            raise OSError("no origin/main")

        lines = cadence.drop_lines(self.out, broken)
        self.assertEqual(2, len(lines))
        self.assertIn("ax fell 9.554 -> 9.358", lines[0])
        self.assertIn("could not check the cached drops", lines[1])


class OriginScores(unittest.TestCase):
    def test_reads_the_scores_commit_time_from_a_subfolder_of_the_repo(self) -> None:
        # why: make orient's default repo is factory/agent; a bare pathspec there matched nothing (ValueError on '')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "t",
                "GIT_AUTHOR_EMAIL": "t@example.com",
                "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@example.com",
                "GIT_COMMITTER_DATE": "2026-12-11T12:18:57-05:00",
            }
            scores = root / cadence.SCORES
            scores.parent.mkdir(parents=True)
            scores.write_text(
                json.dumps({"categories": [{"id": "ax", "scores": [{"value": 9.508}]}]}), encoding="utf-8"
            )
            sub = root / "factory" / "agent"
            sub.mkdir(parents=True)
            for cmd in (
                ["init", "-q"],
                ["add", "-A"],
                ["commit", "-q", "-m", "s"],
                ["update-ref", "refs/remotes/origin/main", "HEAD"],
            ):
                subprocess.run(["git", *cmd], cwd=root, env=env, check=True, capture_output=True)
            text, when = cadence.origin_scores(sub)
        self.assertEqual(9.508, cadence.stored_point(text, "ax"))
        self.assertEqual(datetime.fromisoformat("2026-12-11T12:18:57-05:00"), when)

    def test_no_commit_of_the_scores_file_is_a_named_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "t",
                "GIT_AUTHOR_EMAIL": "t@example.com",
                "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@example.com",
            }
            (root / "x").write_text("x", encoding="utf-8")
            for cmd in (
                ["init", "-q"],
                ["add", "-A"],
                ["commit", "-q", "-m", "s"],
                ["update-ref", "refs/remotes/origin/main", "HEAD"],
            ):
                subprocess.run(["git", *cmd], cwd=root, env=env, check=True, capture_output=True)
            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                cadence.origin_scores(root)


if __name__ == "__main__":
    unittest.main()
