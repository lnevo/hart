"""The build-times series the step-timings log gives beside make ready's (build_times_local.py, build_times_waits.py)."""

import json
import re
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
hartlib.root.use("www/scripts/tests")
import build_times_local as local  # noqa: E402
import build_times_waits as waits  # noqa: E402
from build_times_log import PANELS_FIRST, host_index, panels_runs  # noqa: E402
from build_times_series import SERIES  # noqa: E402
from build_times_support import log_of, rows_of  # noqa: E402

DAY = "2026-12-22T"


def row(
    at: str, runner: str, step: str, secs: str = "1", result: str = "ok", mode: str = "", words: str = "", via: str = ""
) -> list[str]:
    return [DAY + at + "Z", runner, step, secs, result, mode, "wt", via, "", "", words]


class RowSeries(unittest.TestCase):
    def test_an_ok_row_is_a_point_with_its_own_word_and_a_failed_row_is_none(self) -> None:
        got = local.row_series(
            log_of(
                [
                    row("10:00:00", "review", "end", "300", words="project=u next=fix"),
                    row("10:01:00", "deploy", "site", "17", words="what=site"),
                    row("10:02:00", "deploy", "pi", "50", "failed"),
                    row("10:03:00", "golden-warm", "build", "90", mode="built"),
                    row("10:04:00", "land", "gates", "4", words="pr=7 host=mac"),
                    row("10:05:00", "wait", "land-ci", "30", words="host=mac"),  # why: a row from before pr=
                    row("10:06:00", "wait", "land-ci", "240", words="pr=7"),
                ]
            )
        )
        self.assertEqual(got["review-time"], [[DAY + "10:00:00Z", 300, "fix"]])
        self.assertEqual(got["deploy-site"], [[DAY + "10:01:00Z", 17, "site"]])
        self.assertEqual(got["deploy-pi"], [])
        self.assertEqual(got["golden-warm"], [[DAY + "10:03:00Z", 90, "built"]])
        self.assertEqual(got["land-gates"], [[DAY + "10:04:00Z", 4, 7]])
        self.assertEqual(got["land-ci"], [[DAY + "10:05:00Z", 30], [DAY + "10:06:00Z", 240, 7]])

    def test_merge_main_counts_under_both_its_spellings_and_stays_out_of_the_checks_station(self) -> None:
        lines = [
            row("09:00:00", "ready", "merge-main", "1"),
            row("10:00:00", "ready-step", "merge-main", "3"),
            row("10:00:05", "ready-step", "merge-main", "8", "failed"),
        ]
        self.assertEqual(
            local.row_series(log_of(lines))["ready-merge-main"], [[DAY + "09:00:00Z", 1], [DAY + "10:00:00Z", 3]]
        )
        self.assertNotIn("merge-main", local.station_steps(rows_of(lines))["checks"])

    def test_the_golden_steps_are_golden_toml_s_builds_in_order_and_the_page_lists_the_same(self) -> None:
        # why: [inputs] names the built-in steps (publications, site data), [[step]] the builds golden.toml adds; the
        # why: package step runs only in snapshot_outputs.py snapshot --package, never in the gate
        repo = hartlib.root.REPO_ROOT
        data = tomllib.loads((repo / "factory/pipeline/golden.toml").read_text(encoding="utf-8"))
        steps = [s.step for s in SERIES if s.runner == "golden"]
        ended = ["card-template"]  # why: no longer built; listed last so the page keeps its past timings
        builds = [*(k for k in data["inputs"] if k != "package"), *(s["name"] for s in data["step"])]
        self.assertEqual(builds + ended, steps)
        js = (repo / "www/admin/build-times.js").read_text(encoding="utf-8")
        listed = re.search(r"const GOLDEN_STEPS = (\[.*?\]\]);", js, re.S)
        self.assertEqual([step for step, _words in json.loads(listed.group(1))], steps)


