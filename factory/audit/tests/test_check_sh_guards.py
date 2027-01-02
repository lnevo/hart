"""factory/ci/guards.sh and the guards factory/check.sh runs before its jobs (archive/history/wiki/projects/process-reset.md, lane P-L2c)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

from test_check_docs_only import Scratch
from test_pipeline_manifest import OWN, scratch_check_sh

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
GUARDS_SH = ROOT / "factory/ci/guards.sh"
NAMES = subprocess.run(["bash", str(GUARDS_SH), "--names"], check=True, capture_output=True, text=True).stdout.split()
GUARD_LINES = "".join(f"{n} python3 tools/g.py {n}\n" for n in NAMES)
POOL = "one python3 tools/a.py --check\npanels-tables python3 tools/a.py panels-tables\n"
ONLY = "^(one|panels-tables|" + "|".join(NAMES) + ")$"
G_PY = (
    "import os, sys\nprint('guard', sys.argv[1])\n"
    "said = lambda key: sys.argv[1] in os.environ.get(key, '').split()\n"
    "if said('CRASH_GUARDS'):\n    raise RuntimeError('crash')\n"
    "if said('NOHART_GUARDS'):\n    sys.exit('no tools/hartlib/src above tools/g.py')\n"
    "if said('KILL_GUARDS'):\n    import signal; os.kill(os.getppid(), signal.SIGKILL); sys.exit(1)\n"
    "sys.exit(2 if said('EXIT2_GUARDS') else said('FAIL_GUARDS'))\n"
)


class CheckShGuardsTest(unittest.TestCase):
    tmp: tempfile.TemporaryDirectory[str]
    s: Scratch

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = scratch_check_sh(Path(cls.tmp.name))
        cls.s.write("factory/ci/guards.sh", GUARDS_SH.read_text(encoding="utf-8"))
        cls.s.write("tools/env/repo_python.sh", (ROOT / "tools/env/repo_python.sh").read_text(encoding="utf-8"))
        cls.s.write("tools/g.py", G_PY)
        cls.s.commit("the real guards.sh")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def run_check(self, **env: str) -> subprocess.CompletedProcess:
        base = {
            "STUB_PIN": "",
            "STUB_STATIC": GUARD_LINES + POOL,
            "STUB_OWN": OWN,
            "FULL": "1",
            "PORTAL_CHECK": "1",
            "CHECK_ONLY": ONLY,
            "GUARD_STAMPS": "0",
            # why: the sandbox is its own repo; an inherited CHECK_BASE (check.yml sets one) names no commit in it and turns the stamps off
            "CHECK_BASE": "",
        }
        return self.s.check_sh(**{**base, **env})

    def run_guards(self, **env: str) -> subprocess.CompletedProcess:
        base = {"STUB_STATIC": GUARD_LINES, "GUARD_STAMPS": "0", "CHECK_BASE": ""}
        return subprocess.run(
            ["bash", "factory/ci/guards.sh"],
            cwd=self.s.repo,
            env=self.s.check_sh_env(**{**base, **env}),
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_a_failed_guard_stops_the_run_before_any_job_after_every_guard_ran(self) -> None:
        done = self.run_check(FAIL_GUARDS="ruff")
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("--- ruff FAILED (", done.stdout)
        self.assertIn("guards FAILED: ruff", done.stdout)
        self.assertNotIn("--- one", done.stdout)
        self.assertNotIn("ran ", done.stdout)
        self.assertTrue(done.stdout.splitlines()[-1].startswith("FAILED"))
        self.assertEqual(len(NAMES), done.stdout.count("\nguard "))

    def test_a_guard_that_crashes_or_exits_2_fails(self) -> None:
        # why: a guard fails closed
        # why: KILL_GUARDS kills run_guard's subshell, so no rc is written (#2958 round-2 review)
        for env in (
            {"CRASH_GUARDS": "rulings"},
            {"EXIT2_GUARDS": "rulings"},
            {"NOHART_GUARDS": "rulings"},
            {"KILL_GUARDS": "rulings"},
        ):
            with self.subTest(env=env):
                done = self.run_guards(CHECK_ONLY="^rulings$", **env)
                self.assertEqual(1, done.returncode, done.stdout + done.stderr)
                self.assertIn("--- rulings FAILED (", done.stdout)

    def test_an_unknown_mode_stops_the_run(self) -> None:
        done = self.run_check(CHECK_GUARDS="sometimes")
        self.assertEqual(2, done.returncode, done.stdout + done.stderr)
        self.assertIn("CHECK_GUARDS=sometimes", done.stderr)
        self.assertNotIn("ran ", done.stdout)

    def test_off_ci_a_guard_that_passed_on_the_same_tree_is_skipped_until_the_tree_changes(self) -> None:
        with tempfile.TemporaryDirectory() as cache:
            env = {"GUARD_STAMPS": "1", "HART_CACHE_DIR": cache, "CHECK_ONLY": "^(rulings|ruff)$"}
            first = self.run_guards(**env)
            self.assertEqual(2, first.stdout.count("\nguard "), first.stdout)
            again = self.run_guards(**env, FAIL_GUARDS="rulings")
            self.assertEqual(0, again.returncode, again.stdout + again.stderr)
            self.assertIn("rulings: current, skipped", again.stdout)
            self.assertEqual(0, again.stdout.count("\nguard "))
            self.s.write("tools/new.txt", "x\n")
            try:
                changed = self.run_guards(**env, FAIL_GUARDS="rulings")
            finally:
                (self.s.repo / "tools/new.txt").unlink()
            self.assertEqual(1, changed.returncode, changed.stdout + changed.stderr)
            self.assertIn("--- rulings FAILED", changed.stdout)
            other_body = self.run_guards(**env, FAIL_GUARDS="rulings", HART_PR_BODY="AGENTS.md grows: x")
            self.assertIn("--- rulings FAILED", other_body.stdout)
            in_ci = self.run_guards(**env, CI="true", FAIL_GUARDS="rulings")
            self.assertIn("--- rulings FAILED", in_ci.stdout)

    def guard_rows(self, log: Path, run: Callable[..., subprocess.CompletedProcess], **env: str) -> list[list[str]]:
        done = run(HART_TIMINGS_HOST="", HART_STEP_TIMINGS_LOG=str(log), CHECK_ONLY="^(rulings|ruff)$", **env)
        self.assertIn("--- ruff", done.stdout, done.stdout + done.stderr)
        rows = [line.split("\t") for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        log.unlink(missing_ok=True)
        return [r[1:3] + r[4:] for r in rows if r[2] in ("rulings", "ruff")]

    def test_off_ci_each_guard_writes_a_timing_row_with_its_result_and_worktree(self) -> None:
        self.s.write("factory/pipeline/step_timings.sh", (ROOT / "factory/pipeline/step_timings.sh").read_text())
        try:
            with tempfile.TemporaryDirectory() as cache:
                log, folder = Path(cache) / "t.tsv", self.s.repo.name
                stamps = {"GUARD_STAMPS": "1", "HART_CACHE_DIR": cache, "SCHEMATIC_CACHE": ""}
                self.assertEqual(
                    [["check", "ruff", "ok", "cold", folder], ["check", "rulings", "failed", "cold", folder]],
                    self.guard_rows(log, self.run_guards, FAIL_GUARDS="rulings", **stamps),
                )
                self.assertEqual([], self.guard_rows(log, self.run_guards, CI="true"))
                static = self.guard_rows(log, self.run_check, HART_RUN_MODE="warm", **stamps)
                self.assertEqual(
                    [["skipped", "warm", folder], ["ok", "warm", folder]],
                    [r[2:] for r in static],
                    "ruff passed on this tree; timed_run's mode, for make static's guards",
                )
        finally:
            (self.s.repo / "factory/pipeline/step_timings.sh").unlink()


if __name__ == "__main__":
    unittest.main()
