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


def setUpModule() -> None:
    # why: these tests pin the 2026-12-19 reading and the Thursday 12-24 deadline; the live deadline moves at each grant renewal
    for name, value in (("RESERVE_UNTIL", "2026-12-24T12:00"), ("USE_ALL_BY", "2026-12-24T19:00")):
        p = patch.object(budget_forecast, name, value)
        p.start()
        unittest.addModuleCleanup(p.stop)


def around(now: datetime) -> contextlib.ExitStack:
    # why: tests on the real clock (file mtimes, main()) need the reserve over and the deadline ahead of now, not the pinned 12-24
    stack = contextlib.ExitStack()
    for name, at in (("RESERVE_UNTIL", now - timedelta(days=1)), ("USE_ALL_BY", now + timedelta(days=1))):
        stack.enter_context(patch.object(budget_forecast, name, at.replace(tzinfo=None).isoformat(timespec="minutes")))
    return stack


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


class Decide(unittest.TestCase):
    def test_spend_ahead_of_an_even_spread_still_launches(self):
        d = decide(DAY1, READING, [end(START + timedelta(hours=2), 10.0)], job(), [])
        self.assertEqual((d.action, d.job), (api_pace.LAUNCH, "next"))
        self.assertAlmostEqual(d.balance, 51.91)
        self.assertEqual(d.line, budget_forecast.DAILY_CEILING)

    def test_an_empty_queue_is_idle(self):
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

    def test_two_running_jobs_hold_the_next_and_one_does_not(self):
        d = decide(DAY1, READING, [], job(), ["audit1", "audit2"])
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("at most 2 jobs at once; running: audit1, audit2", d.reason)
        self.assertEqual(decide(DAY1, READING, [], job(), ["audit1"]).action, api_pace.LAUNCH)

    def test_a_stale_reading_is_named_as_the_one_thing_to_fix(self):
        d = decide(START + timedelta(hours=25), READING, [], job(), [])
        self.assertIn("fix this first, it holds every job", d.reason)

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
        self.assertEqual(
            (d.action, d.reason), (api_pace.HOLD, "fix this first, it holds every job: no API balance set in x")
        )


# why: the owner's reading at 11:32 on 2026-12-19
OWNER = api_pace.Reading(61.48, datetime(2026, 12, 19, 11, 32, tzinfo=TZ))
EVENING = datetime(2026, 12, 19, 20, 0, tzinfo=TZ)


