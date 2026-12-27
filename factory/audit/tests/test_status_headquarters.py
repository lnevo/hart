from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import build  # noqa: E402
import headquarters  # noqa: E402
import model_pools  # noqa: E402
import statusline_context  # noqa: E402

NOW = datetime(2026, 12, 16, 20, 30, tzinfo=UTC)
RESET = int((NOW + timedelta(days=1)).timestamp())
MANIFEST = """
[[step]]
name = "valid"
cmd = ["python3", "factory/valid.py"]
[[step]]
name = "missing-file"
cmd = ["bash", "factory/missing.sh"]
"""
RULINGS = """
[[ruling]]
id = "R1"
enforcer = ["judgment"]
[[ruling]]
id = "R2"
enforcer = []
[[ruling]]
id = "R3"
enforcer = ["check:valid", "check:missing-file"]
[[ruling]]
id = "R4"
enforcer = ["hook:.claude/hooks/test.py:rule", "test:factory/valid.py::Test"]
[[ruling]]
id = "R5"
enforcer = ["tool:factory/missing.py"]
[[ruling]]
id = "R6"
enforcer = ["check:missing-step"]
[[ruling]]
id = "R7"
enforcer = [" "]
[[withdrawn]]
id = "R8"
"""


SOURCES = {".claude/hooks/test.py": 'RULES = ("rule",)\n', "factory/valid.py": "class Test:\n    pass\n"}


