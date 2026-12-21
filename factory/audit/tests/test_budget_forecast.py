from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import budget_forecast  # noqa: E402
import launch_log  # noqa: E402

TZ = timezone(timedelta(hours=-5))
START = datetime(2026, 12, 19, 0, 44, tzinfo=TZ)


def setUpModule() -> None:
    # why: these tests pin the 2026-12-19 reading and the Thursday 12-24 deadline; the live deadline moves at each grant renewal
    for name, value in (("RESERVE_UNTIL", "2026-12-24T12:00"), ("USE_ALL_BY", "2026-12-24T19:00")):
        p = patch.object(budget_forecast, name, value)
        p.start()
        unittest.addModuleCleanup(p.stop)


def end(at: datetime, cost: float | None, pool: str = "api") -> launch_log.End:
    return launch_log.End(at, pool, 5.0, "L2", "job", cost, 1, 1, "ok")


class Forecast(unittest.TestCase):
    def test_rate_end_balance_and_run_out_date_from_the_spend_so_far(self):
        now = START + timedelta(days=2)
        f = budget_forecast.forecast([end(START + timedelta(hours=5), 25.0)], now, 61.91, START)
        self.assertEqual(f.spent, 25.0)
        self.assertAlmostEqual(f.rate, 12.5)
        self.assertAlmostEqual(f.balance - f.spent, 36.91)
        self.assertEqual(f.runs_out, now + timedelta(days=36.91 / 12.5))
        self.assertIn("runs out Wed 12-23", budget_forecast.verdict(f))
        self.assertIn("days early", budget_forecast.verdict(f))

    def test_a_slow_rate_leaves_money_at_the_deadline(self):
        now = START + timedelta(days=2)
        f = budget_forecast.forecast([end(START + timedelta(hours=5), 4.0)], now, 61.91, START)
        self.assertGreater(f.end_balance, 0)
        self.assertIn("left at Thu 12-24 19:00", budget_forecast.verdict(f))

    def test_no_spend_means_no_run_out_date(self):
        f = budget_forecast.forecast([], START + timedelta(days=1), 61.91, START)
        self.assertEqual((f.rate, f.runs_out), (0.0, None))
        self.assertAlmostEqual(f.end_balance, 61.91)

    def test_only_api_ends_after_the_balance_time_count(self):
        rows = [
            end(START - timedelta(hours=1), 9.0),
            end(START + timedelta(hours=1), 3.0, "codex"),
            end(START + timedelta(hours=1), 2.0),
        ]
        f = budget_forecast.forecast(rows, START + timedelta(days=1), 61.91, START)
        self.assertEqual(f.spent, 2.0)

    def test_unknown_spend_is_counted_not_added(self):
        f = budget_forecast.forecast([end(START + timedelta(hours=1), None)], START + timedelta(days=1), 61.91, START)
        self.assertEqual((f.spent, f.unknown), (0.0, 1))
        self.assertIn("1 ended jobs with no spend figure", budget_forecast.render_api(f))

    def test_the_rate_is_not_inflated_by_the_first_hours(self):
        f = budget_forecast.forecast(
            [end(START + timedelta(minutes=10), 1.0)], START + timedelta(minutes=20), 61.91, START
        )
        self.assertAlmostEqual(f.rate, 4.0)

    def test_reserve_breach_is_flagged_until_thursday_noon_only(self):
        rows = [end(START + timedelta(hours=1), 50.0)]
        early = budget_forecast.forecast(rows, START + timedelta(days=1), 61.91, START)
        self.assertFalse(early.reserve_held)
        self.assertIn("RESERVE", budget_forecast.render_api(early))
        late = budget_forecast.forecast(rows, datetime(2026, 12, 24, 13, 0, tzinfo=TZ), 61.91, START)
        self.assertTrue(late.reserve_held)

    def test_past_the_deadline_says_so(self):
        f = budget_forecast.forecast([], datetime(2026, 12, 25, tzinfo=TZ), 61.91, START)
        self.assertIn("past the deadline", budget_forecast.verdict(f))


class Cli(unittest.TestCase):
    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = budget_forecast.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_prints_api_and_plan_lines_from_the_launch_log(self):
        now = datetime.now().astimezone()
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "log.tsv"
            launch_log.append(log, launch_log.make("plan", "", "L5", "process-engineer", now))
            launch_log.append(log, end(now, 3.0))
            balance = Path(d) / "api-balance.toml"
            budget_forecast.save_balance(balance, budget_forecast.Reading(61.91, now - timedelta(days=1)))
            with patch.dict(os.environ, {"HART_LAUNCH_LOG": str(log), "HART_API_BALANCE": str(balance)}):
                code, out, _ = self.run_main()
                at = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
                code2, out2, _ = self.run_main("--balance", "50", "--at", at)
        self.assertEqual((code, code2), (0, 0))
        self.assertIn("API forecast: $3.00 spent", out)
        self.assertIn("on the $61.91 balance", out)
        self.assertIn("on the $50.00 balance", out2)
        self.assertIn("Plan pool: 1 launches", out)
        self.assertNotIn("%  ", out)

    def test_no_log_or_no_balance_is_silent_with_quiet_and_says_so_without(self):
        with tempfile.TemporaryDirectory() as d:
            balance = Path(d) / "api-balance.toml"
            env = {"HART_LAUNCH_LOG": str(Path(d) / "none.tsv"), "HART_API_BALANCE": str(balance)}
            with patch.dict(os.environ, env):
                self.assertEqual(self.run_main("--quiet"), (0, "", ""))
                self.assertIn("no API balance set", self.run_main()[1])
                budget_forecast.save_balance(balance, budget_forecast.Reading(10.0, START))
                self.assertEqual(self.run_main("--quiet"), (0, "", ""))
                self.assertIn("no launch log yet", self.run_main()[1])

    def test_bad_arguments_exit_2(self):
        self.assertEqual(self.run_main("--balance", "3", "--at", "soon")[0], 2)
        self.assertEqual(self.run_main("--at", "2026-12-19T00:44")[0], 2)
        self.assertEqual(self.run_main("--balance", "-1")[0], 2)


if __name__ == "__main__":
    unittest.main()
