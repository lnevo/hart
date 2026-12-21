from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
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
import api_pace  # noqa: E402
import budget_forecast  # noqa: E402
import launch_log  # noqa: E402

TZ = timezone(timedelta(hours=-5))
START = datetime(2026, 12, 19, 0, 44, tzinfo=TZ)
NOON_THU = datetime(2026, 12, 24, 12, 0, tzinfo=TZ)
END_THU = datetime(2026, 12, 24, 19, 0, tzinfo=TZ)
READING = api_pace.Reading(61.91, START)
DAY1 = START + timedelta(days=1)
LINE_DAY1 = 61.91 - (61.91 - 15) / ((NOON_THU - START).total_seconds() / 86400)


def setUpModule() -> None:
    # why: these tests pin the 2026-12-19 reading and the Thursday 12-24 deadline; the live deadline moves at each grant renewal
    for name, value in (("RESERVE_UNTIL", "2026-12-24T12:00"), ("USE_ALL_BY", "2026-12-24T19:00")):
        p = patch.object(budget_forecast, name, value)
        p.start()
        unittest.addModuleCleanup(p.stop)


def end(at: datetime, cost: float | None, pool: str = "api") -> launch_log.End:
    return launch_log.End(at, pool, 5.0, "L2", "job", cost, 1, 1, "ok")


def job(budget: float = 5.0) -> api_pace.Job:
    return api_pace.Job("next", budget, ("--name", "next"), Path("/q/01-next.json"))


def go() -> tuple[bool, str]:
    return True, "capacity stand-in: go"


def no() -> tuple[bool, str]:
    return False, "capacity stand-in: 0 edit slots"


def decide(now, reading, rows, head, running, gate=go, skipped=()) -> api_pace.Decision:
    return api_pace.decide(now, reading, rows, api_pace.QueueState(running, gate, lambda: (head, skipped)))


def unread() -> api_pace.Picked:
    raise AssertionError("the queue is read only once the cheap holds have passed")


def deps(launcher: list[str], gate=go, merged=frozenset()) -> api_pace.Deps:
    # why: stand-ins only; no test runs gh, capacity.py or tools/api-jobs/claude-api-job
    return api_pace.Deps(gate=gate, merged=lambda n: n in merged, launcher=tuple(launcher))


class TargetLine(unittest.TestCase):
    def test_line_runs_from_the_reading_to_the_reserve_at_thursday_noon_then_to_zero(self):
        self.assertAlmostEqual(api_pace.target(START, READING), 61.91)
        self.assertAlmostEqual(api_pace.target(DAY1, READING), LINE_DAY1)
        self.assertAlmostEqual(api_pace.target(NOON_THU, READING), 15.0)
        self.assertAlmostEqual(api_pace.target(NOON_THU + timedelta(hours=3.5), READING), 7.5)
        self.assertEqual(api_pace.target(END_THU + timedelta(hours=1), READING), 0.0)

    def test_the_line_is_about_eight_dollars_a_day(self):
        per_day = api_pace.target(START, READING) - api_pace.target(DAY1, READING)
        self.assertTrue(8.0 <= per_day <= 9.0, per_day)

    def test_a_new_reading_rebases_the_line(self):
        rebased = api_pace.Reading(40.0, DAY1)
        self.assertAlmostEqual(api_pace.target(DAY1, rebased), 40.0)
        self.assertAlmostEqual(api_pace.target(NOON_THU, rebased), 15.0)

    def test_a_reading_after_thursday_noon_goes_straight_to_zero(self):
        late = api_pace.Reading(14.0, NOON_THU + timedelta(hours=1))
        self.assertAlmostEqual(api_pace.target(NOON_THU + timedelta(hours=4), late), 7.0)

    def test_a_reading_under_the_reserve_stays_flat_to_thursday_noon(self):
        low = api_pace.Reading(10.0, DAY1)
        self.assertAlmostEqual(api_pace.target(DAY1 + timedelta(days=2), low), 10.0)