class LocalData(unittest.TestCase):
    def test_rules_count_each_row_once_and_skip_withdrawn(self):
        self.assertEqual(
            headquarters.rules(RULINGS, MANIFEST, SOURCES.__contains__, SOURCES.__getitem__),
            {"count": 5, "ids": ["R2", "R3", "R5", "R6", "R7"]},
        )

    def test_a_deleted_hook_rule_or_test_no_longer_counts_as_an_enforcer(self):
        for path, text in ((".claude/hooks/test.py", "RULES = ()\n"), ("factory/valid.py", "class Other:\n    pass\n")):
            with self.subTest(path=path):
                sources = {**SOURCES, path: text}
                got = headquarters.rules(RULINGS, MANIFEST, sources.__contains__, sources.__getitem__)
                self.assertIn("R4", got["ids"])

    def test_only_completed_pi_stores_supply_an_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(headquarters.pi_tables(root, NOW), {"none": True})
            for prefix, sidecar, minutes in (("pi", True, 20), ("pi", False, 10), ("mac", True, 5)):
                path = root / f"{prefix}-20261216-20{30 - minutes:02}00.xml"
                path.write_text("<layout/>")
                when = NOW.timestamp() - minutes * 60
                os.utime(path, (when, when))
                if sidecar:
                    path.with_suffix(".xml.base").write_text("none")
            self.assertEqual(
                headquarters.pi_tables(root, NOW), {"saved_at": "2026-12-16T20:10:00+00:00", "age_seconds": 1200}
            )

    def test_minute_writer_keeps_available_data_when_one_git_read_fails(self):
        def git(*args):
            self.assertEqual(args[:5], ("log", "-1", "--format=%ct", "HEAD", "--"))
            if args[-1] == headquarters.BACKUPS["sts"]:
                raise subprocess.CalledProcessError(1, "git")
            if args[-1] == headquarters.BACKUPS["operations"]:
                return ""
            return str(int(NOW.timestamp()) - 1)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flag = root / "flag"
            self.assertEqual(headquarters.operating_flag(flag), "clear")
            flag.write_text("task=fixture")
            env = {
                "HART_PULLED_DIR": tmp,
                "HART_OPERATING_FLAG": str(flag),
                "HART_STATUSLINE_DIR": tmp,
                "HART_API_LEDGER": str(root / "missing-ledger.tsv"),
                "HART_LAUNCH_LOG": str(root / "missing-launch-log.tsv"),
                "HART_CURSOR_USAGE": str(root / "missing-usage.json"),
                "HART_CODEX_DIR": str(root / "missing-codex"),
                "HART_CODEX_USAGE": str(root / "missing-codex-usage.json"),
            }
            contents = {headquarters.RULINGS: RULINGS, headquarters.CHECKS: MANIFEST, **SOURCES}
            for path in (*headquarters.BACKUPS.values(), *SOURCES):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text(contents.get(path, ""))
            with (
                patch.dict(os.environ, env),
                patch.object(build, "git", git),
                patch.object(build, "read", side_effect=lambda path, _: contents[path]),
                patch.object(build, "REPO", root),
                patch.object(build.work.events, "now", return_value=NOW),
            ):
                warnings = build.headquarters_json(root, True, [{"name": "mac"}])
            data = json.loads((root / "headquarters.json").read_text())
        self.assertEqual(warnings, ["headquarters.json: sts backup history unavailable"])
        self.assertEqual(data["backup_ages"]["roster"]["age_seconds"], 1)
        self.assertIsNone(data["backup_ages"]["operations"])
        self.assertIsNone(data["backup_ages"]["sts"])
        self.assertEqual(data["backup_ages"]["pi_tables"], {"none": True})
        self.assertEqual(data["pools"], [{"name": "mac"}])
        self.assertEqual(data["operating_flag"], "set")
        self.assertEqual(data["model_pools"], {"claude": None, "grok": None, "codex": None})
        self.assertIsNone(data["api_spend"])
        self.assertIsNone(data["launch_pools"])
        self.assertIn("R3", data["rules_without_enforcer"]["ids"])

    def test_a_deleted_backup_shows_no_save_time(self):
        asked = []
        data, warns = headquarters.build(
            NOW,
            "HEAD",
            lambda *a: asked.append(a) or str(int(NOW.timestamp()) - 5),
            lambda p: {headquarters.RULINGS: RULINGS, headquarters.CHECKS: MANIFEST, **SOURCES}[p],
            lambda p: p != headquarters.BACKUPS["sts"],
        )
        self.assertIsNone(data["backup_ages"]["sts"])
        self.assertEqual(data["backup_ages"]["roster"]["age_seconds"], 5)
        self.assertFalse(any(headquarters.BACKUPS["sts"] in a for a in asked))

    def test_a_missing_pulled_folder_is_a_failed_read_not_none_pulled(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"HART_PULLED_DIR": f"{tmp}/gone"}):
            data, warns = headquarters.build(
                NOW,
                "HEAD",
                lambda *a: str(int(NOW.timestamp()) - 5),
                lambda p: {headquarters.RULINGS: RULINGS, headquarters.CHECKS: MANIFEST, **SOURCES}[p],
                lambda p: True,
            )
        self.assertIsNone(data["backup_ages"]["pi_tables"])
        self.assertIn("headquarters.json: Pi tables backup age unavailable", warns)

    def test_a_failed_pulled_folder_read_keeps_the_warning_not_the_none_pulled_state(self):
        def git(*args):
            if args[0] == "rev-parse":
                raise subprocess.CalledProcessError(1, "git")
            return str(int(NOW.timestamp()) - 5)

        with patch.dict(os.environ, {"HART_PULLED_DIR": ""}):
            data, warns = headquarters.build(
                NOW,
                "HEAD",
                git,
                lambda p: {headquarters.RULINGS: RULINGS, headquarters.CHECKS: MANIFEST, **SOURCES}[p],
                lambda p: True,
            )
        self.assertIsNone(data["backup_ages"]["pi_tables"])
        self.assertIn("headquarters.json: Pi tables backup age unavailable", warns)

    def test_the_portal_build_calls_the_headquarters_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            stubs = {
                "pages": None,
                "cards_and_history": (None, []),
                "summary_json": [],
                "news_json": [],
                "network_and_layout": [],
                "timed_pools": [{"name": "mac"}],
                "headquarters_json": ["from headquarters"],
            }
            with (
                patch.multiple(build, **{k: unittest.mock.MagicMock(return_value=v) for k, v in stubs.items()}),
                patch.object(build.work, "main"),
                patch.object(build, "github_verdict"),
                patch.object(build.gh_gate, "down", return_value=""),
                patch.object(build.work.events, "now", return_value=NOW),
            ):
                warnings = build.build(Path(tmp), from_checkout=True, sample=False)
                build.headquarters_json.assert_called_once_with(Path(tmp) / "data", True, [{"name": "mac"}])
        self.assertEqual(warnings, ["from headquarters"])

    def test_a_late_or_broken_pool_step_gives_no_reading_and_one_warning(self):
        held = threading.Event()
        self.addCleanup(held.set)
        secret = "box.example at 192.0.2.7 in /Users/someone"
        cases = (
            ("over 0.05 s", types.SimpleNamespace(rows=lambda *_a: held.wait(20) and [])),
            ("ModuleNotFoundError", None),
            ("RuntimeError", types.SimpleNamespace(rows=unittest.mock.Mock(side_effect=RuntimeError(secret)))),
        )
        for why, module in cases:
            err = io.StringIO()
            with (
                self.subTest(why=why),
                patch.dict(sys.modules, {"capacity": unittest.mock.MagicMock(), "pool_lines": module}),
                patch.object(build, "POOLS_WAIT", 0.05 if why.startswith("over") else 10),
                contextlib.redirect_stderr(err),
            ):
                rows = build.timed_pools(build.step_timer.Steps("t"))
                self.assertEqual([r["name"] for r in rows], list(build.POOLS))
                self.assertEqual({(r["state"], r["age_min"]) for r in rows}, {("no reading", None)})
                missing = ", ".join(build.POOLS)
                self.assertEqual(err.getvalue().splitlines()[1:], [f"status build: no pool read for {missing}: {why}"])
                self.assertNotIn(secret, json.dumps(rows))

    def test_one_pool_that_hangs_or_fails_leaves_the_others_read(self):
        held = threading.Event()
        self.addCleanup(held.set)

        def rows(_snapshot, _remote, _now, only):
            if only in ("windows", "codex"):
                held.wait(20)
            if only == "api":
                raise RuntimeError("box.example")
            return [{"name": only, "state": "free", "why": "", "age_min": 1}]

        before = set(threading.enumerate())
        began = time.monotonic()
        err = io.StringIO()
        with (
            patch.dict(
                sys.modules, {"capacity": unittest.mock.MagicMock(), "pool_lines": types.SimpleNamespace(rows=rows)}
            ),
            patch.object(build, "POOLS_WAIT", 0.3),
            contextlib.redirect_stderr(err),
        ):
            got = build.timed_pools(build.step_timer.Steps("t"))
        self.assertLess(time.monotonic() - began, 0.5)  # why: two late pools share the one wait
        self.assertEqual([r["name"] for r in got], list(build.POOLS))
        self.assertEqual({r["name"] for r in got if r["state"] == "no reading"}, {"windows", "api", "codex"})
        self.assertEqual(
            err.getvalue().splitlines()[1:],
            ["status build: no pool read for windows, api, codex: RuntimeError, over 0.3 s"],
        )
        late = [th for th in threading.enumerate() if th not in before]
        self.assertTrue(late)
        self.assertTrue(all(th.daemon for th in late))

    def test_a_ps_read_ends_inside_the_pool_wait_so_no_child_outlives_the_build(self):
        import claude_busy

        with patch.object(claude_busy.subprocess, "run") as run:
            claude_busy.read_ps()
        self.assertLess(2 * run.call_args.kwargs["timeout"] + claude_busy.WINDOW, build.POOLS_WAIT)

    def test_portal_uses_the_selected_ref_and_publishes_the_weekly_stamp(self):
        ref = "refs/test/portal"

        held = {*SOURCES, *headquarters.BACKUPS.values()}
        reader = types.SimpleNamespace(exists=lambda path: path in held, memo=lambda _key, fn: fn())

        def git(*args):
            self.assertEqual(args[:5], ("log", "-1", "--format=%ct", ref, "--"))
            return ""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {
                "HART_PULLED_DIR": tmp,
                "HART_OPERATING_FLAG": str(root / "flag"),
                "HART_STATUSLINE_DIR": tmp,
                "HART_API_LEDGER": str(root / "missing-ledger.tsv"),
                "HART_LAUNCH_LOG": str(root / "missing-launch-log.tsv"),
                "HART_CURSOR_USAGE": str(root / "missing-usage.json"),
                "HART_CODEX_DIR": str(root / "missing-codex"),
                "HART_CODEX_USAGE": str(root / "missing-codex-usage.json"),
            }
            contents = {headquarters.RULINGS: RULINGS, headquarters.CHECKS: MANIFEST, **SOURCES}
            with (
                patch.dict(os.environ, env),
                patch.object(build, "git", git),
                patch.object(build.git_batch, "shared", side_effect=lambda _repo, got: reader if got == ref else None),
                patch.object(build, "read", side_effect=lambda path, _: contents[path]),
                patch.object(build, "REF", ref),
                patch.object(build.work.events, "now", return_value=NOW),
            ):
                model_pools.capture(model_pools.stamp_path(), 42.5, RESET, NOW)
                self.assertEqual(build.headquarters_json(root, False), [])
            data = json.loads((root / "headquarters.json").read_text())
        self.assertEqual(data["rules_without_enforcer"]["ids"], ["R2", "R3", "R5", "R6", "R7"])
        self.assertEqual(
            data["model_pools"]["claude"],
            {"used_percentage": 42.5, "resets_at": RESET, "observed_at": int(NOW.timestamp())},
        )

    def test_open_week_spend_and_pool_readings(self):
        now = datetime(2026, 12, 17, 1, 10, tzinfo=headquarters.NY)
        self.assertEqual(headquarters.week_open(now), datetime(2026, 12, 10, 19, 0, tzinfo=headquarters.NY))
        thursday = datetime(2026, 12, 17, 19, tzinfo=headquarters.NY)
        self.assertEqual(headquarters.week_open(thursday), thursday)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "ledger.tsv"
            ledger.write_text(
                "id\tagent\tstatus\tcost_usd\tturns\tseconds\n"
                "20261210-185959-old\ta\tok\t9\t1\t1\n"
                "20261210-190000-in\ta\tok\t1.5\t1\t1\n"
                "20261216-120000-mid\ta\tok\t2.25\t1\t1\n"
                "20261216-120100-nan\ta\tok\tnan\t1\t1\n"
                "20261216-120200-neg\ta\tok\t-3\t1\t1\n"
                "20261217-011100-later\ta\tok\t99\t1\t1\n"
                "bad\n"
                "20261209-190000-before\ta\tok\t50\t1\t1\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"HART_API_BALANCE": str(root / "none.toml")}):
                spend = headquarters.api_spend(ledger, now)
            self.assertEqual(spend["spent"], 3.75)
            self.assertEqual(spend["cap"], 200)
            self.assertEqual(spend["resets_at"], int(thursday.timestamp()))
            self.assertIsNone(headquarters.api_spend(root / "missing.tsv", now))
            (root / "usage.json").write_text(
                json.dumps({"used_percent": 40, "resets_on": "2027-01-15", "checked_at": "2026-12-16T22:10:47Z"}),
                encoding="utf-8",
            )
            self.assertEqual(
                headquarters.cursor_pool(root / "usage.json", now),
                {"used_percentage": 40, "resets_at": int(datetime(2027, 1, 15, tzinfo=headquarters.NY).timestamp())},
            )
            (root / "stale.json").write_text(
                json.dumps({"used_percent": 40, "resets_on": "2027-01-15", "checked_at": "2026-12-10T00:00:00Z"}),
                encoding="utf-8",
            )
            self.assertIsNone(headquarters.cursor_pool(root / "stale.json", now))
            self.assertIsNone(headquarters.cursor_pool(root / "missing-usage.json", now))
            (root / "future.json").write_text(
                json.dumps({"used_percent": 40, "resets_on": "2027-01-15", "checked_at": "2026-12-17T12:00:00Z"}),
                encoding="utf-8",
            )
            self.assertIsNone(headquarters.cursor_pool(root / "future.json", now))
            (root / "reset-day.json").write_text(
                json.dumps({"used_percent": 40, "resets_on": "2026-12-17", "checked_at": "2026-12-17T06:00:00Z"}),
                encoding="utf-8",
            )
            self.assertIsNone(headquarters.cursor_pool(root / "reset-day.json", now))
            sessions = root / "sessions"
            sessions.mkdir()
            reset = int((now + timedelta(days=2)).timestamp())
            (sessions / "older.jsonl").write_text(
                json.dumps({"rate_limits": {"secondary": {"used_percent": 5, "resets_at": reset}}}) + "\n",
                encoding="utf-8",
            )
            os.utime(sessions / "older.jsonl", (now.timestamp() - 100, now.timestamp() - 100))
            (sessions / "newer.jsonl").write_text(
                json.dumps({"rate_limits": {"secondary": {"used_percent": 22, "resets_at": reset}}}) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(headquarters.codex_pool(sessions, now), {"used_percentage": 22, "resets_at": reset})
            (sessions / "newer.jsonl").write_text(
                json.dumps({"rate_limits": {"secondary": {"used_percent": 22, "resets_at": int(now.timestamp()) - 5}}})
                + "\n",
                encoding="utf-8",
            )
            self.assertIsNone(headquarters.codex_pool(sessions, now))
            self.assertIsNone(headquarters.codex_pool(root / "absent", now))

    def test_codex_weekly_limit_is_the_week_long_window_in_either_slot(self):
        now = datetime(2026, 12, 21, 17, 50, tzinfo=UTC)
        reset = int((now + timedelta(days=3)).timestamp())
        week = {"used_percent": 5.0, "window_minutes": 10080, "resets_at": reset}
        five = {"used_percent": 70.0, "window_minutes": 300, "resets_at": reset}
        bare = {"used_percent": 22, "resets_at": reset}
        for limits, want in (
            ({"primary": week, "secondary": None}, 5.0),
            ({"primary": five, "secondary": week}, 5.0),
            ({"primary": five, "secondary": bare}, 22),
            ({"primary": five, "secondary": None}, None),
            ({"primary": None, "secondary": five}, None),
        ):
            with self.subTest(limits=limits), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "log.jsonl").write_text(json.dumps({"rate_limits": limits}) + "\n", encoding="utf-8")
                got = headquarters.codex_pool(Path(tmp), now)
                self.assertEqual(got and got["used_percentage"], want)

    def test_codex_pool_takes_the_newer_of_the_session_log_and_the_owners_reading(self):
        now = datetime(2026, 12, 21, 17, 50, tzinfo=UTC)
        reset = int((now + timedelta(days=3)).timestamp())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sessions = root / "sessions"
            sessions.mkdir()
            event = {
                "timestamp": "2026-12-20T15:04:00.000Z",
                "rate_limits": {"secondary": {"used_percent": 20, "resets_at": reset}},
            }
            (sessions / "log.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
            os.utime(
                sessions / "log.jsonl", (now.timestamp(), now.timestamp())
            )  # why: the event time counts, not the mtime
            usage = root / "usage.json"

            def owner(percent: int, resets_at: int, checked_at: str) -> None:
                saved = {
                    "weekly_used_percent": percent,
                    "weekly_resets_at": resets_at,
                    "five_hour_used_percent": 9,
                    "five_hour_resets_at": resets_at,
                    "checked_at": checked_at,
                }
                usage.write_text(json.dumps(saved), encoding="utf-8")

            owner(31, reset, "2026-12-21T17:43:00Z")
            self.assertEqual(headquarters.codex_pool(sessions, now, usage), {"used_percentage": 31, "resets_at": reset})
            owner(31, reset, "2026-12-19T09:00:00Z")
            self.assertEqual(headquarters.codex_pool(sessions, now, usage), {"used_percentage": 20, "resets_at": reset})
            owner(31, int(now.timestamp()) - 5, "2026-12-21T17:43:00Z")
            self.assertIsNone(headquarters.codex_pool(sessions, now, usage))
            owner(31, reset, "2026-12-21T17:43:00Z")
            self.assertEqual(
                headquarters.codex_pool(root / "absent", now, usage), {"used_percentage": 31, "resets_at": reset}
            )
            owner(31, reset, "2026-12-22T00:00:00Z")
            self.assertEqual(headquarters.codex_pool(sessions, now, usage), {"used_percentage": 20, "resets_at": reset})
            self.assertEqual(
                headquarters.codex_pool(sessions, now, root / "missing.json"),
                {"used_percentage": 20, "resets_at": reset},
            )

    def test_launch_pools_publish_counts_and_caps_but_no_names_or_brief_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "launch-log.tsv"
            self.assertIsNone(headquarters.launch_pools(log, NOW))
            log.write_text(
                f"{(NOW - timedelta(days=1)).isoformat()}\tapi\t4\tL2\tsecret-job\n"
                f"{(NOW - timedelta(days=9)).isoformat()}\tapi\t9\tL0\told-job\n"
                f"{NOW.isoformat()}\tplan\t-\tL1\tprocess-engineer\n",
                encoding="utf-8",
            )
            pools = headquarters.launch_pools(log, NOW)
        self.assertEqual(pools["pools"], {"plan": {"launches": 1, "cap": 0.0}, "api": {"launches": 1, "cap": 4.0}})
        self.assertNotIn("secret-job", json.dumps(pools))
        self.assertNotIn("L2", json.dumps(pools))


class WeeklyPool(unittest.TestCase):
    def test_statusline_feeds_the_stamp_without_retaining_other_fields(self):
        payload = {"rate_limits": {"seven_day": {"used_percentage": 0, "resets_at": RESET}}, "session_id": "fixture"}
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.dict(os.environ, {"HART_STATUSLINE_DIR": tmp, "HART_EVENTS_DIR": tmp}),
                patch.object(statusline_context, "record"),
                patch.object(statusline_context, "datetime", wraps=datetime) as clock,
            ):
                clock.now.return_value = NOW
                statusline_context.main(io.StringIO(json.dumps(payload)), io.StringIO())
                path = model_pools.stamp_path()
                self.assertEqual(json.loads(path.read_text()), [0, RESET, int(NOW.timestamp())])
                self.assertEqual(model_pools.read(path, NOW).used_percentage, 0)

    def test_capture_is_throttled_and_old_window_disappears_at_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "weekly.json"
            model_pools.capture(path, 20, RESET, NOW)
            later = NOW + timedelta(minutes=59)
            model_pools.capture(path, 25, RESET, later)
            self.assertEqual(model_pools.read(path, later).used_percentage, 20)
            later += timedelta(minutes=1)
            model_pools.capture(path, 30, RESET, later)
            self.assertEqual(model_pools.read(path, later).used_percentage, 30)
            self.assertIsNone(model_pools.read(path, datetime.fromtimestamp(RESET, UTC)))
            model_pools.capture(path, True, RESET, later)
            self.assertEqual(model_pools.read(path, later).used_percentage, 30)
