"""The make ready series of the build-times feed (build_times_ready.py)."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
hartlib.root.use("www/scripts/tests")
import build_times_local as local  # noqa: E402
import build_times_ready as ready  # noqa: E402
from build_times_support import log_of, ready_of  # noqa: E402


def row(stamp: str, step: str, secs: int, result: str = "ok", runner: str = "ready", via: str = "wf_a") -> list[str]:
    return [stamp, runner, step, str(secs), result, "", via]


def detailed(stamp: str, runner: str, step: str, secs: int, words: str, via: str = "wt", mode: str = "") -> list[str]:
    return [stamp, runner, step, str(secs), "ok", mode, via, "", "", "", words]


class Ready(unittest.TestCase):
    def test_make_ready_is_summed_per_run_and_a_stopped_run_is_left_out(self) -> None:
        rows = [
            row("2026-12-19T01:00:00Z", s, 10)
            for s in ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        ]
        rows += [
            row("2026-12-19T02:00:00Z", "start", 5, via="wf_b"),
            row("2026-12-19T02:00:01Z", "commit", 5, "failed", via="wf_b"),
        ]
        got = ready.ready_series(ready_of(rows))
        self.assertEqual(got["ready-total"], [["2026-12-19T01:00:00Z", 80]])
        self.assertEqual(got["ready-golden"], [["2026-12-19T01:00:00Z", 10]])

    def test_the_tests_step_keeps_what_it_ran_and_the_load_and_any_worktree_counts(self) -> None:
        old = row("2026-12-19T01:00:00Z", "tests", 70, via="topic")
        rows = [row("2026-12-19T01:00:00Z", s, 10, via="topic") for s in ("start", "checks", "push", "gate", "pr")]
        rows += [old[:2] + ["tests"] + old[3:]]
        rows += [
            row("2026-12-19T02:00:00Z", "start", 5, via="topic"),
            row("2026-12-19T02:01:00Z", "tests", 30, via="topic") + ["", "12", "2.50"],
            row("2026-12-19T02:02:00Z", "pr", 5, via="topic"),
        ]
        got = ready.ready_series(ready_of(rows))["ready-tests"]
        self.assertEqual(got, [["2026-12-19T01:00:00Z", 70, None, None], ["2026-12-19T02:01:00Z", 30, 12, 2.5]])

    def test_attempts_leave_out_refused_starts_and_keep_failed_runs(self) -> None:
        def r(stamp: str, step: str, result: str = "ok", mode: str = "", detail: str = "") -> list[str]:
            return [stamp, "ready", step, "10", result, mode, "wt", "", "", "", detail][: 11 if detail else 7]

        rows = [
            r("2026-12-19T01:00:00Z", "start", "failed", "refused"),
            r("2026-12-19T01:01:00Z", "start", "ok", "ran"),
            r("2026-12-19T01:02:00Z", "commit", "failed"),
            r("2026-12-19T01:03:00Z", "start", "ok", "ran"),
            r("2026-12-19T01:04:00Z", "gate", "ok", "built", "secs=95"),
            r("2026-12-19T01:04:30Z", "gate", "ok", "hit"),
            r("2026-12-19T01:05:00Z", "pr", "ok", "", "pr=12 attempt=2 first=2026-12-19T01:00:50Z"),
        ]
        got = ready.attempt_series(ready_of(rows), log_of(rows))
        self.assertEqual(
            got["ready-attempts"],
            [
                ["2026-12-19T01:02:00Z", 20, "failed", None, None, None],
                [
                    "2026-12-19T01:05:00Z",
                    40,
                    "ok",
                    12,
                    2,
                    "2026-12-19T01:00:50Z",
                ],  # why: first= reaches back over the failed try
            ],
        )
        # why: the gate row's own seconds are 10; the golden build's 95 come from the detail, and none gives null
        self.assertEqual(
            got["ready-golden-build"],
            [["2026-12-19T01:04:00Z", 95, "built"], ["2026-12-19T01:04:30Z", None, "hit"]],
        )

    def cpu_rows(self) -> list[list[str]]:
        def r(stamp: str, step: str, cpu: str, result: str = "ok", runner: str = "ready", mode: str = "") -> list[str]:
            return [stamp, runner, step, "10", result, mode, "wt", "", "", "", "", cpu][: 12 if cpu != "-" else 7]

        steps = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")
        rows = [r(f"2026-12-20T01:0{i}:00Z", name, "2.0") for i, name in enumerate(steps)]
        rows += [r("2026-12-20T02:00:00Z", "run", "30.5", runner="static", mode="warm")]
        rows += [r("2026-12-20T03:00:00Z", "run", "-", runner="static", mode="cold")]
        return rows

    def test_cpu_seconds_come_from_column_12_and_rows_without_it_add_none(self) -> None:
        got = ready.ready_cpu(ready_of(self.cpu_rows()))
        self.assertEqual(got["ready-total"], [["2026-12-20T01:07:00Z", 16.0]])
        self.assertEqual(got["ready-checks"], [["2026-12-20T01:03:00Z", 2.0]])
        static = local.local_cpu(log_of(self.cpu_rows()), [])
        self.assertEqual(static, {"static-warm": [["2026-12-20T02:00:00Z", 30.5]]})
        old = [row("2026-12-19T01:0%d:00Z" % i, n, 5) for i, n in enumerate(("start", "tests", "pr"))]
        self.assertFalse(any(ready.ready_cpu(ready_of(old)).values()))

    def test_a_ready_run_missing_one_steps_cpu_is_left_out_of_the_total_not_summed_short(self) -> None:
        rows = self.cpu_rows()
        rows[1] = rows[1][:7]
        self.assertEqual(ready.ready_cpu(ready_of(rows))["ready-total"], [])


class ReadyWaits(unittest.TestCase):
    # why: D1220-2b96 A; ready-total and ready-tests leave the waits out, ready-wait shows them
    STEPS = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")

    def test_an_older_run_has_the_waits_of_its_worktree_and_window_taken_off(self) -> None:
        rows = [row(f"2026-12-19T01:0{i}:00Z", s, 100, via="wt") for i, s in enumerate(self.STEPS)]
        rows += [
            row("2026-12-19T01:03:30Z", "heavy-slot", 0, runner="wait", via="wt"),
            row("2026-12-19T01:03:40Z", "heavy-load", 60, runner="wait", via="wt"),
            row("2026-12-19T01:05:30Z", "win-slot", 20, runner="wait", via="wt"),
            row("2026-12-19T01:03:40Z", "heavy-load", 99, runner="wait", via="other"),
            row("2026-12-19T03:00:00Z", "heavy-load", 99, runner="wait", via="wt"),
            row("2026-12-19T01:03:50Z", "land-ci", 99, runner="wait", via="wt"),
        ]
        # why: another run's wait row in the same worktree and window
        rows.append(detailed("2026-12-19T01:03:45Z", "wait", "heavy-slot", 99, "run=r9"))
        got = ready.ready_series(ready_of(sorted(rows)))
        self.assertEqual(got["ready-total"], [["2026-12-19T01:07:00Z", 720]])
        self.assertEqual(got["ready-wait"], [["2026-12-19T01:07:00Z", 80]])
        self.assertEqual(got["ready-tests"], [["2026-12-19T01:04:00Z", 40, None, None]])

    def test_a_run_with_a_run_id_is_net_already_and_its_waits_match_by_id(self) -> None:
        rows = [detailed(f"2026-12-19T01:0{i}:00Z", "ready", s, 50, "run=r1") for i, s in enumerate(self.STEPS)]
        rows += [
            detailed("2026-12-19T01:03:30Z", "wait", "golden-slot", 25, "run=r1"),
            detailed("2026-12-19T01:03:40Z", "wait", "golden-slot", 99, "run=r2"),
        ]
        got = ready.ready_series(ready_of(sorted(rows)))
        self.assertEqual(got["ready-total"], [["2026-12-19T01:07:00Z", 400]])
        self.assertEqual(got["ready-wait"], [["2026-12-19T01:07:00Z", 25]])
        self.assertEqual(got["ready-tests"][0][1], 50)

    def golden_rows(self) -> list[list[str]]:
        def row(secs: int, step: str, took: int, runner: str = "ready") -> list[str]:
            return [f"2026-12-19T01:00:{secs:02d}Z", runner, step, str(took), "ok", "", "wt", "", "", "", "run=r1"]

        steps = ("start", "commit", "merge", "checks", "named-tests")
        return [
            *(row(n, s, 10) for n, s in enumerate(steps)),
            row(20, "golden", 33, "ready-step"),
            row(21, "tests", 40),
            row(22, "push", 10),
            row(23, "pr", 10),
        ]

    def test_ready_total_counts_the_named_tests_and_golden_is_the_ready_step_row(self) -> None:
        got = ready.ready_series(ready_of(self.golden_rows()))
        self.assertEqual(got["ready-total"], [["2026-12-19T01:00:23Z", 110]])
        self.assertEqual(got["ready-golden"], [["2026-12-19T01:00:20Z", 33]])


if __name__ == "__main__":
    unittest.main()