class Decide(unittest.TestCase):
    def test_under_the_line_holds(self):
        d = decide(DAY1, READING, [end(START + timedelta(hours=2), 10.0)], job(), [])
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("under the target line", d.reason)
        self.assertAlmostEqual(d.balance, 51.91)

    def test_over_the_line_launches_the_queue_head(self):
        d = decide(DAY1, READING, [end(START + timedelta(hours=2), 5.0)], job(), [])
        self.assertEqual((d.action, d.job), (api_pace.LAUNCH, "next"))
        self.assertIn("over the target line", d.reason)

    def test_over_the_line_with_an_empty_queue_is_idle(self):
        self.assertEqual(decide(DAY1, READING, [], None, []).action, api_pace.IDLE)

    def test_a_cap_that_would_break_the_reserve_holds_until_thursday_noon(self):
        reading = api_pace.Reading(20.0, NOON_THU - timedelta(hours=2))
        before = decide(NOON_THU - timedelta(hours=1), reading, [], job(8.0), [])
        self.assertEqual(before.action, api_pace.HOLD)
        self.assertIn("$15.00 floor", before.reason)
        self.assertEqual(decide(NOON_THU - timedelta(hours=1), reading, [], job(4.0), []).action, "launch")
        after = decide(NOON_THU + timedelta(hours=1), api_pace.Reading(20.0, NOON_THU), [], job(8.0), [])
        self.assertEqual(after.action, api_pace.LAUNCH)

    def test_a_cap_over_the_whole_balance_holds_after_the_reserve_ends(self):
        reading = api_pace.Reading(5.0, NOON_THU)
        d = decide(NOON_THU + timedelta(hours=1), reading, [], job(8.0), [])
        self.assertEqual(d.action, api_pace.HOLD)

    def test_a_stale_balance_reading_holds(self):
        d = decide(START + timedelta(hours=25), READING, [], job(), [])
        self.assertEqual((d.action, d.balance), (api_pace.HOLD, None))
        self.assertIn("stale", d.reason)

    def test_a_reading_in_the_future_holds(self):
        self.assertEqual(decide(START - timedelta(hours=1), READING, [], job(), []).action, "hold")

    def test_an_ended_job_with_no_spend_figure_holds(self):
        d = decide(DAY1, READING, [end(START + timedelta(hours=1), None)], job(), [])
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("no spend figure", d.reason)

    def test_a_running_job_holds_the_next(self):
        d = decide(DAY1, READING, [], job(), ["audit1"])
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("audit1", d.reason)

    def test_an_unreadable_queue_head_holds(self):
        d = decide(DAY1, READING, [], "01-x.json: name must be [a-z0-9-]", [])
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("unreadable", d.reason)

    def test_past_the_deadline_holds(self):
        reading = api_pace.Reading(10.0, END_THU)
        self.assertEqual(decide(END_THU + timedelta(hours=1), reading, [], job(1.0), []).action, "hold")

    def test_plan_pool_spend_does_not_move_the_api_decision(self):
        plan = [end(START + timedelta(hours=2), 40.0, "plan")]
        self.assertEqual(decide(DAY1, READING, plan, job(), []).action, api_pace.LAUNCH)


class Records(unittest.TestCase):
    def test_a_pace_line_is_one_line_and_launch_log_read_skips_it(self):
        d = api_pace.Decision(api_pace.HOLD, 50.0, 53.33, "-", "under\tthe line\nby $3.33")
        text = api_pace.pace_line(DAY1, d)
        self.assertEqual(text.count("\n"), 1)
        self.assertEqual(text.split("\t")[1:5], ["pace", "hold", "50.00", "53.33"])
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "log.tsv"
            launch_log.append_text(log, text)
            launch_log.append(log, end(DAY1, 2.0))
            rows, unreadable = launch_log.read(log)
        self.assertEqual((len(rows), unreadable), (1, 0))

    def test_render_names_the_action_and_leaves_the_plan_pool_alone(self):
        text = api_pace.render(api_pace.Decision(api_pace.LAUNCH, 56.91, 53.33, "next", "over"))
        self.assertIn("launch next", text)
        self.assertIn("plan pool is not affected", text)

    def test_the_balance_is_one_config_value_saved_and_read_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "api-balance.toml"
            with self.assertRaisesRegex(ValueError, "no API balance set"):
                budget_forecast.load_balance(path, DAY1)
            budget_forecast.save_balance(path, OWNER)
            self.assertEqual(budget_forecast.load_balance(path, DAY1), OWNER)
            for bad in ('balance = -1\nat = "2026-12-19T11:32"\n', "balance = 3\n", "balance = [\n"):
                path.write_text(bad)
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    budget_forecast.load_balance(path, DAY1)

    def test_a_missing_reading_holds_with_the_reason(self):
        d = decide(DAY1, "no API balance set in x", [], job(), [])
        self.assertEqual((d.action, d.reason), (api_pace.HOLD, "no API balance set in x"))


