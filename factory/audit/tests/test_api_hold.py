from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import api_pace  # noqa: E402
import budget_forecast  # noqa: E402
import launch_log  # noqa: E402
import owner_notify  # noqa: E402

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
COMMAND = "make api-pace BALANCE=<dollars>"


def ago(**time: float) -> datetime:
    return NOW - timedelta(**time)


class Hold(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log, self.jobs, self.balance = (self.dir / n for n in ("log.tsv", "jobs", "balance.toml"))
        named = {"HART_LAUNCH_LOG": self.log, "HART_API_JOBS_DIR": self.jobs, "HART_API_BALANCE": self.balance}
        named["HART_EVENTS_DIR"] = self.dir / "events"
        self.enterContext(mock.patch.dict(os.environ, {k: str(v) for k, v in named.items()}))
        for name, value in (("RESERVE_UNTIL", "2027-01-20T12:00"), ("USE_ALL_BY", "2027-01-20T19:00")):
            self.enterContext(mock.patch.object(budget_forecast, name, value))

    def reading(self, dollars: float, at: datetime) -> None:
        budget_forecast.save_balance(self.balance, budget_forecast.Reading(dollars, at))

    def ended(self, at: datetime, cost: float | None, cap: float | None = 5.0, name: str = "job") -> None:
        launch_log.append(self.log, launch_log.End(at, "api", cap, "L", name, cost, 1, 1, "ok"))

    def folder(self, name: str, **result: object) -> None:
        (self.jobs / name).mkdir(parents=True)
        (self.jobs / name / "result.json").write_text(json.dumps({"name": name, **result}))

    def ask(self, cap: float = 5.0, now: datetime = NOW, total: float = 200.0) -> api_pace.Decision:
        return api_pace.check_launch(cap, total, "next", now, True)

    def refused(self, text: str, cap: float = 5.0, total: float = 200.0) -> None:
        d = self.ask(cap, total=total)
        self.assertEqual(d.action, api_pace.REFUSE)
        self.assertIn(text, d.reason)


class Balance(Hold):
    def test_an_old_reading_less_the_spend_since_launches_and_says_it_is_old(self) -> None:
        self.reading(100, ago(days=10))
        self.ended(ago(days=11), 40.0)
        self.ended(ago(days=3), 20.0)
        d = self.ask()
        self.assertEqual((d.action, d.balance), (api_pace.LAUNCH, 80.0))
        self.assertIn(f"10 days old, set a new one: {COMMAND}", d.reason)

    def test_the_note_starts_only_after_seven_days(self) -> None:
        self.reading(100, ago(days=7))
        self.assertNotIn(COMMAND, self.ask().reason)
        self.assertIn(COMMAND, self.ask(now=NOW + timedelta(minutes=1)).reason)

    def test_unknown_spend_counts_at_the_cap_or_at_the_most_a_job_may_have(self) -> None:
        self.reading(100, ago(days=2))
        self.ended(ago(days=1), None, cap=8.0)
        self.assertEqual(self.ask().balance, 92.0)
        self.ended(ago(days=1), None, cap=None)
        self.assertEqual(self.ask().balance, 42.0)

    def test_a_job_missing_from_the_launch_log_counts_from_its_folder(self) -> None:
        self.reading(100, ago(days=5))
        start = ago(days=2).isoformat()
        self.folder("crashed", status="running", started=start, budget=9)
        self.folder("unlogged", status="success", started=start, budget=9, cost_usd=2.0, seconds=60)
        self.folder("no-key", status="refused: no key", started=start, budget=9)
        self.folder("before", status="running", started=ago(days=9).isoformat(), budget=9)
        self.folder("logged", status="success", started=start, budget=9, cost_usd=4.0, seconds=60)
        self.ended(ago(days=2), 4.0, name="logged")
        self.assertEqual(self.ask().balance, 85.0)

    def test_a_logged_job_with_no_spend_counts_its_folders_figure_once(self) -> None:
        self.reading(100, ago(days=5))
        for name in ("late", "twice"):
            self.folder(name, status="success", budget=9, cost_usd=2.0)
        self.ended(ago(days=2), None, cap=9.0, name="late")
        self.ended(ago(days=2), None, cap=9.0, name="twice")
        self.ended(ago(days=2), 3.0, cap=9.0, name="twice")
        self.assertEqual(self.ask().balance, 95.0)

    def test_a_live_job_is_held_against_the_day_and_not_counted_twice(self) -> None:
        self.reading(100, ago(days=5))
        self.folder("live", status="running", started=ago(hours=1).isoformat(), budget=9)
        d = self.ask()
        self.assertEqual((d.action, d.balance), (api_pace.LAUNCH, 100.0))
        self.assertIn("today $14.00 with this cap", d.reason)


class Refusals(Hold):
    def test_no_reading(self) -> None:
        self.refused("no API balance set")

    def test_a_balance_that_cannot_be_true(self) -> None:
        for bad in ("-1", "nan", "inf", "true", '"60"'):
            with self.subTest(bad=bad):
                self.balance.write_text(f'balance = {bad}\nat = "2026-12-29T12:00"\n')
                self.refused("balance must be dollars")

    def test_a_reading_dated_ahead(self) -> None:
        self.reading(100, NOW + timedelta(hours=1))
        self.refused("is dated ahead of now")

    def test_a_calculated_balance_at_or_under_the_reserve(self) -> None:
        self.reading(40, ago(days=10))
        self.ended(ago(days=3), 25.0)
        self.refused("the $15.00 left is at or under the $15.00 reserve")
        self.ended(ago(days=2), 5.0)
        self.refused("the $10.00 left is at or under the $15.00 reserve")

    def test_a_cap_that_would_go_under_the_reserve(self) -> None:
        self.reading(18, ago(days=10))
        self.refused("under the $15.00 floor")

    def test_the_daily_budget_and_the_total_cap(self) -> None:
        self.reading(100, ago(days=10))
        self.ended(ago(hours=1), 21.0)
        self.refused("would pass today's $25.00 budget")
        self.refused("would pass the $24.00 total cap", total=24.0)

    def test_a_launch_log_that_cannot_be_read(self) -> None:
        self.reading(100, ago(days=2))
        self.log.write_text(f"{ago(days=3).isoformat()}\tdamaged before the reading\n")
        self.assertEqual(self.ask().action, api_pace.LAUNCH)
        for line in (f"{ago(days=1).isoformat()}\tdamaged\n", "damaged\n"):
            self.log.write_text(line)
            self.refused("1 line(s) of the launch log")
        self.log.write_bytes(b"\xff\xfe\n")
        self.refused("the launch log cannot be read")

    def test_an_empty_money_field_is_a_damaged_row(self) -> None:
        self.reading(100, ago(days=2))
        at = ago(days=1).isoformat()
        for cap, cost in (("5", ""), ("", "1"), ("5", "$"), (" ", "1")):
            with self.subTest(cap=cap, cost=cost):
                self.log.write_text(f"{at}\tend\tapi\t{cap}\tL\tjob\t{cost}\t1\t1\tok\n")
                self.refused("1 line(s) of the launch log")

    def test_the_queue_holds_on_the_same_log(self) -> None:
        self.reading(100, ago(days=2))
        self.log.write_text("damaged\n")
        d = api_pace.tick(NOW, self.log, self.jobs, api_pace.reading_now(NOW), api_pace.Deps(launcher=("false",)))
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("fix this first, it holds every job: 1 line(s)", d.reason)


class Reminder(Hold):
    def raised(self) -> list[dict]:
        return list(owner_notify.events.read(ago(days=60).date(), kinds=("notice",)))

    def test_one_reminder_per_old_reading_however_many_runs(self) -> None:
        self.reading(100, ago(days=6))
        self.ask()
        self.assertEqual(self.raised(), [])
        self.reading(100, ago(days=10))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.ask()
            self.ask()
        (first,) = self.raised()
        self.assertEqual((first["trigger"], out.getvalue()), ("api-balance-old", ""))
        self.assertIn(COMMAND, first["text"])
        event = next((self.dir / "events").glob("*.jsonl"))
        event.rename(event.with_name(f"{ago(days=9).date()}.jsonl"))
        self.ask()
        self.assertEqual(len(self.raised()), 1, "a reminder raised more than SEEN_DAYS back still counts")
        self.reading(90, ago(days=8))
        self.ask()
        self.assertEqual(len(self.raised()), 2, "the next old reading gets its own")

    def test_the_owner_sees_it_once_in_a_session(self) -> None:
        at = owner_notify.events.now()
        api_pace.remind(at, budget_forecast.Reading(100, at - timedelta(days=8)))
        shown = [owner_notify.session_lines("s", at, shown=self.dir / "shown") for _ in range(2)]
        self.assertIn(COMMAND, shown[0][1])
        self.assertIn("not rechecked", shown[0][1])
        self.assertEqual(shown[1], [])

    def test_a_tick_from_the_command_line_reminds_once_and_prints_the_command(self) -> None:
        now = datetime.now().astimezone()
        self.reading(100, now - timedelta(days=8))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            for args in ([], ["--tick"], ["--tick"]):
                self.assertEqual(api_pace.main(args), 0)
                self.assertEqual(len(self.raised()), bool(args))
        self.assertEqual(out.getvalue().count(COMMAND), 3)

    def test_an_event_log_it_cannot_write_does_not_stop_a_launch(self) -> None:
        self.reading(100, ago(days=10))
        (self.dir / "events").write_text("a file, not a folder")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.ask().action, api_pace.LAUNCH)
        self.assertIn("owner reminder not raised", err.getvalue())


if __name__ == "__main__":
    unittest.main()
