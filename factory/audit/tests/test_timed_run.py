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
import run_progress  # noqa: E402
import timed_run  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class TimedRun(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log = self.dir / "log.tsv"

    def fill(self, base: Path, *names: str) -> Path:
        for name in names:
            (base / name).mkdir(parents=True, exist_ok=True)
            (base / name / "x").write_text("1", encoding="utf-8")
        return base

    def run_script(self, *cmd: str, cache: str | None = None, **extra: str) -> subprocess.CompletedProcess[str]:
        # why: cache is HART_CACHE_DIR, the shared cache folder whose scan caches make static's mode reads
        env = {**os.environ, "HART_STEP_TIMINGS_LOG": str(self.log), **extra}
        env.pop("SCHEMATIC_CACHE", None)
        env["HART_CACHE_DIR"] = cache if cache is not None else str(self.dir / "no-cache")
        return subprocess.run(
            [sys.executable, str(ROOT / "factory/agent/timed_run.py"), "static", "run", "--", *cmd],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_a_run_adds_one_row_with_its_mode_and_passes_the_exit_code(self) -> None:
        full = self.fill(self.dir / "cache", "scan-habits", "scan-boundaries")
        self.assertEqual(self.run_script(sys.executable, "-c", "pass", cache=str(full)).returncode, 0)
        self.assertEqual(self.run_script(sys.executable, "-c", "raise SystemExit(3)").returncode, 3)
        rows = [line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            [(r[1], r[2], r[4], r[5]) for r in rows],
            [
                ("static", "run", "ok", "warm"),
                ("static", "run", "failed", "cold"),
            ],
        )

    def test_a_row_ends_with_the_cpu_seconds_when_the_platform_can_count_them(self) -> None:
        self.assertEqual(self.run_script(sys.executable, "-c", "pass", cache="").returncode, 0)
        row = self.log.read_text(encoding="utf-8").splitlines()[0].split("\t")
        # why: Linux has resource; the CPU is column 11 and older readers stop at 8 columns, so the row still parses
        expected = 12 if run_progress.resource is not None else 11 if run_progress.host() else 7
        self.assertEqual(len(row), expected)
        if expected == 12:
            self.assertGreaterEqual(float(row[11]), 0.0)

    def test_a_row_names_the_host_in_its_detail_and_leaves_via_empty(self) -> None:
        self.assertEqual(
            self.run_script(sys.executable, "-c", "pass", cache="", HART_TIMINGS_HOST="windows").returncode, 0
        )
        self.assertEqual(self.run_script(sys.executable, "-c", "pass", cache="", HART_TIMINGS_HOST="").returncode, 0)
        rows = [line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual((rows[0][7], rows[0][10]), ("", "host=windows"))
        self.assertNotIn("host=", rows[1][10] if len(rows[1]) > 10 else "")

    def test_a_missing_command_or_bad_usage_is_a_clear_exit(self) -> None:
        self.assertEqual(self.run_script("no-such-command-here").returncode, 127)
        self.assertEqual(timed_run.main(["static", "run"]), 2)

    def test_an_unwritable_log_changes_nothing(self) -> None:
        self.log = self.dir / "file" / "log.tsv"
        (self.dir / "file").write_text("not a folder", encoding="utf-8")
        self.assertEqual(self.run_script(sys.executable, "-c", "pass").returncode, 0)

    def test_a_static_run_is_cold_or_warm_from_its_scan_caches_not_the_schematic_cache(self) -> None:
        # why: make static never fills the schematic cache; a full one with empty scan caches is a cold static run
        cases = [
            (self.fill(self.dir / "a", "schematic"), {}, "cold"),
            (self.fill(self.dir / "b", "scan-habits"), {}, "cold"),  # boundaries' cache still missing
            (self.fill(self.dir / "c", "scan-habits", "scan-boundaries"), {"SCHEMATIC_CACHE": ""}, "warm"),
        ]
        (self.dir / "b" / "scan-boundaries").mkdir()  # there but empty
        for base, env, want in cases:
            with self.subTest(base=base.name), mock.patch.dict(os.environ, {"HART_CACHE_DIR": str(base)}):
                os.environ.pop("SCHEMATIC_CACHE", None)
                os.environ.update(env)
                self.assertEqual(timed_run.run_mode("static"), want)

    def test_another_runner_keeps_the_schematic_cache_rule(self) -> None:
        base = self.fill(self.dir / "a", "scan-habits", "scan-boundaries")
        with mock.patch.dict(os.environ, {"HART_CACHE_DIR": str(base)}):
            os.environ.pop("SCHEMATIC_CACHE", None)
            self.assertEqual(timed_run.run_mode("panels"), "cold")
            self.fill(base, "schematic")
            self.assertEqual(timed_run.run_mode("panels"), "warm")

    def test_a_helper_that_cannot_run_leaves_the_mode_empty(self) -> None:
        with mock.patch.object(timed_run, "HELPER", self.dir / "missing.sh"):
            self.assertEqual(timed_run.run_mode("static"), "")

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