# why: the owner's reading at 11:32 on 2026-12-19
OWNER = api_pace.Reading(61.48, datetime(2026, 12, 19, 11, 32, tzinfo=TZ))
EVENING = datetime(2026, 12, 19, 20, 0, tzinfo=TZ)


class DailyBudget(unittest.TestCase):
    def test_todays_budget_is_the_balance_less_the_reserve_over_the_days_left(self):
        d = budget_forecast.daily([], EVENING, OWNER)
        days = (END_THU - EVENING.replace(hour=0, minute=0)).total_seconds() / 86400
        self.assertAlmostEqual(d.budget, round((61.48 - 15) / days, 2))
        self.assertTrue(7.5 < d.budget < 8.5, d.budget)
        self.assertEqual((d.spent, d.left), (0.0, 61.48))

    def test_spend_today_counts_toward_today_and_not_toward_the_budget(self):
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 7.0)]
        d = budget_forecast.daily(rows, EVENING, OWNER)
        self.assertEqual((d.spent, d.left), (7.0, 54.48))
        self.assertAlmostEqual(d.budget, budget_forecast.daily([], EVENING, OWNER).budget)

    def test_over_todays_budget_refuses_and_a_new_day_admits(self):
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 7.0)]
        today = api_pace.admit(EVENING, OWNER, rows, 2.0, 200.0)
        self.assertEqual(today.action, api_pace.REFUSE)
        self.assertIn("today's $8.03 budget", today.reason)
        morning = datetime(2026, 12, 20, 8, 0, tzinfo=TZ)
        self.assertEqual(api_pace.admit(morning, OWNER, rows, 2.0, 200.0).action, api_pace.LAUNCH)

    def test_a_total_cap_of_8_counts_todays_spend_only(self):
        # why: the 11:20 refusal compared --total-cap 8 with the $132.10 lifetime ledger; yesterday's spend is not today's
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 30.0)]
        morning = datetime(2026, 12, 20, 8, 0, tzinfo=TZ)
        self.assertEqual(api_pace.admit(morning, OWNER, rows, 2.5, 8.0).action, api_pace.LAUNCH)
        rows.append(end(datetime(2026, 12, 20, 7, 0, tzinfo=TZ), 6.0))
        late = api_pace.admit(morning, OWNER, rows, 2.5, 8.0)
        self.assertEqual(late.action, api_pace.REFUSE)
        self.assertIn("$8.00 total cap", late.reason)

    def test_the_reserve_and_a_stale_reading_refuse_a_launch(self):
        low = api_pace.Reading(20.0, NOON_THU - timedelta(hours=2))
        self.assertIn("floor", api_pace.admit(NOON_THU - timedelta(hours=1), low, [], 8.0, 200.0).reason)
        stale = api_pace.admit(OWNER.at + timedelta(hours=25), OWNER, [], 1.0, 200.0)
        self.assertEqual((stale.action, stale.balance), (api_pace.REFUSE, None))

    def test_the_desk_tick_holds_over_the_line_when_the_cap_passes_todays_budget(self):
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 3.0)]
        d = decide(EVENING, OWNER, rows, job(6.0), [])
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("today's", d.reason)

    def test_the_desk_tick_and_the_launcher_test_the_same_total_cap(self):
        # why: a queued job runs with the launcher's default --total-cap; a LAUNCH from decide() must not be refused by admit()
        rows = [end(datetime(2026, 12, 20, 7, 0, tzinfo=TZ), 1.0)]
        morning = datetime(2026, 12, 20, 8, 0, tzinfo=TZ)
        for cap_env, budget in (("200", 2.5), ("3", 2.5), ("3", 1.5)):
            with self.subTest(cap=cap_env, budget=budget), patch.dict(os.environ, {"API_JOBS_TOTAL_CAP": cap_env}):
                tick = decide(morning, OWNER, rows, job(budget), [])
                hand = api_pace.admit(morning, OWNER, rows, budget, api_pace.default_total_cap())
                self.assertEqual(tick.action == api_pace.LAUNCH, hand.action == api_pace.LAUNCH)
        with patch.dict(os.environ, {"API_JOBS_TOTAL_CAP": "3"}):
            self.assertIn("$3.00 total cap", decide(morning, OWNER, rows, job(2.5), []).reason)

    def test_usage_line_shows_today_budget_and_left(self):
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 2.0)]
        self.assertEqual(api_pace.usage_line(EVENING, OWNER, rows), "API: $2.00 today of $8.03 · $59.48 left")
        self.assertIn("unknown", api_pace.usage_line(EVENING, "no API balance set", rows))


