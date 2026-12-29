from __future__ import annotations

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

hartlib.root.use("factory/agent", "factory/status")
import budget_forecast  # noqa: E402
import build  # noqa: E402
import capacity  # noqa: E402
import launch_log  # noqa: E402
import pool_lines  # noqa: E402

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
RESET = int((NOW + timedelta(days=3)).timestamp())
PAST = int((NOW - timedelta(hours=1)).timestamp())
USAGE = ".cache/hart/usage"


def stamp(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).isoformat()


def mac(load1: float = 1.0) -> capacity.Snapshot:
    return capacity.Snapshot(8, load1, load1, 0, 8, 1, 0)


def box(state: str = "up", busy: int = 0) -> capacity.Remote:
    return capacity.Remote(state, 2, busy, 16, "box.example")


class Home(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        # why: only the made-up HOME is read, so no HART_ path of this host counts
        kept = {k: v for k, v in os.environ.items() if not k.startswith(("HART_", "WIN_RUN_", "API_JOBS_"))}
        env = mock.patch.dict(os.environ, kept | {"HOME": str(self.home)}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        for name, value in (("RESERVE_UNTIL", "2027-01-20T12:00"), ("USE_ALL_BY", "2027-01-20T19:00")):
            pinned = mock.patch.object(budget_forecast, name, value)
            pinned.start()
            self.addCleanup(pinned.stop)
        asked = mock.patch.object(pool_lines.engineer, "ask", return_value=None)
        self.ask = asked.start()
        self.addCleanup(asked.stop)

    def put(self, rel: str, text: str) -> None:
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def save(self, percent: float, hours: float, reset: int = RESET) -> None:
        seen = int((NOW - timedelta(hours=hours)).timestamp())
        window = {"percent": percent, "resets_at": reset, "observed_at": seen}
        self.put(".cache/hart/statusline/plan-usage.json", json.dumps({"seven_day": window}))

    def lines(self, snapshot=mac, remote=box) -> dict[str, str]:
        return dict(line.split(": ", 1) for line in pool_lines.lines(snapshot, remote, NOW))

    def starts(self, pool: str, *starts: str) -> str:
        line = self.lines()[pool]
        self.assertTrue(line.startswith(starts), line)
        return line


class Slots(Home):
    def test_the_mac_and_windows_say_free_or_busy_with_their_own_reasons(self) -> None:
        got = self.lines()
        self.assertTrue(got["mac"].startswith("free: agents: 8 light or 7 editing free"), got["mac"])
        self.assertTrue(got["windows"].startswith("free: 2 of 2 remote slot(s) free"), got["windows"])
        got = self.lines(lambda: mac(9.0), lambda: box(busy=2))
        self.assertTrue(got["mac"].startswith("busy: ") and got["windows"].startswith("busy: "), got)

    def test_a_box_that_cannot_be_used_is_blocked_and_an_unset_one_has_no_reading(self) -> None:
        for state, want in (("operating", "blocked: the operating flag"), ("unreachable", "blocked: box.example did")):
            line = self.lines(remote=lambda state=state: box(state))["windows"]
            self.assertTrue(line.startswith(want), line)
        self.assertTrue(self.lines(remote=lambda: box("unset"))["windows"].startswith("no reading: HART_WIN_SSH"))

    def test_the_windows_line_gives_the_editing_places_and_the_last_line_of_can_heavy_does_not(self) -> None:
        for state in ("up", "operating"):
            line = self.lines(remote=lambda state=state: box(state))["windows"]
            self.assertIn("; 2 editing places, use not known; read ", line)
            self.assertNotIn("editing places", box(state).line())

    def test_nothing_probes_windows_while_the_flag_is_set(self) -> None:
        self.put(".hart_operating", "by=agent\ntask=x\n")
        with (
            mock.patch.object(capacity, "host_setting", return_value="22"),
            mock.patch.object(capacity.socket, "create_connection") as connect,
        ):
            line = self.lines(remote=capacity.remote_snapshot)["windows"]
        connect.assert_not_called()
        self.assertTrue(line.startswith("blocked: ") and line.endswith("not probed"), line)


class Plan(Home):
    def test_missing_fresh_stale_full_and_past_its_reset(self) -> None:
        self.starts("claude plan", "no reading: no session has reported")
        self.save(20, 0.1)
        self.assertIn("seen 6 min ago", self.starts("claude plan", "free: week 20%"))
        self.save(20, 3)
        self.assertIn("seen 3 h ago", self.starts("claude plan", "no reading: week 20%"))
        self.save(100, 3)
        self.starts("claude plan", "blocked: week 100%")
        self.save(100, 3, PAST)
        self.starts("claude plan", "no reading: ")


class Api(Home):
    def balance(self, dollars: float, hours: float) -> None:
        at = NOW - timedelta(hours=hours)
        budget_forecast.save_balance(budget_forecast.balance_path(), budget_forecast.Reading(dollars, at))

    def running(self, name: str, budget: float) -> None:
        job = {"name": name, "status": "running", "started": stamp(0.5), "budget": budget}
        self.put(f".cache/hart/api-jobs/{name}/result.json", json.dumps(job))

    def test_missing_fresh_and_stale(self) -> None:
        self.starts("api", "no reading: no API balance set")
        self.balance(60, 3)
        line = self.starts("api", "free: $0.00 today of $25.00 · $60.00 left")
        self.assertIn("$60.00 typed by hand Sat 12-26 09:00 (3 h ago), less the $0.00 the launcher logged", line)
        spent = launch_log.End(NOW - timedelta(hours=1), "api", 5.0, "L", "job", 4.5, 1, 1, "ok")
        launch_log.append(launch_log.log_path(), spent)
        self.assertIn("less the $4.50 the launcher logged since then", self.starts("api", "free: $4.50 today"))
        self.balance(60, 24 * 8)
        self.assertIn("8 days old, set a new one: make api-pace BALANCE=<dollars>", self.starts("api", "free: "))
        self.balance(60, -2)
        self.starts("api", "blocked: balance reading of")

    def test_a_launch_log_line_it_cannot_read_blocks(self) -> None:
        self.balance(60, 3)
        self.put(".cache/hart/launch-log.tsv", "damaged\n")
        self.starts("api", "blocked: 1 line(s) of the launch log")

    def test_the_daily_budget_and_the_reserve_block_it(self) -> None:
        self.balance(15, 1)
        self.starts("api", "blocked: no room in today's budget")
        self.balance(60, 3)
        spent = launch_log.End(NOW - timedelta(hours=1), "api", 25.0, "L", "job", 25.0, 1, 1, "ok")
        launch_log.append(launch_log.log_path(), spent)
        self.starts("api", "blocked: no room in today's budget")

    def test_two_running_jobs_make_it_busy_and_their_caps_count(self) -> None:
        self.balance(60, 3)
        self.running("a", 5)
        self.starts("api", "free: ")
        self.running("b", 5)
        self.assertIn("2 job(s) running", self.starts("api", "busy: "))
        self.running("b", 20)
        self.starts("api", "blocked: no room")


class Meters(Home):
    def codex(self, percent: float, hours: float, reset: int = RESET) -> None:
        limits = {"secondary": {"used_percent": percent, "resets_at": reset}}
        self.put(".codex/sessions/a.jsonl", json.dumps({"timestamp": stamp(hours), "rate_limits": limits}) + "\n")

    def grok(self, percent: float, hours: float) -> None:
        saved = {"used_percent": percent, "checked_at": stamp(hours), "resets_on": "2027-01-10"}
        self.put(f"{USAGE}/cursor.json", json.dumps(saved))

    def test_codex_missing_fresh_stale_full_and_past_its_reset(self) -> None:
        self.starts("codex", "no reading: no Codex session log")
        self.codex(20, 5)
        self.assertTrue(self.starts("codex", "free: 20% used").endswith("read 5 h ago"))
        self.codex(20, 49)
        self.starts("codex", "no reading: the last one is over 48 h old")
        self.codex(100, 49)
        self.starts("codex", "blocked: 100% used")
        self.codex(20, 5, PAST)
        self.starts("codex", "no reading: the last one is past its weekly reset")

    def test_codex_shows_the_newer_of_the_log_and_the_owners_reading(self) -> None:
        self.codex(20, 60)
        saved = {"weekly_used_percent": 31, "weekly_resets_at": RESET, "checked_at": stamp(2)}
        self.put(f"{USAGE}/codex.json", json.dumps(saved))
        self.assertTrue(self.starts("codex", "free: 31% used").endswith("read 2 h ago"))

    def test_grok_missing_fresh_stale_and_full(self) -> None:
        self.starts("grok", "no reading: no usage file")
        self.grok(40, 5)
        self.assertTrue(self.starts("grok", "free: 40% used").endswith("read 5 h ago"))
        self.grok(40, 49)
        self.assertTrue(self.starts("grok", "no reading: the last one is over 48 h old").endswith("read 49 h ago"))
        self.grok(100, 5)
        self.starts("grok", "blocked: 100% used")

    def test_the_portal_reads_both_usage_files_from_the_cache_folder(self) -> None:
        saved = {"used_percent": 40, "checked_at": stamp(5), "resets_on": "2027-01-10"}
        self.put(f"{USAGE}/cursor.json", json.dumps(saved))
        with (
            mock.patch.object(pool_lines.headquarters, "cursor_pool") as grok,
            mock.patch.object(pool_lines.headquarters, "codex_pool") as codex,
        ):
            grok.return_value = codex.return_value = None
            pool_lines.headquarters.build(NOW, "HEAD", lambda *a: "", lambda p: "", lambda p: False)
        self.assertEqual(grok.call_args.args[0], self.home / USAGE / "cursor.json")
        self.assertEqual(codex.call_args.args[2], self.home / USAGE / "codex.json")


def note(hours: float, jobs: str = "none") -> dict[str, object]:
    return {"body": f"Context: 5%\nOpen jobs: {jobs}\n", "updatedAt": stamp(hours)}


def said(hours: float, body: str) -> dict[str, object]:
    return {"author": {"login": "lnevo"}, "body": body, "createdAt": stamp(hours), "updatedAt": stamp(hours)}


class Cloud(Home):
    ONE, TWO = "Cloud Engineer 1", "Cloud Engineer 2"

    def test_an_idle_engineer_makes_it_free_and_each_ones_last_word_has_its_age(self) -> None:
        self.starts("cloud", "no reading: GitHub was not read")
        job = [said(2, f"JOB 9 BRIEF: {self.TWO}: x"), said(1, f"ACK JOB 9, {self.TWO}")]
        self.ask.return_value = (job, {self.ONE: note(7), self.TWO: note(8), "Windows Engineer": note(1)})
        line = self.starts("cloud", f"free: idle: {self.ONE} (last word 7 h ago); with a job: {self.TWO} (JOB 9, last ")
        self.assertIn("word 60 min ago); not sure: Cloud Engineer 3 (its notes were not read); from their notes", line)
        self.assertNotIn("Windows", line)

    def test_no_idle_one_is_busy_and_unclear_notes_are_no_reading(self) -> None:
        self.ask.return_value = ([said(2, f"JOB 9 BRIEF: {self.TWO}: x")], {self.TWO: note(8)})
        self.starts("cloud", "busy: with a job: Cloud Engineer 2 (JOB 9")
        self.ask.return_value = ([], {self.TWO: note(1, "JOB 9")})
        self.starts("cloud", "no reading: not sure: ")


class Advice(Home):
    def advice(self, kind: str, snapshot=mac, remote=box) -> str:
        return "\n".join(pool_lines.advice(kind, snapshot, remote, NOW))

    def picks(self, kind: str, snapshot=mac, remote=box) -> list[str]:
        first, second = self.advice(kind, snapshot, remote).splitlines()[:2]
        return [first.split(": ")[1], second.split(": ")[1]]

    def fill(self) -> None:
        self.ask.return_value = ([], {"Cloud Engineer 1": note(1)})
        budget_forecast.save_balance(
            budget_forecast.balance_path(), budget_forecast.Reading(60, NOW - timedelta(hours=1))
        )
        limits = {"secondary": {"used_percent": 1, "resets_at": RESET}}
        self.put(".codex/sessions/a.jsonl", json.dumps({"timestamp": stamp(1), "rate_limits": limits}) + "\n")
        self.put(
            f"{USAGE}/cursor.json",
            json.dumps({"used_percent": 1, "checked_at": stamp(1), "resets_on": "2027-01-10"}),
        )

    def test_each_kind_has_its_pools_and_the_plan_line_moves_edits_to_the_api(self) -> None:
        self.fill()
        self.save(20, 0.1)
        self.assertEqual(self.picks("edit"), ["cloud", "windows"])
        self.assertEqual(self.picks("review"), ["codex", "grok"])
        self.assertEqual(self.picks("measure"), ["grok", "codex"])
        self.assertEqual(self.picks("heavy"), ["windows", "mac"])
        self.save(70, 0.1)
        self.assertEqual(self.picks("edit"), ["api", "cloud"])
        self.assertIn("the Claude plan week is 22.0 points over its line", self.advice("edit"))
        self.assertEqual(self.picks("heavy"), ["windows", "mac"])
        self.save(100, 0.1)
        self.assertEqual(self.picks("edit"), ["api", "none free now"])

    def test_the_outside_crew_never_gets_an_edit_or_a_heavy_test(self) -> None:
        for kind in ("edit", "heavy"):
            self.assertFalse({"codex", "grok"} & set(pool_lines.SUITS[kind]))

    def test_nothing_free_is_said_with_each_state(self) -> None:
        got = self.advice("heavy", lambda: mac(9.0), lambda: box("operating"))
        self.assertIn("heavy: none free now", got)
        self.assertIn("passed over: windows blocked (the operating flag is set), mac busy (heavy slots free: 0)", got)


class Public(Home):
    def rows(self, snapshot=mac, remote=box) -> dict[str, tuple]:
        found = pool_lines.rows(snapshot, remote, NOW)
        return {r["name"]: (r["state"], r["why"], r["age_min"]) for r in found}

    def test_the_rows_name_no_host_path_or_command(self) -> None:
        for state, want in (
            ("up", ("free", "2 of 2 job slots free", 0)),
            ("operating", ("blocked", "the operating flag is set", 0)),
            ("unreachable", ("blocked", "it did not answer", 0)),
            ("unset", ("no reading", "not set up", None)),
        ):
            with self.subTest(state=state):
                self.assertEqual(self.rows(remote=lambda state=state: box(state))["windows"], want)
        self.assertEqual(self.rows()["api"], ("no reading", "", None))
        budget_forecast.save_balance(
            budget_forecast.balance_path(), budget_forecast.Reading(60, NOW - timedelta(days=8))
        )
        self.assertEqual(self.rows()["api"], ("free", "$0.00 of $25.00 spent today, 0 jobs running", 8 * 24 * 60))
        self.put(".cache/hart/launch-log.tsv", "damaged\n")
        text = json.dumps(self.rows(remote=lambda: box("unreachable")))
        for secret in ("box.example", str(self.home), "make ", "HART_"):
            self.assertNotIn(secret, text)

    def test_one_pool_can_be_read_alone(self) -> None:
        def unread() -> capacity.Snapshot:
            self.fail("the Mac was read for another pool")

        self.assertEqual([r["name"] for r in pool_lines.rows(unread, box, NOW, "windows")], ["windows"])

    def test_a_pool_that_cannot_be_read_says_so_and_the_others_go_on(self) -> None:
        def broken() -> capacity.Remote:
            raise ImportError("box.example at 192.0.2.7, /Users/someone")

        got = self.rows(remote=broken)
        for secret in ("box.example", "192.0.2.7", "/Users/"):
            self.assertNotIn(secret, json.dumps(got))
        self.assertEqual(got["windows"], ("no reading", "its source could not be read", None))
        self.assertEqual(got["mac"], ("free", "8 light or 7 editing agents free, 1 heavy jobs free", 0))

    def test_a_plan_file_with_a_damaged_number_is_no_reading(self) -> None:
        good = {"percent": "1", "resets_at": str(RESET), "observed_at": str(PAST)}
        for key, value in (
            ("observed_at", '"x"'),
            ("observed_at", "1e999"),
            ("observed_at", "NaN"),
            ("percent", "NaN"),
        ):
            for reset in (RESET, 1):
                with self.subTest(key=key, value=value, reset=reset):
                    window = good | {"resets_at": str(reset), key: value}
                    body = ", ".join(f'"{k}": {v}' for k, v in window.items())
                    self.put(".cache/hart/statusline/plan-usage.json", f'{{"five_hour": {{{body}}}}}')
                    got = self.rows()
                    self.assertEqual(got["claude plan"], ("no reading", "its source could not be read", None))
                    self.assertEqual(got["mac"][0], "free")


class Failures(Home):
    def test_one_failing_pool_does_not_stop_the_others(self) -> None:
        self.put(f"{USAGE}/cursor.json", "not json")
        self.put(".cache/hart/statusline/plan-usage.json", '{"five_hour": {"percent": "x"}}')

        def broken() -> capacity.Snapshot:
            raise OSError("no load average")

        got = self.lines(broken)
        self.assertEqual(tuple(got), build.POOLS)
        self.assertEqual(got["mac"], "no reading: its source could not be read (OSError)")
        for pool in ("claude plan", "grok"):
            self.assertTrue(got[pool].startswith("no reading: its source could not be read"), got[pool])
        self.assertTrue(got["windows"].startswith("free: "), got["windows"])


if __name__ == "__main__":
    unittest.main()
