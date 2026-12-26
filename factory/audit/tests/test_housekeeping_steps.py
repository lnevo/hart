"""factory/agent/housekeeping.py: the hourly job as named steps, last.json, --only, a dry run that changes nothing."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import test_housekeeping as T  # noqa: E402
from repo_template import cloned_repo, shared  # noqa: E402

HK = T.HK
NAMES = ["sweep", "main-checkout", "feed", "golden-warm", "age-prune", "branches", "owner-notices"]


class Steps(unittest.TestCase):
    def setUp(self) -> None:
        self.base = shared(cloned_repo).fresh()
        self.root = self.base / "repo"
        self.log = self.base / "housekeeping.log"
        self.calls: list[list[str]] = []

    def go(self, dry: bool = False, only: str | None = None, fail: str = "") -> tuple[int, list[str]]:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            self.calls.append(cmd)
            if fail and fail in cmd:
                raise subprocess.TimeoutExpired(cmd, timeout)
            if cmd[0] == "git":
                return HK.run_cmd(cmd, cwd, timeout)  # type: ignore[arg-type]
            return subprocess.CompletedProcess(cmd, 0, "ok\n", "")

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

    def test_only_runs_one_step_and_keeps_the_others_records(self) -> None:
        self.go()
        before = self.last()["steps"]["sweep"]
        self.calls.clear()
        code, lines = self.go(only="branches")
        self.assertEqual(code, 0, lines)
        self.assertTrue(all(call[:2] == ["git", "fetch"] or call[0] == "git" for call in self.calls), self.calls)
        self.assertEqual(self.last()["steps"]["sweep"], before)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            HK.main(["run", "--only", "no-such-step"])
        self.assertEqual(stop.exception.code, 2)

    def test_a_dry_run_changes_nothing_no_trim_no_fetch_no_record(self) -> None:
        self.log.write_text("x" * (HK.LOG_MAX + 10), encoding="utf-8")
        code, lines = self.go(dry=True)
        self.assertEqual(code, 0, lines)
        self.assertEqual(self.log.stat().st_size, HK.LOG_MAX + 10)
        self.assertEqual([c for c in self.calls if "fetch" in c], [])
        self.assertFalse((self.base / "last.json").exists())
        self.assertFalse((self.base / "sweep.json").exists())

    def test_the_help_says_cron_runs_it_not_launchd(self) -> None:
        help_text = (HK.__doc__ or "") + T.recipe_of("housekeeping")
        self.assertIn("cron", help_text)
        self.assertNotIn("launchd", help_text)
        make = (T.ROOT / "factory/mk/status.mk").read_text(encoding="utf-8")
        self.assertIn("Cron runs it hourly", make.split("session-watch:")[0])


class Reader(unittest.TestCase):
    def test_orient_gets_one_line_for_a_failed_step_and_nothing_when_all_is_well(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            last = Path(tmp) / "last.json"
            self.assertEqual(HK.failed_steps(last), "")
            ok = {"ok": True, "time": "2026-12-26T09:00:00+00:00", "line": "fine"}
            last.write_text(json.dumps({"steps": {"sweep": ok, "branches": ok}}), encoding="utf-8")
            self.assertEqual(HK.failed_steps(last), "")
            bad = dict(ok, ok=False, line="branches: did not run: x")
            last.write_text(json.dumps({"steps": {"sweep": ok, "branches": bad, "feed": bad}}), encoding="utf-8")
            line = HK.failed_steps(last)
            self.assertEqual(line.count("\n"), 0)
            self.assertIn("feed, branches", line)
            last.write_text("{broken", encoding="utf-8")
            self.assertIn("unreadable", HK.failed_steps(last))


if __name__ == "__main__":
    unittest.main()