class Queue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "queue").mkdir()
        self.prompt = self.base / "brief.md"
        self.prompt.write_text("do it")

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name: str, data: object) -> Path:
        path = self.base / "queue" / name
        path.write_text(json.dumps(data))
        return path

    def test_the_first_file_by_name_is_the_head_with_launcher_options(self):
        self.put("02-b.json", {"name": "b", "budget": 3, "prompt_file": str(self.prompt)})
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt), "agent": "repo-auditor"})
        head, skipped = api_pace.next_job(self.base, lambda n: False)
        self.assertEqual((head.name, head.budget, skipped), ("a", 4.0, ()))
        self.assertEqual(head.args[-2:], ("--agent", "repo-auditor"))

    def test_bad_queue_files_are_refused_with_a_reason(self):
        good = {"name": "a", "budget": 4, "prompt_file": str(self.prompt)}
        for bad in (
            good | {"extra": 1},
            good | {"name": "A B"},
            good | {"budget": True},
            good | {"budget": 99},
            good | {"prompt_file": "brief.md"},
            good | {"agent": "--dangerously"},
            [1],
        ):
            path = self.put("01-a.json", bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                api_pace.parse_job(path)
        path.write_text("{not json")
        self.assertIsInstance(api_pace.next_job(self.base, lambda n: True)[0], str)

    def test_running_jobs_come_from_live_result_files_and_fresh_launches(self):
        now = datetime.now().astimezone()
        for jid, status, started in (
            ("j1", "running", now),
            ("j2", "success", now),
            ("j3", "running", now - timedelta(days=1)),
        ):
            (self.base / jid).mkdir()
            (self.base / jid / "result.json").write_text(
                json.dumps({"name": jid, "status": status, "started": started.isoformat()})
            )
        launched = self.base / "queue" / "launched"
        launched.mkdir()
        (launched / "01-new.json").write_text("{}")
        (launched / "00-old.json").write_text("{}")
        old = now.timestamp() - 3600
        os.utime(launched / "00-old.json", (old, old))
        self.assertEqual(api_pace.running_jobs(self.base, now), ["j1", "01-new"])

    def test_a_tick_over_the_line_moves_the_head_starts_it_and_logs_both_lines(self):
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt)})
        log = self.base / "log.tsv"
        d = api_pace.tick(DAY1, log, self.base, READING, deps([sys.executable, "-c", "pass"]))
        self.assertEqual(d.action, api_pace.LAUNCH)
        self.assertFalse((self.base / "queue" / "01-a.json").exists())
        self.assertTrue((self.base / "queue" / "launched" / "01-a.json").exists())
        lines = log.read_text().splitlines()
        self.assertEqual(lines[0].split("\t")[1:3], ["pace", "launch"])
        self.assertEqual(launch_log.parse(lines[1]).pool, "api")

    def test_a_tick_under_the_line_logs_the_hold_and_leaves_the_queue(self):
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt)})
        log = self.base / "log.tsv"
        launch_log.append(log, end(START + timedelta(hours=1), 20.0))
        d = api_pace.tick(DAY1, log, self.base, READING, deps([sys.executable, "-c", "pass"]))
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertTrue((self.base / "queue" / "01-a.json").exists())
        self.assertEqual(log.read_text().splitlines()[-1].split("\t")[1:3], ["pace", "hold"])

    def test_a_launcher_that_cannot_start_logs_a_hold(self):
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt)})
        log = self.base / "log.tsv"
        d = api_pace.tick(DAY1, log, self.base, READING, deps([str(self.base / "no-such-launcher")]))
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("launch failed", d.reason)
        self.assertEqual([ln.split("\t")[2] for ln in log.read_text().splitlines()], ["launch", "hold"])
        self.assertTrue((self.base / "queue" / "01-a.json").exists())
        self.assertFalse((self.base / "queue" / "launched" / "01-a.json").exists())
        self.assertEqual(api_pace.running_jobs(self.base, DAY1), [])

    def tick_with(self, code: str) -> tuple[api_pace.Decision, list[str]]:
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt)})
        log = self.base / "log.tsv"
        with patch.object(api_pace, "STARTUP_WAIT", 0.5):
            d = api_pace.tick(DAY1, log, self.base, READING, deps([sys.executable, "-c", code]))
        return d, log.read_text().splitlines()

    def test_a_launcher_that_exits_non_zero_at_once_puts_the_job_back_and_logs_no_launch(self):
        d, lines = self.tick_with("raise SystemExit(2)")
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("exited with status 2", d.reason)
        self.assertTrue((self.base / "queue" / "01-a.json").exists())
        self.assertEqual([ln.split("\t")[1:3] for ln in lines], [["pace", "launch"], ["pace", "hold"]])

    def test_a_launcher_still_running_after_the_wait_is_logged_as_launched(self):
        d, lines = self.tick_with("import time; time.sleep(3)")
        self.assertEqual(d.action, api_pace.LAUNCH)
        self.assertTrue((self.base / "queue" / "launched" / "01-a.json").exists())
        self.assertEqual(launch_log.parse(lines[-1]).name, "a")

    def test_a_launcher_that_exits_0_within_the_wait_is_logged_as_launched(self):
        d, lines = self.tick_with("pass")
        self.assertEqual(d.action, api_pace.LAUNCH)
        self.assertEqual(launch_log.parse(lines[-1]).pool, "api")

    def test_a_hand_launch_is_refused_while_another_job_runs_but_not_for_its_own_queue_file(self):
        now = datetime.now().astimezone()
        (self.base / "j1").mkdir()
        (self.base / "j1" / "result.json").write_text(
            json.dumps({"name": "j1", "status": "running", "started": now.isoformat()})
        )
        launched = self.base / "queue" / "launched"
        launched.mkdir(parents=True)
        (launched / "01-x.json").write_text(json.dumps({"name": "mine"}))
        env = {"HART_API_BALANCE": str(self.base / "bal.toml"), "HART_LAUNCH_LOG": str(self.base / "log.tsv"),
               "HART_API_JOBS_DIR": str(self.base)}  # fmt: skip
        with patch.dict(os.environ, env):
            budget_forecast.save_balance(budget_forecast.balance_path(), api_pace.Reading(61.91, now))
            refused = api_pace.check_launch(1.0, 8.0, "hand", now, False)
            self.assertEqual(refused.action, api_pace.REFUSE)
            self.assertIn("one job at a time; running: j1, 01-x", refused.reason)
            (self.base / "j1" / "result.json").write_text(
                json.dumps({"name": "j1", "status": "success", "started": now.isoformat()})
            )
            self.assertEqual(api_pace.check_launch(1.0, 8.0, "mine", now, False).action, api_pace.LAUNCH)


