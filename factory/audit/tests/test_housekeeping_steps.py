"""factory/agent/housekeeping.py: the hourly job as named steps, last.json, --only, a dry run that changes nothing."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import unittest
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


if __name__ == "__main__":
    unittest.main()
