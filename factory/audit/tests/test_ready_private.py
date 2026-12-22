"""make ready's plan checks (factory/agent/ready_private.py): docs/pipeline-map/checks-and-remote.md"""

from __future__ import annotations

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

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent")
import ready_private as P  # noqa: E402
from ready_text import ReadyError  # noqa: E402

PY = sys.executable
PLAN_TEST = """import unittest
from pathlib import Path

PLAN = Path({plan!r})


@unittest.skipUnless(PLAN.exists(), "the owner{apos}s plan 5.3c is not on this machine")
class Plan(unittest.TestCase):
    def test_reads_it(self) -> None:
        self.assertTrue(PLAN.exists())
"""


class PlanChecks(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.plan = self.repo / "plan.any"
        self.plan.write_text("plan\n")
        self.jobs = "job-a\njob-b\n"
        self.lines = "job-a python3 -c print(1)\njob-b env X=1 python3 -c print(2)\nother python3 elsewhere.py\n"
        self.said: list[str] = []
        self.write_test(self.plan)

    def write_test(self, plan: Path) -> None:
        (self.repo / "tests").mkdir(exist_ok=True)
        (self.repo / "tests/test_plan.py").write_text(PLAN_TEST.format(plan=str(plan), apos="'"))
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "add", "tests/test_plan.py"], cwd=self.repo, check=True)

    def out_of(self, _repo: Path, argv: tuple[str, ...], _what: str) -> str:
        return {P.PRIVATE_JOBS: self.jobs, P.JOB_LINES: self.lines}[argv]

    def check(self, subs: tuple[str, ...] = ("true",)) -> None:
        with (
            mock.patch.object(P, "out_of", self.out_of),
            mock.patch.object(P, "PY", PY),
            mock.patch.object(P, "SUBMODULES", subs),
        ):
            P.plan_checks(self.repo, self.said.append)

    def test_the_submodules_are_checked_out_in_this_checkout_first(self) -> None:
        # why: an Agent-tool worktree has no schematic-maps submodule until something checks it out (#3057)
        self.check((PY, "-c", "import sys, pathlib; pathlib.Path(sys.argv[1], 'subs-ran').write_text(sys.argv[1])"))
        self.assertEqual(str(self.repo), (self.repo / "subs-ran").read_text())
        self.assertEqual("plan checks: 3 passed with the plan file", self.said[-1])

    def test_a_failed_submodule_checkout_is_said_and_the_checks_still_run(self) -> None:
        self.check((PY, "-c", "import sys; sys.exit('no network')"))
        self.assertIn("the submodules could not be checked out: no network", self.said[0])
        self.assertEqual("plan checks: 3 passed with the plan file", self.said[-1])

    def test_a_targeted_run_passes_and_names_every_step(self) -> None:
        self.check()
        self.assertEqual("plan checks on the Mac: job-a, job-b, plan test tests/test_plan.py", self.said[0])
        self.assertEqual("plan checks: 3 passed with the plan file", self.said[-1])

    def test_the_plan_file_missing_fails_every_step_that_reads_it(self) -> None:
        self.lines = "job-a python3 -c \"print('plan lengths: no plan file x.any')\"\njob-b python3 -c print(2)\n"
        self.write_test(self.repo / "gone.any")
        with self.assertRaises(ReadyError) as caught:
            self.check()
        text = str(caught.exception)
        self.assertIn("2 of 3 failed; no PR opens", text)
        self.assertEqual(2, text.count("is the plan file on this Mac? REMOTE=1"))

    def test_a_job_that_says_skipped_or_no_plan_file_fails_though_it_exits_0(self) -> None:
        for said in ("'levels_svg: SKIPPED, not checked'", "'plan lengths: no plan file x.any'"):
            with self.subTest(said=said):
                self.lines = f'job-a python3 -c "print({said})"\njob-b python3 -c print(2)\n'
                with self.assertRaisesRegex(ReadyError, r"(?s)1 of 3 failed.*job-a skipped a check"):
                    self.check()

    def test_a_plan_test_reported_skipped_fails(self) -> None:
        self.write_test(self.repo / "elsewhere.any")
        with self.assertRaisesRegex(ReadyError, r"plan test tests/test_plan.py skipped a check \('... skipped \"the"):
            self.check()

    def test_every_step_runs_and_each_failure_is_named(self) -> None:
        self.lines = "job-a python3 -c exit(3)\njob-b bash -c 'exit 4'\n"
        with self.assertRaises(ReadyError) as caught:
            self.check()
        text = str(caught.exception)
        self.assertIn("2 of 3 failed; no PR opens", text)
        self.assertIn("job-a failed (3)", text)
        self.assertIn("job-b failed (4)", text)

    def test_no_job_or_a_job_check_sh_lacks_stops(self) -> None:
        for jobs, lines, want in (
            ("", self.lines, "names no job that reads a private file"),
            ("job-a\njob-c\n", self.lines, "check.sh has no job job-c"),
        ):
            with self.subTest(want=want):
                self.jobs, self.lines = jobs, lines
                with self.assertRaisesRegex(ReadyError, want):
                    self.check()

    def test_no_plan_test_file_stops(self) -> None:
        (self.repo / "tests/test_plan.py").write_text("import unittest\n")
        with self.assertRaisesRegex(ReadyError, "no test file skips without the plan"):
            self.check()

    def test_a_command_that_fails_names_what_could_not_be_read(self) -> None:
        with self.assertRaisesRegex(ReadyError, "the jobs could not be read \\(1\\); REMOTE=1"):
            P.out_of(self.repo, (PY, "-c", "raise SystemExit(1)"), "the jobs")


class JobArgv(unittest.TestCase):
    def test_python3_runs_under_this_venv_as_check_sh_runs_it(self) -> None:
        for words, want in (
            (["python3", "a.py", "--check"], [P.PY, "a.py", "--check"]),
            (["env", "X=1", "python3", "a.py"], ["env", "X=1", P.PY, "a.py"]),
            (["bash", "b.sh"], ["bash", "b.sh"]),
        ):
            with self.subTest(words=words):
                self.assertEqual(want, P.job_argv("j", words))

    def test_another_program_stops(self) -> None:
        for words in (["node", "a.js"], ["env", "X=1", "node", "a.js"]):
            with self.subTest(words=words), self.assertRaisesRegex(ReadyError, "not python3, env ... python3 or bash"):
                P.job_argv("j", words)


class ThisRepo(unittest.TestCase):
    def test_the_jobs_come_from_the_declarations_and_check_sh_runs_each(self) -> None:
        names = P.lines(P.out_of(ROOT, P.PRIVATE_JOBS, "jobs"))
        steps = dict(P.job_steps(ROOT))
        self.assertTrue(names)
        self.assertEqual(sorted(names), sorted(steps))
        self.assertTrue(all(argv[0] == P.PY for argv in steps.values()), steps)

    def test_the_plan_tests_are_found_by_their_skip(self) -> None:
        found = [name.removeprefix("plan test ") for name, _ in P.test_steps(ROOT)]
        self.assertTrue(found)
        for rel in found:
            self.assertRegex((ROOT / rel).read_text(encoding="utf-8"), P.PLAN_SKIP)


if __name__ == "__main__":
    unittest.main()