def never() -> tuple[bool, str]:
    raise AssertionError("the capacity gate is asked only when the money rules would launch")


class CapacityGate(unittest.TestCase):
    def test_capacity_no_holds_with_its_reason_and_yes_launches(self):
        rows = [end(START + timedelta(hours=2), 5.0)]
        held = decide(DAY1, READING, rows, job(), [], gate=no)
        self.assertEqual((held.action, held.job), (api_pace.HOLD, "next"))
        self.assertIn("held by capacity: capacity stand-in: 0 edit slots", held.reason)
        self.assertEqual(decide(DAY1, READING, rows, job(), [], gate=go).action, api_pace.LAUNCH)

    def test_every_money_hold_comes_before_the_gate(self):
        reserve = api_pace.Reading(20.0, NOON_THU - timedelta(hours=2))
        for name, args in (
            ("under the line", (DAY1, READING, [end(START + timedelta(hours=2), 10.0)], job(), [])),
            ("stale", (START + timedelta(hours=25), READING, [], job(), [])),
            ("running", (DAY1, READING, [], job(), ["audit1"])),
            ("floor", (NOON_THU - timedelta(hours=1), reserve, [], job(8.0), [])),
            ("unreadable", (DAY1, READING, [], "01-x.json: bad", [])),
            ("empty", (DAY1, READING, [], None, [])),
        ):
            with self.subTest(name):
                self.assertNotEqual(decide(*args, gate=never).action, api_pace.LAUNCH)

    def test_a_capacity_check_that_cannot_run_is_a_no(self):
        with patch.object(api_pace.subprocess, "run", side_effect=OSError("no python")):
            ok, why = api_pace.capacity_gate()
        self.assertFalse(ok)
        self.assertIn("no python", why)
        with patch.object(api_pace.subprocess, "run", side_effect=api_pace.subprocess.TimeoutExpired("gh", 60)):
            self.assertFalse(api_pace.pr_merged(12))

    def test_the_queue_and_gh_are_not_read_while_a_cheap_hold_applies(self):
        for name, now, reading, rows, running in (
            ("stale", START + timedelta(hours=25), READING, [], []),
            ("running", DAY1, READING, [], ["audit1"]),
            ("under the line", DAY1, READING, [end(START + timedelta(hours=2), 10.0)], []),
            ("deadline", END_THU + timedelta(hours=1), api_pace.Reading(10.0, END_THU), [], []),
        ):
            with self.subTest(name):
                d = api_pace.decide(now, reading, rows, api_pace.QueueState(running, never, unread))
                self.assertEqual(d.action, api_pace.HOLD)

    def test_a_long_skip_list_is_cut_to_three_and_a_count(self):
        skips = tuple(api_pace.Skip(f"job{i}", (i,)) for i in range(1, 6))
        d = decide(DAY1, READING, [], job(), [], skipped=skips)
        self.assertEqual(d.action, api_pace.LAUNCH)
        self.assertIn("job3: waits for PR #3; +2 more", d.reason)
        self.assertNotIn("job4", d.reason)

    def test_nothing_ready_holds_for_a_pr_and_is_idle_when_only_held_by_hand(self):
        waits = decide(DAY1, READING, [], None, [], skipped=(api_pace.Skip("a", (101,)), api_pace.Skip("b")))
        self.assertEqual(waits.action, api_pace.HOLD)
        self.assertIn("a: waits for PR #101; b: held", waits.reason)
        idle = decide(DAY1, READING, [], None, [], skipped=(api_pace.Skip("b"),))
        self.assertEqual(idle.action, api_pace.IDLE)


