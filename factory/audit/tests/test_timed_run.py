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

hartlib.root.use("factory/agent", "factory/audit")
import run_progress  # noqa: E402
import scan_cache  # noqa: E402
import timed_run  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class TimedRun(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log = self.dir / "log.tsv"

    def fill(self, base: Path, *checks: str) -> Path:
        # why: each check's cache file as check_habits.py and check_boundaries.py save it, so a key that drifts from
        # why: scan_cache.ScanCache fails here
        for name in checks:
            cache = scan_cache.ScanCache(name, ROOT / f"factory/audit/check_{name}.py", folder=base / f"scan-{name}")
            cache.used = {"some/file.py": {"n": 1}}
            cache.save()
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
        full = self.fill(self.dir / "cache", "habits", "boundaries")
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

    def mode(self, base: Path) -> str:
        with mock.patch.dict(os.environ, {"HART_CACHE_DIR": str(base)}):
            return timed_run.static_mode()

    def test_a_static_run_is_warm_only_when_both_scan_caches_hold_their_current_file(self) -> None:
        self.assertEqual(self.mode(self.fill(self.dir / "both", "habits", "boundaries")), "warm")
        self.assertEqual(self.mode(self.fill(self.dir / "one", "habits")), "cold")
        self.assertEqual(self.mode(self.dir / "none"), "cold")

    def test_a_full_schematic_cache_does_not_make_a_static_run_warm(self) -> None:
        base = self.dir / "a"
        (base / "schematic").mkdir(parents=True)
        (base / "schematic" / "a.pickle").write_text("1", encoding="utf-8")
        self.assertEqual(self.mode(base), "cold")

    def test_an_older_keys_file_is_cold_after_the_check_changed(self) -> None:
        base = self.fill(self.dir / "a", "habits", "boundaries")
        (base / "scan-habits" / ("0" * 64)).write_text("{}", encoding="utf-8")
        for current in (base / "scan-habits").iterdir():
            if current.name != "0" * 64:
                current.unlink()
        self.assertEqual(self.mode(base), "cold")

    def test_the_command_gets_the_rows_mode_for_its_step_rows(self) -> None:
        full = self.fill(self.dir / "cache", "habits", "boundaries")
        show = "import os; print(os.environ['HART_RUN_MODE'])"
        self.assertEqual(self.run_script(sys.executable, "-c", show, cache=str(full)).stdout.strip(), "warm")
        self.assertEqual(self.run_script(sys.executable, "-c", show).stdout.strip(), "cold")

    def test_check_sh_step_rows_take_the_runs_mode_and_its_jobs_do_not_see_it(self) -> None:
        from test_pipeline_manifest import OWN, scratch_check_sh  # noqa: PLC0415 - its folder is on sys.path under discover

        s = scratch_check_sh(self.dir)
        s.write("factory/pipeline/step_timings.sh", (ROOT / "factory/pipeline/step_timings.sh").read_text("utf-8"))
        done = s.check_sh(
            CI="",
            CHECK_ONLY="^one$",
            STUB_STATIC="one python3 -c \"import os; print(os.environ.get('HART_RUN_MODE', 'unset'))\"\n"
            "panels-tables python3 tools/a.py panels-tables\n",
            STUB_OWN=OWN,
            HART_RUN_MODE="warm",
            HART_STEP_TIMINGS_LOG=str(self.log),
            STUB_PIN="",
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("unset", done.stdout.split())
        rows = [line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r[1], r[2], r[5]) for r in rows], [("check", "one", "warm")])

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
