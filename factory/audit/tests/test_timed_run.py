"""factory/agent/timed_run.py and make static's timing row: wiki/projects/test-cleanup.md, lane G."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import timed_run  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class TimedRun(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log = self.dir / "log.tsv"

    def run_script(self, *cmd: str, cache: str | None = None) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "HART_STEP_TIMINGS_LOG": str(self.log)}
        if cache is not None:
            env["SCHEMATIC_CACHE"] = cache
        return subprocess.run(
            [sys.executable, str(ROOT / "factory/agent/timed_run.py"), "static", "run", "--", *cmd],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_a_run_adds_one_row_with_its_mode_and_passes_the_exit_code(self) -> None:
        full = self.dir / "cache"
        full.mkdir()
        (full / "x").write_text("1", encoding="utf-8")
        self.assertEqual(self.run_script(sys.executable, "-c", "pass", cache=str(full)).returncode, 0)
        self.assertEqual(self.run_script(sys.executable, "-c", "raise SystemExit(3)", cache="").returncode, 3)
        rows = [line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            [(r[1], r[2], r[4], r[5], len(r)) for r in rows],
            [
                ("static", "run", "ok", "warm", 7),
                ("static", "run", "failed", "cold", 7),
            ],
        )

    def test_a_missing_command_or_bad_usage_is_a_clear_exit(self) -> None:
        self.assertEqual(self.run_script("no-such-command-here").returncode, 127)
        self.assertEqual(timed_run.main(["static", "run"]), 2)

    def test_an_unwritable_log_changes_nothing(self) -> None:
        self.log = self.dir / "file" / "log.tsv"
        (self.dir / "file").write_text("not a folder", encoding="utf-8")
        self.assertEqual(self.run_script(sys.executable, "-c", "pass").returncode, 0)

    def test_mode_is_cold_for_an_off_missing_or_empty_cache_else_warm(self) -> None:
        empty = self.dir / "empty"
        empty.mkdir()
        self.assertEqual(
            [timed_run.schematic_mode({"SCHEMATIC_CACHE": v}) for v in ("", str(self.dir / "none"), str(empty))],
            ["cold"] * 3,
        )
        (empty / "f").write_text("1", encoding="utf-8")
        self.assertEqual(timed_run.schematic_mode({"SCHEMATIC_CACHE": str(empty)}), "warm")
        with mock.patch.object(timed_run.paths, "cache_dir", return_value=empty):
            self.assertEqual(timed_run.schematic_mode({}), "warm")

    def test_make_static_runs_check_sh_through_it(self) -> None:
        out = subprocess.run(
            ["make", "--no-print-directory", "-n", "-C", str(ROOT), "PY=python3", "static"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        self.assertIn("factory/agent/timed_run.py static run -- ./factory/check.sh", out)


if __name__ == "__main__":
    unittest.main()