class AfterAndHold(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "queue").mkdir()
        self.prompt = self.base / "brief.md"
        self.prompt.write_text("do it")
        self.log = self.base / "log.tsv"
        self.marker = self.base / "started"
        self.launcher = [sys.executable, "-c", f"open({str(self.marker)!r}, 'a').write('x')"]

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name: str, **extra: object) -> Path:
        path = self.base / "queue" / f"{name}.json"
        stem = name.split("-", 1)[1]
        path.write_text(json.dumps({"name": stem, "budget": 2, "prompt_file": str(self.prompt), **extra}))
        return path

    def tick(self, gate=go, merged=frozenset()) -> api_pace.Decision:
        return api_pace.tick(DAY1, self.log, self.base, READING, deps(self.launcher, gate, merged))

    def queued(self) -> list[str]:
        return sorted(p.name for p in (self.base / "queue").glob("*.json"))

    def test_a_later_ready_job_launches_while_an_earlier_waiting_and_a_held_one_stay(self):
        self.put("01-a", after=[101])
        self.put("02-b", hold=True)
        self.put("03-c")
        d = self.tick()
        self.assertEqual((d.action, d.job), (api_pace.LAUNCH, "c"))
        self.assertIn("a: waits for PR #101; b: held", d.reason)
        self.assertEqual(self.queued(), ["01-a.json", "02-b.json"])
        self.assertTrue(self.marker.exists())

    def test_a_merged_prerequisite_launches_the_first_job(self):
        self.put("01-a", after=[101])
        self.put("02-c")
        self.assertEqual(self.tick(merged={101}).job, "a")

    def test_only_waiting_jobs_hold_and_only_held_jobs_are_idle(self):
        self.put("01-a", after=[101, 102])
        d = self.tick(merged={102})
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("a: waits for PR #101", d.reason)
        (self.base / "queue" / "01-a.json").unlink()
        self.put("01-b", hold=True)
        self.assertEqual(self.tick().action, api_pace.IDLE)
        self.assertEqual(self.queued(), ["01-b.json"])
        self.assertFalse(self.marker.exists())

    def test_capacity_no_starts_nothing_and_leaves_the_queue(self):
        self.put("01-a")
        d = self.tick(gate=no)
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertEqual(self.queued(), ["01-a.json"])
        self.assertFalse(self.marker.exists())
        self.assertEqual([ln.split("\t")[1:3] for ln in self.log.read_text().splitlines()], [["pace", "hold"]])

    def test_a_numeric_prefix_sorts_as_a_number(self):
        self.put("100-late", hold=True)
        self.put("11-early", hold=True)
        self.put("a-plain", hold=True)
        _, skipped = api_pace.next_job(self.base, lambda n: True)
        self.assertEqual([s.name for s in skipped], ["early", "late", "plain"])

    def test_an_unreadable_file_before_a_ready_one_holds(self):
        self.put("01-a", hold=True)
        (self.base / "queue" / "02-bad.json").write_text("{not json")
        self.put("03-c")
        d = self.tick()
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("unreadable", d.reason)
        self.assertFalse(self.marker.exists())

    def test_after_and_hold_are_checked_and_never_reach_the_launcher(self):
        for bad in ({"after": 101}, {"after": [True]}, {"after": ["101"]}, {"after": [0]}, {"hold": "yes"}):
            path = self.put("01-a", **bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                api_pace.parse_job(path)
        job = api_pace.parse_job(self.put("01-a", after=[5], hold=False, agent="tool-fixer"))
        self.assertEqual((job.after, job.hold), ((5,), False))
        self.assertNotIn("--after", job.args)
        self.assertNotIn("--hold", job.args)

    def test_two_ticks_in_a_row_launch_one_job_whichever_spelling_ran_first(self):
        self.put("01-a")
        self.put("02-b")
        env = {"HART_API_BALANCE": str(self.base / "bal.toml"), "HART_LAUNCH_LOG": str(self.log),
               "HART_API_JOBS_DIR": str(self.base)}  # fmt: skip
        now = datetime.now().astimezone()
        stand_in = deps(self.launcher)
        with patch.dict(os.environ, env), patch.object(api_pace, "Deps", lambda: stand_in):
            budget_forecast.save_balance(budget_forecast.balance_path(), api_pace.Reading(61.91, now))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(api_pace.main(["--tick"]), 0)
            second = api_pace.tick(now, self.log, self.base, api_pace.reading_now(now), stand_in)
        self.assertEqual(second.action, api_pace.HOLD)
        self.assertIn("one job at a time", second.reason)
        self.assertEqual(self.queued(), ["02-b.json"])


class StartDetached(unittest.TestCase):
    def test_an_early_exit_is_a_failed_start_and_the_output_is_closed(self):
        with self.assertRaises(api_pace.QueueError):
            api_pace.start_detached([sys.executable, "-c", "import sys; sys.exit(2)"])
        child = "import time; print('x'); time.sleep(30)"
        parent = (
            "import api_pace; api_pace.STARTUP_WAIT = 0.3\n"
            f"p = api_pace.start_detached([{sys.executable!r}, '-c', {child!r}])\n"
            "p.kill()\n"
        )
        r = subprocess.run(
            [sys.executable, "-c", parent],
            capture_output=True,
            text=True,
            timeout=20,
            cwd=str(Path(api_pace.__file__).parent),
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout + r.stderr, "")


OLD_TOML = """
[[job]]
name = "first"
agent = "process-engineer"
brief = "{tmp}/first.txt"
after = [101]

[[job]]
name = "second"
agent = "tool-fixer"
brief = "{tmp}/second.txt"
cap = 1.5
hold = true

[[job]]
name = "third"
agent = "docs-keeper"
brief = "AGENTS.md"
"""


class ImportQueue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.base = self.dir / "api-jobs"
        self.old = self.dir / "job-queue.toml"
        for name in ("first", "second"):
            (self.dir / f"{name}.txt").write_text("brief")
        self.old.write_text(OLD_TOML.format(tmp=self.dir))

    def tearDown(self):
        self.tmp.cleanup()

    def files(self) -> dict[str, dict]:
        return {p.name: json.loads(p.read_text()) for p in sorted((self.base / "queue").glob("*.json"))}

    def test_rows_become_queue_files_after_the_existing_ones_and_parse_as_jobs(self):
        (self.base / "queue").mkdir(parents=True)
        (self.base / "queue" / "07-x.json").write_text(json.dumps({"name": "x"}))
        out = api_pace.import_queue(self.old, self.base)
        files = self.files()
        self.assertEqual(list(files), ["07-x.json", "08-first.json", "09-second.json", "10-third.json"])
        self.assertEqual(files["08-first.json"]["budget"], 2.5)
        self.assertEqual(files["08-first.json"]["after"], [101])
        self.assertEqual((files["09-second.json"]["budget"], files["09-second.json"]["hold"]), (1.5, True))
        third = files["10-third.json"]["prompt_file"]
        self.assertEqual(third, str(api_pace.main_checkout() / "AGENTS.md"))
        self.assertNotIn("/.claude/worktrees/", third)  # why: the queue file outlives the worktree it came from
        second = api_pace.parse_job(self.base / "queue" / "09-second.json")
        self.assertEqual((second.hold, second.args[-2:]), (True, ("--agent", "tool-fixer")))
        self.assertFalse(self.old.exists())
        self.assertTrue(self.dir.joinpath("job-queue.toml.migrated").exists())
        self.assertIn("renamed job-queue.toml", out[-1])

    def test_names_in_the_old_log_are_skipped_and_a_second_run_writes_nothing(self):
        (self.dir / "job-queue.log").write_text(json.dumps({"name": "first", "mode": "launch"}) + "\n")
        out = api_pace.import_queue(self.old, self.base)
        self.assertIn("skipped first: already queued or launched", out)
        self.assertEqual(list(self.files()), ["01-second.json", "02-third.json"])
        self.assertEqual(api_pace.import_queue(self.old, self.base), [f"{self.old}: nothing to import"])
        self.assertEqual(list(self.files()), ["01-second.json", "02-third.json"])

    def test_import_queue_goes_alone(self):
        for other in (["--tick"], ["--usage"], ["--balance", "30"]):
            with self.subTest(other=other), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as stop:
                    api_pace.main(["--import-queue", str(self.old), *other])
                self.assertEqual(stop.exception.code, 2)
        self.assertTrue(self.old.exists())

    def test_a_bad_row_is_named_and_nothing_is_written(self):
        good = {"name": '"fourth"', "agent": '"a"', "brief": '"AGENTS.md"'}
        for key, value in (
            ("cap", "99"),
            ("brief", '"/nonexistent/b.txt"'),
            ("name", '"Bad Name"'),
            ("after", '"12"'),
            ("hold", '"yes"'),
            ("extra", "1"),
        ):
            row = "".join(f"{k} = {v}\n" for k, v in (good | {key: value}).items())
            self.old.write_text(OLD_TOML.format(tmp=self.dir) + "\n[[job]]\n" + row)
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "row 4.*nothing written"):
                api_pace.import_queue(self.old, self.base)
            self.assertFalse((self.base / "queue").exists())
            self.assertTrue(self.old.exists())


class Cli(unittest.TestCase):
    def env(self, tmp: str) -> dict[str, str]:
        return {
            "HART_API_BALANCE": str(Path(tmp) / "api-balance.toml"),
            "HART_LAUNCH_LOG": str(Path(tmp) / "log.tsv"),
            "HART_API_JOBS_DIR": str(Path(tmp) / "api-jobs"),
        }

    def test_balance_sets_the_config_value_and_prints_the_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with patch.dict(os.environ, self.env(tmp)), contextlib.redirect_stdout(out):
                self.assertEqual(api_pace.main(["--balance", "30"]), 0)
                self.assertEqual(api_pace.main(["--usage"]), 0)
            self.assertIn("API pace", out.getvalue())
            self.assertIn("API: $0.00 today", out.getvalue())
            self.assertIn("balance = 30.00", (Path(tmp) / "api-balance.toml").read_text())

    def test_bad_arguments_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, self.env(tmp)):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(api_pace.main(["--balance", "-1"]), 2)
                self.assertEqual(api_pace.main(["--balance", "3", "--at", "soon"]), 2)
                self.assertEqual(api_pace.main(["--at", "2026-12-19T10:00"]), 2)


if __name__ == "__main__":
    unittest.main()
