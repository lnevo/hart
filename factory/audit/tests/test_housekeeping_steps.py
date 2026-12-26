"""factory/agent/housekeeping.py: the hourly job as named steps, last.json, --only, a dry run that changes nothing."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import test_housekeeping as T  # noqa: E402
from repo_template import cloned_repo, shared  # noqa: E402

HK = T.HK
NAMES = ["sweep", "main-checkout", "feed", "golden-warm", "age-prune", "held-worktrees", "branches", "owner-notices"]


class Steps(unittest.TestCase):
    def setUp(self) -> None:
        self.base = shared(cloned_repo).fresh()
        self.root = self.base / "repo"
        self.log = self.base / "housekeeping.log"
        self.calls: list[list[str]] = []

    def go(self, dry: bool = False, only: str | None = None, fail: str = "", bad: str = "") -> tuple[int, list[str]]:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            self.calls.append(cmd)
            if fail and fail in cmd:
                raise subprocess.TimeoutExpired(cmd, timeout)
            if cmd[0] == "git":
                return HK.run_cmd(cmd, cwd, timeout)  # type: ignore[arg-type]
            if bad and bad in " ".join(cmd):
                return subprocess.CompletedProcess(cmd, 1, f"{bad} first\nsecond\n", "")
            return subprocess.CompletedProcess(cmd, 0, T.swept() if "--json" in cmd else "ok\n", "")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = HK.run_all(self.root, dry, run, lock=self.base / "lock", log=self.log, only=only)
        return code, out.getvalue().splitlines()

    def last(self) -> dict:
        return json.loads((self.base / "last.json").read_text(encoding="utf-8"))

    def test_the_steps_are_a_table_in_todays_order(self) -> None:
        self.assertEqual([s.name for s in HK.STEPS], NAMES)

    def test_a_failed_step_is_recorded_and_the_later_steps_run(self) -> None:
        code, lines = self.go(fail="fetch")
        self.assertEqual(code, 1, lines)
        steps = self.last()["steps"]
        self.assertEqual(list(steps), NAMES)
        failed = {"main-checkout", "branches"}
        self.assertEqual({n: s["ok"] for n, s in steps.items()}, {n: n not in failed for n in NAMES})
        self.assertTrue(steps["main-checkout"]["line"].startswith("main checkout: not fast-forwarded"))
        self.assertEqual(set(steps["sweep"]), {"ok", "time", "line"})
        self.assertTrue(any("owner_notify.py" in part for call in self.calls for part in call))

    def test_a_step_that_raises_is_failed_by_name_and_the_later_steps_run(self) -> None:
        with mock.patch.object(HK.age_prune, "prune", side_effect=RuntimeError("boom")):
            code, lines = self.go()
        self.assertEqual(code, 1, lines)
        steps = self.last()["steps"]
        self.assertEqual(list(steps), NAMES)
        self.assertEqual({n for n, s in steps.items() if not s["ok"]}, {"age-prune"})
        self.assertIn("RuntimeError: boom", steps["age-prune"]["line"])
        self.assertIn(steps["age-prune"]["line"], lines)
        self.assertTrue(any("owner_notify.py" in part for call in self.calls for part in call))

    def test_a_sweep_that_raises_stops_the_run_and_one_that_exits_non_zero_does_not(self) -> None:
        with mock.patch.object(HK, "tidy", side_effect=RuntimeError("bad sweep output")):
            code, lines = self.go()
        self.assertEqual(code, 1, lines)
        steps = self.last()["steps"]
        self.assertEqual(list(steps), ["sweep"])
        self.assertFalse(steps["sweep"]["ok"])
        self.assertIn("RuntimeError: bad sweep output", steps["sweep"]["line"])
        self.assertEqual([c for c in self.calls if "owner_notify.py" in " ".join(c) or "fetch" in c], [])
        code, lines = self.go(bad="ship.py")
        self.assertEqual(code, 1, lines)
        self.assertEqual(list(self.last()["steps"]), NAMES)
        self.assertFalse(self.last()["steps"]["sweep"]["ok"])

    def test_a_full_run_writes_last_json_fresh_and_never_reads_the_old_one(self) -> None:
        old = {"ok": False, "time": "2026-12-01T00:00:00+0000", "line": "old"}
        (self.base / "last.json").write_text(json.dumps({"steps": {"branches": old}}), encoding="utf-8")
        with mock.patch.object(HK, "tidy", side_effect=RuntimeError("x")):
            self.go()
        self.assertEqual(list(self.last()["steps"]), ["sweep"])
        (self.base / "last.json").write_text("{broken", encoding="utf-8")
        code, lines = self.go()
        self.assertEqual((code, [x for x in lines if "last.json" in x]), (0, []))

    def test_only_runs_one_step_and_keeps_the_others_records(self) -> None:
        self.go()
        before = self.last()["steps"]["sweep"]
        self.calls.clear()
        code, lines = self.go(only="branches")
        self.assertEqual(code, 0, lines)
        self.assertTrue(any(call[:2] == ["git", "fetch"] for call in self.calls), self.calls)
        self.assertTrue(all(call[0] == "git" for call in self.calls), self.calls)
        self.assertEqual(self.last()["steps"]["sweep"], before)
        self.assertEqual(list(self.last()["steps"]), NAMES)
        for broken in ("{broken", json.dumps({"steps": {"branches": {"ok": "yes", "time": "x"}}})):
            (self.base / "last.json").write_text(broken, encoding="utf-8")
            code, lines = self.go(only="branches")
            self.assertEqual(len([x for x in lines if "last.json cannot be read" in x]), 1, lines)
            self.assertEqual(list(self.last()["steps"]), ["branches"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            HK.main(["run", "--only", "no-such-step"])
        self.assertEqual(stop.exception.code, 2)

    def test_golden_warm_records_a_non_zero_exit_and_a_failed_sweep_shows_its_own_line(self) -> None:
        (self.root / HK.WARM).parent.mkdir(parents=True, exist_ok=True)
        (self.root / HK.WARM).write_text("", encoding="utf-8")
        code, lines = self.go(bad="golden_warm.py")
        self.assertEqual(code, 0, lines)
        warm = self.last()["steps"]["golden-warm"]
        self.assertEqual((warm["ok"], warm["line"]), (False, "golden_warm.py first"))
        code, lines = self.go(bad="ship.py")
        self.assertEqual(code, 1, lines)
        sweep = self.last()["steps"]["sweep"]
        self.assertEqual((sweep["ok"], sweep["line"]), (False, "worktree sweep: exit 1"))

    def test_a_dry_run_changes_nothing_no_trim_no_fetch_no_record(self) -> None:
        self.log.write_text("x" * (HK.LOG_MAX + 10), encoding="utf-8")
        code, lines = self.go(dry=True)
        self.assertEqual(code, 0, lines)
        self.assertEqual([x for x in lines if "as last fetched" in x], [lines[-1]])
        self.assertEqual(self.log.stat().st_size, HK.LOG_MAX + 10)
        self.assertEqual([c for c in self.calls if "fetch" in c], [])
        self.assertFalse((self.base / "last.json").exists())
        self.assertFalse((self.base / "sweep.json").exists())

    def test_held_worktrees_runs_its_script_and_passes_a_failure_and_the_output_before_a_timeout_on(self) -> None:
        cmd = [sys.executable, str(self.root / "factory/agent/held_prune.py")]
        for dry in (False, True):
            code, lines = self.go(dry=dry, only="held-worktrees")
            self.assertEqual((code, lines[0], self.calls), (0, "ok", [cmd + ["--dry-run"] * dry]))
            self.calls.clear()
        code, lines = self.go(bad="held_prune.py")
        self.assertEqual((code, self.last()["steps"]["held-worktrees"]["ok"]), (1, False))
        self.assertLessEqual({"held worktrees: exit 1", "held_prune.py first", "second"}, set(lines))
        self.assertTrue(self.last()["steps"]["owner-notices"]["ok"])
        late = mock.Mock(side_effect=subprocess.TimeoutExpired(cmd, 600, output=b"deleted a\n"))
        ok, lines = HK.held_step(HK.Job(self.root, False, late, self.log))
        self.assertEqual((ok, lines[1:]), (False, ["deleted a"]))
        self.assertEqual(late.call_args.kwargs, {"cwd": self.root, "timeout": HK.SWEEP_TIMEOUT})

    def test_the_help_says_cron_runs_it_not_launchd(self) -> None:
        help_text = (HK.__doc__ or "") + T.recipe_of("housekeeping")
        self.assertIn("cron", help_text)
        self.assertNotIn("launchd", help_text)
        make = (T.ROOT / "factory/mk/status.mk").read_text(encoding="utf-8")
        self.assertIn("Cron runs it hourly", make.split("session-watch:")[0])


class Reader(unittest.TestCase):
    def test_orient_gets_a_line_per_trouble_and_nothing_when_all_is_well(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            last = Path(tmp) / "last.json"
            now = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
            self.assertEqual(HK.failed_steps(last, now), [])
            ok = {"ok": True, "time": "2026-12-26T09:00:00+00:00", "line": "fine"}

            def write(steps: dict) -> None:
                last.write_text(json.dumps({"steps": steps}), encoding="utf-8")

            write({"sweep": ok, "branches": ok})
            self.assertEqual(HK.failed_steps(last, now), [])
            bad = dict(ok, ok=False, line="branches: did not run: x")
            write({"sweep": ok, "branches": dict(bad, time="2026-12-26T10:00:00+00:00"), "feed": bad, "nope": bad})
            (line,) = HK.failed_steps(last, now)
            self.assertIn(
                "feed failed at 2026-12-26T09:00:00+00:00, branches failed at 2026-12-26T10:00:00+00:00", line
            )
            self.assertNotIn("nope", line)
            waits = {"action": "waiting", "path": "/w/agent-a", "reason": "busy", "since": "2026-12-19T11:00:00+00:00"}
            (last.with_name("sweep.json")).write_text(json.dumps([waits]), encoding="utf-8")
            os.utime(last.with_name("sweep.json"), (now.timestamp(), now.timestamp()))
            self.assertRegex(HK.failed_steps(last, now)[-1], "^For the lead: 1 worktree.* agent-a .busy.; ")
            for more in ({"reason": "reused", "action": "kept"}, {"reason": "stray", "action": "kept", "since": None}):
                last.with_name("sweep.json").write_text(json.dumps([waits | more]), encoding="utf-8")
                os.utime(last.with_name("sweep.json"), (now.timestamp(), now.timestamp()))
                self.assertIn(f"agent-a ({more['reason']})", HK.failed_steps(last, now)[-1])
            last.with_name("sweep.json").unlink()
            write({"sweep": ok, "nope": bad})
            self.assertEqual(HK.failed_steps(last, now), [])
            (line,) = HK.failed_steps(last, now + timedelta(hours=22))
            self.assertIn("over 24 hours ago", line)
            for wrong in (
                {},
                {"nope": ok},
                {"sweep": dict(ok, ok="yes")},
                {"sweep": dict(ok, time="soon")},
                {"sweep": 1},
            ):
                write(wrong)
                self.assertEqual(len(HK.failed_steps(last, now)), 1, wrong)
                self.assertIn("cannot be read", HK.failed_steps(last, now)[0])
            write({"sweep": dict(ok, time="9999-12-31T23:59:59-12:00")})
            self.assertIn("cannot be read", HK.failed_steps(last, now)[0])
            last.write_text("{broken", encoding="utf-8")
            self.assertIn("cannot be read", HK.failed_steps(last, now)[0])
            write({"sweep": ok})
            with mock.patch.object(HK.json, "loads", side_effect=RecursionError):
                self.assertIn("cannot be read", HK.failed_steps(last, now)[0])


if __name__ == "__main__":
    unittest.main()