class Runs(unittest.TestCase):
    def test_a_panels_run_is_the_steps_from_the_first_one_on_with_their_seconds_and_cpu(self) -> None:
        names = [PANELS_FIRST[0], *(f"s{n}" for n in range(14))]
        lines = [[*row(f"01:{n:02d}:00", "panels", name, "4", mode="warm"), "1.5"] for n, name in enumerate(names)]
        log, panels = log_of(lines), panels_runs(rows_of(lines))
        self.assertEqual(local.panels_series(panels)["panels-warm"], [[DAY + "01:14:00Z", 60]])
        self.assertEqual(local.local_cpu(log, panels)["panels-warm"], [[DAY + "01:14:00Z", 22.5]])
        self.assertEqual(
            local.panel_steps(log)["steps"][0],
            {"id": PANELS_FIRST[0], "warm": {"median": 4, "low": 4, "high": 4, "n": 1, "cpu_median": 1.5, "cpu_n": 1}},
        )
        self.assertEqual(panels_runs(rows_of(lines[:5])), [])

    def test_a_panels_run_starts_at_its_first_step_old_or_new(self) -> None:
        def run(hour: int, *first: str) -> list[list[str]]:
            names = [*first, *(f"s{n}" for n in range(15))]
            return [row(f"{hour:02d}:{n:02d}:00", "panels", name, "2", mode="warm") for n, name in enumerate(names)]

        new, old = PANELS_FIRST
        failed = row("04:00:00", "panels", new, "1", "failed", "warm")
        lines = [*run(2, old), *run(3, old), failed, *run(5, new, old), *run(6, new, old)]
        self.assertEqual(
            local.panels_series(panels_runs(rows_of(lines)))["panels-warm"],
            [[DAY + "02:15:00Z", 32], [DAY + "03:15:00Z", 32], [DAY + "05:16:00Z", 34], [DAY + "06:16:00Z", 34]],
        )

    def test_a_static_run_is_a_point_of_its_mode_and_a_failed_run_is_none(self) -> None:
        lines = [
            row("01:00:00", "static", "run", "21", mode="warm"),
            row("02:00:00", "static", "run", "300", mode="cold"),
            row("03:00:00", "static", "run", "5", "failed", "warm"),
        ]
        self.assertEqual(
            local.static_series(log_of(lines)),
            {"static-warm": [[DAY + "01:00:00Z", 21]], "static-cold": [[DAY + "02:00:00Z", 300]]},
        )

    def test_a_whole_test_run_is_its_suites_summed_and_a_short_or_failed_run_is_left_out(self) -> None:
        lines = [
            row("10:00:10", "unit", "a", "10", words="unit-run=r1 suites=2"),
            row("10:00:30", "unit", "b", "20", words="unit-run=r1 suites=2"),
            row("11:00:00", "unit", "a", "9", words="unit-run=r2 suites=2"),  # why: one suite of two
            row("12:00:00", "unit", "a", "9", "failed", words="unit-run=r3 suites=1"),
            row("13:00:00", "unit", "a", "9"),  # why: a row from before the unit-run word
        ]
        self.assertEqual(local.unit_run_series(log_of(lines)), {"unit-run": [[DAY + "10:00:30Z", 30, 2]]})

    def test_a_docs_run_is_its_wall_time_and_a_gap_or_a_repeated_step_starts_the_next(self) -> None:
        lines = [
            row("10:00:05", "docs", "x", "5", mode="cold"),
            row("10:00:15", "docs", "y", "2", mode="cold"),
            row("10:00:35", "docs", "x", "1", mode="cold"),
            row("11:00:00", "docs", "y", "1", mode="cold"),
        ]
        self.assertEqual(
            local.docs_series(log_of(lines))["docs-checks"],
            [
                [DAY + "10:00:15Z", 15, "cold"],
                [DAY + "10:00:35Z", 1, "cold"],
                [DAY + "11:00:00Z", 1, "cold"],
            ],
        )

    def test_check_rows_go_to_the_station_of_their_via_word(self) -> None:
        lines = [
            row("10:00:00", "check", "ai-speak", "3", via="static"),
            row("10:00:00", "check", "ai-speak", "4", via="ready"),
            row("10:00:00", "ready-step", "golden", "9"),
            row("10:00:00", "check", "x", "4", "failed", via="ready"),
        ]
        at = DAY + "10:00:00Z"
        self.assertEqual(
            local.station_steps(rows_of(lines)),
            {"static": {"ai-speak": [[at, 3]]}, "checks": {"ai-speak": [[at, 4]]}, "unit": {"golden": [[at, 9]]}},
        )

    def test_a_row_names_its_host_only_when_the_word_is_one_host(self) -> None:
        lines = [
            row("10:00:00", "static", "run", words="run=1 host=windows"),
            row("10:00:01", "static", "run", words="run=1"),
            row("10:00:02", "static", "run", words="host=mac"),
            row("10:00:02", "static", "run", words="host=cloud"),  # why: two hosts, one second: unknown
            row("10:00:03", "static", "run", words="host=laptop"),
        ]
        self.assertEqual(host_index(rows_of(lines)), {DAY + "10:00:00Z": "windows"})


class Waits(unittest.TestCase):
    def test_every_wait_of_thirty_seconds_or_more_is_a_point_with_its_kind(self) -> None:
        held = rows_of(
            [
                row("10:00:00", "wait", "heavy-slot", "90"),
                row("10:01:00", "wait", "heavy-slot", "5"),
                row("10:02:00", "wait", "heavy-load", "40"),
                row("10:02:30", "wait", "land-ci", "99"),  # why: a part of make land, whose whole run counts
            ]
        )
        self.assertEqual(
            waits.wait_points([[DAY + "09:00:00Z", 600, 7]], held, [[DAY + "10:03:00Z", 31], [DAY + "10:04:00Z", 3]]),
            [
                [DAY + "09:00:00Z", 600, "land"],
                [DAY + "10:00:00Z", 90, "capacity"],
                [DAY + "10:02:00Z", 40, "load"],
                [DAY + "10:03:00Z", 31, "ci-queue"],
            ],
        )

    def test_a_land_is_timed_from_its_last_try_and_a_failed_one_is_left_out(self) -> None:
        end = 1795856604
        # why: the log's times are local (make land writes them with the shell's date), so they follow the epoch through the machine's zone
        first, last = (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(end - ago)) for ago in (90000, 3000))
        with tempfile.TemporaryDirectory() as tmp:
            for pr, code in ((9, 0), (10, 1)):
                (Path(tmp) / f"{pr}.result").write_text(json.dumps({"code": code, "at": end}))
                (Path(tmp) / f"{pr}.log").write_text(
                    f"{first} make land PR={pr}: ticket 1\nfailed\n{last} make land PR={pr}: ticket 2\nok\n"
                )
            self.assertEqual(waits.land_runs(Path(tmp)), [["2026-11-28T09:03:24Z", 3000, 9]])


if __name__ == "__main__":
    unittest.main()