class DailyBudget(unittest.TestCase):
    def test_todays_budget_is_the_daily_ceiling_while_the_balance_allows(self):
        d = budget_forecast.daily([], EVENING, OWNER)
        self.assertEqual(d.budget, 25.0)
        self.assertEqual((d.spent, d.left), (0.0, 61.48))

    def test_todays_budget_is_cut_to_the_balance_less_the_reserve_and_is_zero_past_the_deadline(self):
        low = api_pace.Reading(30.0, OWNER.at)
        self.assertEqual(budget_forecast.daily([], EVENING, low).budget, 15.0)
        late = api_pace.Reading(30.0, NOON_THU)
        self.assertEqual(budget_forecast.daily([], NOON_THU + timedelta(hours=1), late).budget, 25.0)
        self.assertEqual(budget_forecast.daily([], END_THU, late).budget, 0.0)

    def test_spend_today_counts_toward_today_and_not_toward_the_budget(self):
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 7.0)]
        # why: under the ceiling, so a double-counted $7 shows as an $8 budget in place of $15
        d = budget_forecast.daily(rows, EVENING, api_pace.Reading(30.0, OWNER.at))
        self.assertEqual((d.spent, d.left, d.budget), (7.0, 23.0, 15.0))

    def test_over_todays_budget_refuses_and_a_new_day_admits(self):
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 7.0)]
        today = api_pace.admit(EVENING, OWNER, rows, api_pace.Caps(19.0, 200.0))
        self.assertEqual(today.action, api_pace.REFUSE)
        self.assertIn("today's $25.00 budget", today.reason)
        self.assertEqual(api_pace.admit(EVENING, OWNER, rows, api_pace.Caps(18.0, 200.0)).action, api_pace.LAUNCH)
        morning = datetime(2026, 12, 20, 8, 0, tzinfo=TZ)
        self.assertEqual(api_pace.admit(morning, OWNER, rows, api_pace.Caps(19.0, 200.0)).action, api_pace.LAUNCH)

    def test_a_total_cap_of_8_counts_todays_spend_only(self):
        # why: the 11:20 refusal compared --total-cap 8 with the $132.10 lifetime ledger; yesterday's spend is not today's
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 30.0)]
        morning = datetime(2026, 12, 20, 8, 0, tzinfo=TZ)
        self.assertEqual(api_pace.admit(morning, OWNER, rows, api_pace.Caps(2.5, 8.0)).action, api_pace.LAUNCH)
        rows.append(end(datetime(2026, 12, 20, 7, 0, tzinfo=TZ), 6.0))
        late = api_pace.admit(morning, OWNER, rows, api_pace.Caps(2.5, 8.0))
        self.assertEqual(late.action, api_pace.REFUSE)
        self.assertIn("$8.00 total cap", late.reason)

    def test_the_reserve_and_a_stale_reading_refuse_a_launch(self):
        low = api_pace.Reading(20.0, NOON_THU - timedelta(hours=2))
        self.assertIn("floor", api_pace.admit(NOON_THU - timedelta(hours=1), low, [], api_pace.Caps(8.0, 200.0)).reason)
        stale = api_pace.admit(OWNER.at + timedelta(hours=25), OWNER, [], api_pace.Caps(1.0, 200.0))
        self.assertEqual((stale.action, stale.balance), (api_pace.REFUSE, None))

    def test_the_desk_tick_holds_when_the_cap_passes_todays_budget(self):
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 3.0)]
        d = decide(EVENING, OWNER, rows, job(23.0), [])
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("today's", d.reason)

    def test_the_desk_tick_and_the_launcher_test_the_same_total_cap(self):
        # why: a queued job runs with the launcher's default --total-cap; a LAUNCH from decide() must not be refused by admit()
        rows = [end(datetime(2026, 12, 20, 7, 0, tzinfo=TZ), 1.0)]
        morning = datetime(2026, 12, 20, 8, 0, tzinfo=TZ)
        for cap_env, budget in (("200", 2.5), ("3", 2.5), ("3", 1.5)):
            with self.subTest(cap=cap_env, budget=budget), patch.dict(os.environ, {"API_JOBS_TOTAL_CAP": cap_env}):
                tick = decide(morning, OWNER, rows, job(budget), [])
                hand = api_pace.admit(morning, OWNER, rows, api_pace.Caps(budget, api_pace.default_total_cap()))
                self.assertEqual(tick.action == api_pace.LAUNCH, hand.action == api_pace.LAUNCH)
        with patch.dict(os.environ, {"API_JOBS_TOTAL_CAP": "3"}):
            self.assertIn("$3.00 total cap", decide(morning, OWNER, rows, job(2.5), []).reason)

    def test_usage_line_shows_today_budget_and_left(self):
        rows = [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 2.0)]
        self.assertEqual(api_pace.usage_line(EVENING, OWNER, rows), "API: $2.00 today of $25.00 · $59.48 left")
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
        self.put("02-b.json", {"name": "b", "budget": 3, "prompt_file": str(self.prompt), "runner": "api"})
        self.put(
            "01-a.json",
            {"name": "a", "budget": 4, "prompt_file": str(self.prompt), "agent": "repo-auditor", "runner": "api"},
        )
        head, skipped = api_pace.next_job(self.base, lambda n: False)
        self.assertEqual((head.name, head.budget, skipped), ("a", 4.0, ()))
        self.assertEqual(head.args[-2:], ("--agent", "repo-auditor"))

    def test_bad_queue_files_are_refused_with_a_reason(self):
        good = {"name": "a", "budget": 4, "prompt_file": str(self.prompt), "runner": "api"}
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
        head, skipped = api_pace.next_job(self.base, lambda n: True)
        self.assertIsNone(head)
        self.assertIn("a: unreadable", skipped[0].text().replace("01-a", "a"))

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

    def test_a_tick_moves_the_head_starts_it_and_logs_both_lines(self):
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt), "runner": "api"})
        log = self.base / "log.tsv"
        d = api_pace.tick(DAY1, log, self.base, READING, deps([sys.executable, "-c", "pass"]))
        self.assertEqual(d.action, api_pace.LAUNCH)
        self.assertFalse((self.base / "queue" / "01-a.json").exists())
        self.assertTrue((self.base / "queue" / "launched" / "01-a.json").exists())
        lines = log.read_text().splitlines()
        self.assertEqual(lines[0].split("\t")[1:3], ["pace", "launch"])
        self.assertEqual(launch_log.parse(lines[1]).pool, "api")

    def test_a_tick_over_todays_budget_logs_the_hold_and_leaves_the_queue(self):
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt), "runner": "api"})
        log = self.base / "log.tsv"
        launch_log.append(log, end(DAY1 - timedelta(minutes=30), 22.0))
        d = api_pace.tick(DAY1, log, self.base, READING, deps([sys.executable, "-c", "pass"]))
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertTrue((self.base / "queue" / "01-a.json").exists())
        self.assertEqual(log.read_text().splitlines()[-1].split("\t")[1:3], ["pace", "hold"])

    def test_a_launcher_that_cannot_start_logs_a_hold(self):
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt), "runner": "api"})
        log = self.base / "log.tsv"
        d = api_pace.tick(DAY1, log, self.base, READING, deps([str(self.base / "no-such-launcher")]))
        self.assertEqual(d.action, api_pace.HOLD)
        self.assertIn("launch failed", d.reason)
        self.assertEqual([ln.split("\t")[2] for ln in log.read_text().splitlines()], ["launch", "hold"])
        self.assertTrue((self.base / "queue" / "01-a.json").exists())
        self.assertFalse((self.base / "queue" / "launched" / "01-a.json").exists())
        self.assertEqual(api_pace.running_jobs(self.base, DAY1), [])

    def tick_with(self, code: str) -> tuple[api_pace.Decision, list[str]]:
        self.put("01-a.json", {"name": "a", "budget": 4, "prompt_file": str(self.prompt), "runner": "api"})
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
        for running in ("j1", "j2"):
            (self.base / running).mkdir()
            (self.base / running / "result.json").write_text(
                json.dumps({"name": running, "status": "running", "started": now.isoformat(), "budget": 1.0})
            )
        launched = self.base / "queue" / "launched"
        launched.mkdir(parents=True)
        (launched / "01-x.json").write_text(json.dumps({"name": "mine", "budget": 1.0}))
        env = {"HART_API_BALANCE": str(self.base / "bal.toml"), "HART_LAUNCH_LOG": str(self.base / "log.tsv"),
               "HART_API_JOBS_DIR": str(self.base)}  # fmt: skip
        with patch.dict(os.environ, env), around(now):
            budget_forecast.save_balance(budget_forecast.balance_path(), api_pace.Reading(61.91, now))
            refused = api_pace.check_launch(1.0, 8.0, "hand", now, False)
            self.assertEqual(refused.action, api_pace.REFUSE)
            self.assertIn("at most 2 jobs at once; running: j1, j2, 01-x", refused.reason)
            (self.base / "j1" / "result.json").write_text(
                json.dumps({"name": "j1", "status": "success", "started": now.isoformat()})
            )
            self.assertEqual(api_pace.check_launch(1.0, 8.0, "mine", now, False).action, api_pace.LAUNCH)
            self.assertEqual(
                api_pace.check_launch(1.0, 8.0, "hand", now, False).action, api_pace.REFUSE
            )  # why: j2 and 01-x still run

    def test_a_running_job_counts_its_cap_against_the_day_in_the_tick_and_in_a_hand_launch(self) -> None:
        # why: Relief review of #2978: with no End row yet, a running job spent $0 as far as the day's budget knew
        a = api_pace.Job("b", 10.0, ("--name", "b"), Path("/q/02-b.json"))
        free = api_pace.QueueState(["a"], go, lambda: (a, ()))
        held = api_pace.QueueState(["a"], go, lambda: (a, ()), committed=20.0)
        self.assertEqual(api_pace.decide(DAY1, READING, [], free).action, api_pace.LAUNCH)
        d = api_pace.decide(DAY1, READING, [], held)
        self.assertEqual((d.action, d.job), (api_pace.HOLD, "b"))
        self.assertIn("$20.00 for the jobs running", d.reason)
        self.assertIn("budget", d.reason)
        now = datetime.now().astimezone()
        (self.base / "a").mkdir()
        (self.base / "a" / "result.json").write_text(
            json.dumps({"name": "a", "status": "running", "started": now.isoformat(), "budget": 20.0})
        )
        env = {"HART_API_BALANCE": str(self.base / "bal.toml"), "HART_LAUNCH_LOG": str(self.base / "log.tsv"),
               "HART_API_JOBS_DIR": str(self.base)}  # fmt: skip
        with patch.dict(os.environ, env), around(now):
            budget_forecast.save_balance(budget_forecast.balance_path(), api_pace.Reading(40.0, now))
            refused = api_pace.check_launch(10.0, 200.0, "hand", now, False)
            self.assertEqual(refused.action, api_pace.REFUSE)
            self.assertIn("$20.00 for the jobs running", refused.reason)
            self.assertEqual(api_pace.check_launch(2.0, 200.0, "hand", now, False).action, api_pace.LAUNCH)

    def test_a_just_launched_queue_job_counts_once_not_twice(self) -> None:
        now = datetime.now().astimezone()
        (self.base / "a").mkdir()
        (self.base / "a" / "result.json").write_text(
            json.dumps({"name": "a", "status": "running", "started": now.isoformat(), "budget": 3.0})
        )
        launched = self.base / "queue" / "launched"
        launched.mkdir(parents=True)
        (launched / "01-a.json").write_text(json.dumps({"name": "a", "budget": 3.0}))
        self.assertEqual(["a"], api_pace.running_jobs(self.base, now))
        self.assertEqual({"a": 3.0}, api_pace._running(self.base, now))
        (launched / "02-b.json").write_text(json.dumps({"name": "b", "budget": 4.0}))
        self.assertEqual({"a": 3.0, "02-b": 4.0}, api_pace._running(self.base, now))

    def test_two_running_jobs_of_one_name_count_twice(self) -> None:
        # why: Relief review: running jobs were keyed by name, so a second job with the same name hid behind the first
        now = datetime.now().astimezone()
        for jid in ("20261221-a", "20261221-b"):
            (self.base / jid).mkdir()
            (self.base / jid / "result.json").write_text(
                json.dumps({"name": "dup", "status": "running", "started": now.isoformat(), "budget": 3.0})
            )
        self.assertEqual({"20261221-a": 3.0, "20261221-b": 3.0}, api_pace._running(self.base, now))
        launched = self.base / "queue" / "launched"
        launched.mkdir(parents=True)
        (launched / "01-dup.json").write_text(json.dumps({"name": "dup", "budget": 3.0}))
        self.assertEqual(
            2, len(api_pace._running(self.base, now))
        )  # why: the launched file is the same job, not a third

    def test_a_just_launched_job_of_a_running_jobs_name_counts_as_a_second_job(self) -> None:
        # why: Relief round 2: the launched file has no result.json yet, and the older job of its name must not stand in
        now = datetime.now().astimezone()
        (self.base / "old-dup").mkdir()
        (self.base / "old-dup" / "result.json").write_text(
            json.dumps(
                {
                    "name": "dup",
                    "status": "running",
                    "started": (now - timedelta(minutes=5)).isoformat(),
                    "budget": 20.0,
                }
            )
        )
        launched = self.base / "queue" / "launched"
        launched.mkdir(parents=True)
        (launched / "01-dup.json").write_text(json.dumps({"name": "dup", "budget": 20.0}))
        self.assertEqual({"old-dup": 20.0, "01-dup": 20.0}, api_pace._running(self.base, now))
        (self.base / "new-dup").mkdir()
        (self.base / "new-dup" / "result.json").write_text(
            json.dumps(
                {
                    "name": "dup",
                    "status": "running",
                    "started": (now + timedelta(seconds=3)).isoformat(),
                    "budget": 20.0,
                }
            )
        )
        self.assertEqual({"old-dup": 20.0, "new-dup": 20.0}, api_pace._running(self.base, now))  # why: now paired

    def test_a_job_that_ended_inside_the_starting_window_is_not_counted_again_from_its_launched_file(self) -> None:
        # why: Relief follow-up: its $3 is an End row; the launched/ file must not add its $20 cap or hold a slot
        now = datetime.now().astimezone()
        (self.base / "done").mkdir()
        (self.base / "done" / "result.json").write_text(
            json.dumps({"name": "big", "status": "success", "started": now.isoformat(), "budget": 20.0})
        )
        launched = self.base / "queue" / "launched"
        launched.mkdir(parents=True)
        (launched / "01-big.json").write_text(json.dumps({"name": "big", "budget": 20.0}))
        self.assertEqual({}, api_pace._running(self.base, now))
        (launched / "02-big.json").write_text(json.dumps({"name": "big", "budget": 20.0}))
        self.assertEqual(["02-big"], list(api_pace._running(self.base, now)))  # why: one result pairs with one file

    def test_an_older_launched_file_whose_job_ended_does_not_take_a_later_jobs_running_result(self) -> None:
        # why: Relief follow-up on #3000: 01-big (moved 10 min ago, ended) and 02-big (moved 5 min ago, running)
        now = datetime.now().astimezone()
        for name, status, ago in (("a", "success", 9), ("b", "running", 4)):
            (self.base / name).mkdir()
            started = (now - timedelta(minutes=ago)).isoformat()
            (self.base / name / "result.json").write_text(
                json.dumps({"name": "big", "status": status, "started": started, "budget": 20.0})
            )
        launched = self.base / "queue" / "launched"
        launched.mkdir(parents=True)
        for stem, ago in (("01-big", 10), ("02-big", 5)):
            item = launched / f"{stem}.json"
            item.write_text(json.dumps({"name": "big", "budget": 20.0}))
            os.utime(item, ((now - timedelta(minutes=ago)).timestamp(),) * 2)
        self.assertEqual({"b": 20.0}, api_pace._running(self.base, now))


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
            (
                "over today's budget",
                (EVENING, OWNER, [end(datetime(2026, 12, 19, 15, 0, tzinfo=TZ), 3.0)], job(23.0), []),
            ),
            ("stale", (START + timedelta(hours=25), READING, [], job(), [])),
            ("running", (DAY1, READING, [], job(), ["audit1", "audit2"])),
            ("floor", (NOON_THU - timedelta(hours=1), reserve, [], job(8.0), [])),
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
            ("running", DAY1, READING, [], ["audit1", "audit2"]),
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
        path.write_text(
            json.dumps({"name": stem, "budget": 2, "prompt_file": str(self.prompt), "runner": "api", **extra})
        )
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

    def test_an_unreadable_file_before_a_ready_one_is_named_and_the_next_launches(self):
        self.put("01-a", hold=True)
        (self.base / "queue" / "02-bad.json").write_text("{not json")
        self.put("03-c")
        d = self.tick()
        self.assertEqual((d.action, d.job), (api_pace.LAUNCH, "c"))
        self.assertIn("02-bad: unreadable", d.reason)
        self.assertTrue(self.marker.exists())

    def test_only_unreadable_files_leave_the_queue_idle_and_named(self):
        (self.base / "queue" / "02-bad.json").write_text("{not json")
        d = self.tick()
        self.assertEqual(d.action, api_pace.IDLE)
        self.assertIn("02-bad: unreadable", d.reason)

    def test_the_queue_takes_only_api_jobs_and_names_the_others(self):
        self.put("01-a", runner="cloud")
        self.put("02-b", runner="mac")
        path = self.base / "queue" / "03-c.json"
        path.write_text(json.dumps({"name": "c", "budget": 2, "prompt_file": str(self.prompt)}))
        self.put("04-d")
        d = self.tick()
        self.assertEqual((d.action, d.job), (api_pace.LAUNCH, "d"))
        self.assertIn("a: runner is cloud, the queue takes only api", d.reason)
        self.assertIn("b: runner is mac", d.reason)
        self.assertEqual(self.queued(), ["01-a.json", "02-b.json", "03-c.json"])
        self.assertIn("c: no runner line", api_pace.next_job(self.base, lambda n: True)[1][2].text())

    def test_no_job_without_an_api_runner_ever_launches(self):
        self.put("01-a", runner="cloud")
        self.assertEqual(self.tick().action, api_pace.IDLE)
        self.assertFalse(self.marker.exists())

    def test_runner_is_checked_and_never_reaches_the_launcher(self):
        with self.assertRaises(ValueError):
            api_pace.parse_job(self.put("01-a", runner=5))
        job = api_pace.parse_job(self.put("01-a", runner="api"))
        self.assertNotIn("--runner", job.args)

    def test_hold_and_release_set_and_clear_the_hold_in_the_named_file(self):
        self.put("01-a")
        self.put("02-b")
        self.assertEqual(api_pace.set_hold(self.base, "a", True), "01-a.json: held")
        self.assertTrue(json.loads((self.base / "queue" / "01-a.json").read_text())["hold"])
        self.assertEqual(self.tick().job, "b")
        self.assertEqual(api_pace.set_hold(self.base, "01-a", False), "01-a.json: released")
        self.assertNotIn("hold", json.loads((self.base / "queue" / "01-a.json").read_text()))
        self.assertEqual(api_pace.parse_job(self.base / "queue" / "01-a.json").hold, False)
        for name in ("nope", "b-typo"):
            with self.assertRaises(ValueError):
                api_pace.set_hold(self.base, name, True)

    def test_hold_and_release_from_the_command_line(self):
        self.put("01-a")
        env = {"HART_API_JOBS_DIR": str(self.base)}
        out = io.StringIO()
        with patch.dict(os.environ, env), contextlib.redirect_stdout(out):
            self.assertEqual(api_pace.main(["--hold", "a"]), 0)
            self.assertIn("held", out.getvalue())
            self.assertEqual(api_pace.parse_job(self.base / "queue" / "01-a.json").hold, True)
            self.assertEqual(api_pace.main(["--release", "a"]), 0)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(api_pace.main(["--hold", "missing"]), 2)
                with self.assertRaises(SystemExit):
                    api_pace.main(["--hold", "a", "--tick"])

    def test_after_and_hold_are_checked_and_never_reach_the_launcher(self):
        for bad in ({"after": 101}, {"after": [True]}, {"after": ["101"]}, {"after": [0]}, {"hold": "yes"}):
            path = self.put("01-a", **bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                api_pace.parse_job(path)
        job = api_pace.parse_job(self.put("01-a", after=[5], hold=False, agent="tool-fixer"))
        self.assertEqual((job.after, job.hold), ((5,), False))
        self.assertNotIn("--after", job.args)
        self.assertNotIn("--hold", job.args)

    def test_three_ticks_in_a_row_launch_two_jobs_and_hold_the_third(self):
        self.put("01-a")
        self.put("02-b")
        self.put("03-c")
        env = {"HART_API_BALANCE": str(self.base / "bal.toml"), "HART_LAUNCH_LOG": str(self.log),
               "HART_API_JOBS_DIR": str(self.base)}  # fmt: skip
        now = datetime.now().astimezone()
        stand_in = deps(self.launcher)
        with patch.dict(os.environ, env), patch.object(api_pace, "Deps", lambda: stand_in), around(now):
            budget_forecast.save_balance(budget_forecast.balance_path(), api_pace.Reading(61.91, now))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(api_pace.main(["--tick"]), 0)
            second = api_pace.tick(now, self.log, self.base, api_pace.reading_now(now), stand_in)
            third = api_pace.tick(now, self.log, self.base, api_pace.reading_now(now), stand_in)
        self.assertEqual((second.action, second.job), (api_pace.LAUNCH, "b"))
        self.assertEqual(third.action, api_pace.HOLD)
        self.assertIn("at most 2 jobs at once", third.reason)
        self.assertEqual(self.queued(), ["03-c.json"])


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
