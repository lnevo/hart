"""factory/ci/guards.sh and the guards factory/check.sh runs before its jobs (wiki/projects/process-reset.md, lane P-L2c)."""

from __future__ import annotations

import os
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
    "print('NOTICE: rose in', sys.argv[1]) if said('NOTICE_LINES') else None\n"
    "if said('CRASH_GUARDS'):\n    raise RuntimeError('crash')\n"
    "if said('NOHART_GUARDS'):\n    sys.exit('no tools/hartlib/src above tools/g.py')\n"
    "if said('KILL_GUARDS'):\n    import signal; os.kill(os.getppid(), signal.SIGKILL); sys.exit(1)\n"
    "sys.exit(2 if said('EXIT2_GUARDS') else said('FAIL_GUARDS'))\n"
)


class GuardsShTest(unittest.TestCase):
    def test_the_list_holds_the_cheap_guards_and_not_mypy(self) -> None:
        for name in (
            "ruff",
            "name-copies",
            "data-readers",
            "agent-docs",
            "rulings",
            "tracked-policy",
            "docs-index",
            "hand-tables",
        ):
            self.assertIn(name, NAMES)
        self.assertNotIn("mypy", NAMES)
        self.assertIn("boundaries", NAMES, "boundaries runs in CI's guards and on make land's merged tree (lead 12-21)")

    def test_habits_and_py_sizes_are_no_guard_and_no_step(self) -> None:
        # why: owner D1222-21ac; the two notice ratchets live only in the report cards
        for name in ("habits", "py-sizes"):
            self.assertNotIn(name, NAMES)
        listed = subprocess.run(
            ["python3", "factory/pipeline/manifest.py", "list"], cwd=ROOT, check=True, capture_output=True, text=True
        )
        steps = {line.split()[0] for line in listed.stdout.splitlines() if line.strip()}
        self.assertTrue(steps)
        self.assertEqual(set(), steps & {"habits", "py-sizes"})

    def test_names_by_mode(self) -> None:
        def names(*args: str, **env: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                ["bash", str(GUARDS_SH), "--names", *args], capture_output=True, text=True, env={**os.environ, **env}
            )

        for how in ("first", "go-on", "elsewhere"):
            self.assertEqual(NAMES, names(how).stdout.split())
        self.assertEqual("", names("pool").stdout)
        self.assertEqual(["boundaries"], names("first", CHECK_ONLY="^(boundaries|one)$").stdout.split())
        bad = names("sometimes")
        self.assertEqual(2, bad.returncode)
        self.assertIn("CHECK_GUARDS=sometimes", bad.stderr)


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
            "CHECK_ONLY": ONLY,
            "GUARD_STAMPS": "0",
            # why: the sandbox is its own repo; an inherited CHECK_BASE (trim_coverage sets one) names no commit in it and turns the stamps off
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

    @staticmethod
    def headings(done: subprocess.CompletedProcess) -> list[str]:
        return [line.split(" (")[0] for line in done.stdout.splitlines() if line.startswith("--- ")]

    def test_the_guards_run_first_and_a_notice_guard_that_exits_1_does_not_stop_the_jobs(self) -> None:
        # why: owner 12-20 Q5; the ratchets print their findings and never stop the run
        done = self.run_check(FAIL_GUARDS="boundaries", STUB_NOTICES="boundaries\n")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        guards = ["--- boundaries NOTICE" if n == "boundaries" else f"--- {n}" for n in NAMES]
        self.assertEqual([*guards, "--- panels-tables", "--- one"], self.headings(done))
        self.assertIn("notices (do not block): boundaries", done.stdout)
        self.assertEqual("ALL PASSED", done.stdout.splitlines()[-1])

    def test_a_failed_guard_not_listed_as_a_notice_stops_the_run_before_any_job_after_every_guard_ran(self) -> None:
        done = self.run_check(FAIL_GUARDS="ruff", STUB_NOTICES="boundaries")
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("--- ruff FAILED (", done.stdout)
        self.assertIn("guards FAILED: ruff", done.stdout)
        self.assertNotIn("--- one", done.stdout)
        self.assertNotIn("ran ", done.stdout)
        self.assertTrue(done.stdout.splitlines()[-1].startswith("FAILED"))
        self.assertEqual(len(NAMES), done.stdout.count("\nguard "))

    def test_a_notice_guard_that_crashes_or_exits_2_still_fails(self) -> None:
        # why: a guard fails closed; only a ratchet's own exit 1 is a notice
        # why: KILL_GUARDS kills run_guard's subshell, so no rc is written (#2958 round-2 review)
        for env in (
            {"CRASH_GUARDS": "boundaries"},
            {"EXIT2_GUARDS": "boundaries"},
            {"NOHART_GUARDS": "boundaries"},
            {"KILL_GUARDS": "boundaries"},
        ):
            with self.subTest(env=env):
                done = self.run_guards(STUB_NOTICES="boundaries", CHECK_ONLY="^boundaries$", **env)
                self.assertEqual(1, done.returncode, done.stdout + done.stderr)
                self.assertIn("--- boundaries FAILED (", done.stdout)

    def test_in_github_a_notice_is_a_warning_outside_the_stopped_log(self) -> None:
        done = self.run_guards(
            FAIL_GUARDS="boundaries", NOTICE_LINES="ruff", STUB_NOTICES="boundaries", GITHUB_ACTIONS="true", CI="true"
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertIn("::warning title=boundaries (notice, does not block)::guard boundaries", lines)
        self.assertIn("::warning title=ruff (notice, does not block)::NOTICE: rose in ruff", lines)
        self.assertNotIn("::warning title=ruff (notice, does not block)::guard ruff", lines)
        resumed = [
            i for i, line in enumerate(lines) if line.startswith("::") and line.endswith("::") and "stop" not in line
        ]
        first = lines.index("::warning title=boundaries (notice, does not block)::guard boundaries")
        self.assertTrue(any(i < first for i in resumed), "the warning comes after the log's resume line")

    def test_a_guard_line_naming_python3_runs_on_py(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "py.log"
            py = Path(d) / "py"
            py.write_text(f'#!/bin/sh\necho "$*" >>"{log}"\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
            py.chmod(0o755)
            done = self.run_guards(PY=str(py), CHECK_ONLY="^(boundaries|ruff)$")
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)
            ran = log.read_text(encoding="utf-8").splitlines()
            self.assertIn("tools/g.py boundaries", ran)
            self.assertIn("tools/g.py ruff", ran)

    def test_go_on_runs_the_jobs_after_a_failed_guard(self) -> None:
        done = self.run_check(FAIL_GUARDS="ruff", CHECK_GUARDS="go-on")
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("--- ruff FAILED (", done.stdout)
        self.assertIn("--- one (", done.stdout)
        self.assertEqual("FAILED", done.stdout.splitlines()[-1])

    def test_elsewhere_runs_no_guard(self) -> None:
        done = self.run_check(CHECK_GUARDS="elsewhere", FAIL_GUARDS="ruff")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["--- panels-tables", "--- one"], self.headings(done))

    def test_pool_queues_the_guards_as_jobs_behind_the_panels_jobs_and_a_notice_is_no_failure(self) -> None:
        done = self.run_check(
            CHECK_GUARDS="pool",
            FAIL_GUARDS="boundaries ruff",
            STUB_NOTICES="boundaries",
            CHECK_ONLY="^(boundaries|ruff|one|panels-tables)$",
        )
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertEqual(
            ["--- panels-tables", "--- ruff FAILED", "--- boundaries NOTICE", "--- one"], self.headings(done)
        )
        self.assertNotIn("EARLY FAILURE: boundaries", done.stdout)
        self.assertNotIn("guards FAILED", done.stdout)

    def test_an_unknown_mode_stops_the_run(self) -> None:
        done = self.run_check(CHECK_GUARDS="sometimes")
        self.assertEqual(2, done.returncode, done.stdout + done.stderr)
        self.assertIn("CHECK_GUARDS=sometimes", done.stderr)
        self.assertNotIn("ran ", done.stdout)

    def test_a_guard_the_manifest_does_not_list_stops_before_any_guard_with_exit_2_even_with_go_on(self) -> None:
        for how in ("first", "go-on"):
            with self.subTest(how=how):
                done = self.run_check(
                    STUB_STATIC=GUARD_LINES.replace("boundaries python3", "habit python3") + POOL, CHECK_GUARDS=how
                )
                self.assertEqual(2, done.returncode, done.stdout + done.stderr)
                self.assertIn("STOP: guard boundaries is no step", done.stdout)
                self.assertIn("guards.sh exit 2", done.stdout)
                self.assertNotIn("guard ruff", done.stdout)
                self.assertNotIn("--- one", done.stdout)

    def test_off_ci_a_guard_that_passed_on_the_same_tree_is_skipped_until_the_tree_changes(self) -> None:
        with tempfile.TemporaryDirectory() as cache:
            env = {"GUARD_STAMPS": "1", "HART_CACHE_DIR": cache, "CHECK_ONLY": "^(boundaries|ruff)$"}
            first = self.run_guards(**env)
            self.assertEqual(2, first.stdout.count("\nguard "), first.stdout)
            again = self.run_guards(**env, FAIL_GUARDS="boundaries")
            self.assertEqual(0, again.returncode, again.stdout + again.stderr)
            self.assertIn("boundaries: current, skipped", again.stdout)
            self.assertEqual(0, again.stdout.count("\nguard "))
            self.s.write("tools/new.txt", "x\n")
            try:
                changed = self.run_guards(**env, FAIL_GUARDS="boundaries")
            finally:
                (self.s.repo / "tools/new.txt").unlink()
            self.assertEqual(1, changed.returncode, changed.stdout + changed.stderr)
            self.assertIn("--- boundaries FAILED", changed.stdout)
            other_body = self.run_guards(**env, FAIL_GUARDS="boundaries", HART_PR_BODY="AGENTS.md grows: x")
            self.assertIn("--- boundaries FAILED", other_body.stdout)
            in_ci = self.run_guards(**env, CI="true", FAIL_GUARDS="boundaries")
            self.assertIn("--- boundaries FAILED", in_ci.stdout)

    def guard_rows(self, log: Path, run: Callable[..., subprocess.CompletedProcess], **env: str) -> list[list[str]]:
        done = run(HART_TIMINGS_HOST="", HART_STEP_TIMINGS_LOG=str(log), CHECK_ONLY="^(boundaries|ruff)$", **env)
        self.assertIn("--- ruff", done.stdout, done.stdout + done.stderr)
        rows = [line.split("\t") for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        log.unlink(missing_ok=True)
        return [r[1:3] + r[4:] for r in rows if r[2] in ("boundaries", "ruff")]

    def test_off_ci_each_guard_writes_a_timing_row_with_its_result_and_worktree(self) -> None:
        self.s.write("factory/pipeline/step_timings.sh", (ROOT / "factory/pipeline/step_timings.sh").read_text())
        try:
            with tempfile.TemporaryDirectory() as cache:
                log, folder = Path(cache) / "t.tsv", self.s.repo.name
                stamps = {"GUARD_STAMPS": "1", "HART_CACHE_DIR": cache, "SCHEMATIC_CACHE": ""}
                self.assertEqual(
                    [["check", "ruff", "ok", "cold", folder], ["check", "boundaries", "failed", "cold", folder]],
                    self.guard_rows(log, self.run_guards, FAIL_GUARDS="boundaries", **stamps),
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
