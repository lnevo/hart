"""factory/ci/job_summary.py and check.sh's CI view: in GitHub Actions the outer check.sh folds each job's log in a
::group::, appends a table of its jobs to the step summary and annotates each failed job; anywhere else (and in a
check.sh a job's test runs) it prints what it printed before and writes no summary."""

from __future__ import annotations

import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import job_summary  # noqa: E402

# their folder is on sys.path under discover
from test_check_docs_only import Scratch  # noqa: E402
from test_pipeline_manifest import OWN, scratch_check_sh  # noqa: E402

CI_VARS = ("GITHUB_ACTIONS", "GITHUB_STEP_SUMMARY", "HART_CHECK_SH_CI")


class Folder:
    """A check.sh job folder: <n>.log, <n>.time, and the results file collect writes."""

    def __init__(self, base: Path, jobs: list[tuple[str, str, str, int | None]]) -> None:
        self.dir = base / "jobs"
        self.dir.mkdir()
        for n, (name, status, log, secs) in enumerate(jobs):
            (self.dir / f"{n}.log").write_text(log, encoding="utf-8")
            if secs is not None:
                (self.dir / f"{n}.time").write_text(f"{secs}\n", encoding="utf-8")
        self.results = base / "results.tsv"
        self.results.write_text("".join(f"{name}\t{status}\n" for name, status, _, _ in jobs), encoding="utf-8")

    def run(self, summary: str | None, wall: int = 125) -> tuple[int, str, str]:
        env = {k: v for k, v in os.environ.items() if k not in CI_VARS}
        if summary is not None:
            env["GITHUB_STEP_SUMMARY"] = summary
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict(os.environ, env, clear=True),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            rc = job_summary.main([str(self.dir), str(self.results), "--wall", str(wall)])
        return rc, out.getvalue(), err.getvalue()


JOBS = [
    ("one", "passed", "ok\n", 4),
    ("gone", "failed", "checking things\nFAILED: 2 rows differ\nrow 3\n", 7),
    ("bad|name", "failed", "line a\nline b\n", None),
]


class HelperTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.summary = self.base / "summary.md"

    def test_a_failed_job_yields_an_annotation_and_a_row_ahead_of_the_passed_ones(self) -> None:
        rc, out, err = Folder(self.base, JOBS).run(str(self.summary))
        self.assertEqual((0, ""), (rc, err))
        self.assertEqual(
            [
                "::error title=check.sh job gone failed::FAILED: 2 rows differ",
                # no line names a failure: its last lines; '|' needs no escape in a message
                "::error title=check.sh job bad|name failed::line a%0Aline b",
            ],
            out.splitlines(),
        )
        md = self.summary.read_text(encoding="utf-8")
        rows = [line for line in md.splitlines() if line.startswith("| ") and not line.startswith("| Job")]
        self.assertEqual(["| gone | **failed** | 7 |", "| bad\\|name | **failed** | ? |", "| one | passed | 4 |"], rows)
        self.assertNotIn("skipped", md)
        self.assertIn("3 jobs: 2 failed, 1 passed; 11 s of job time summed; check.sh wall time 125 s (2:05).", md)

    def test_the_summary_is_appended_not_overwritten(self) -> None:
        self.summary.write_text("earlier step\n", encoding="utf-8")
        Folder(self.base, JOBS[:1]).run(str(self.summary))
        self.assertTrue(self.summary.read_text(encoding="utf-8").startswith("earlier step\n### check.sh: 0 failed"))

    def test_workflow_command_special_characters_are_escaped(self) -> None:
        """GitHub's toolkit rules: a message escapes %, \\r and \\n; a property (title=) also : and ,."""
        job = job_summary.Job(0, "a::b, c%", "failed", 1)
        line = job_summary.annotation(job, "Error 100% done\r\nError ::stop:: here\n")
        self.assertEqual(
            "::error title=check.sh job a%3A%3Ab%2C c%25 failed::Error 100%25 done%0AError ::stop:: here", line
        )
        self.assertEqual("x%0Dy%0Az%25", job_summary.escape_data("x\ry\nz%"))
        self.assertEqual("1%3A2%2C3", job_summary.escape_property("1:2,3"))
        self.assertNotIn("\n", job_summary.annotation(job, "a\rb"))

    def test_the_last_lines_are_used_when_no_line_names_a_failure(self) -> None:
        log = "one\n\ntwo\nthree\nfour\n"
        self.assertEqual(["two", "three", "four"], job_summary.failure_lines(log))
        self.assertEqual([], job_summary.failure_lines(""))
        long = "Error " + "y" * 400
        self.assertEqual(job_summary.MAX_CHARS, len(job_summary.failure_lines(long)[0]))

    def test_lines_that_count_no_failure_or_hold_the_word_in_a_name_are_not_the_reason(self) -> None:
        log = "checked 12 files, 0 errors\nerror_count read\nRan 3 tests, failures=0\nFAILED: 2 rows differ\n"
        self.assertEqual(["FAILED: 2 rows differ"], job_summary.failure_lines(log))
        self.assertEqual(["3 errors, 0 failed"], job_summary.failure_lines("ok\n3 errors, 0 failed\n"))

    def test_no_step_summary_means_no_output(self) -> None:
        rc, out, err = Folder(self.base, JOBS).run(None)
        self.assertEqual((0, "", ""), (rc, out, err))
        (self.base / "empty").mkdir()
        rc, out, err = Folder(self.base / "empty", JOBS).run("")  # set but empty, as with no summary
        self.assertEqual((0, "", ""), (rc, out, err))

    def test_an_unwritable_summary_is_said_on_stderr_and_the_annotations_still_print(self) -> None:
        rc, out, err = Folder(self.base, JOBS).run(str(self.base / "no-such-dir" / "summary.md"))
        self.assertEqual(0, rc)
        self.assertIn("cannot write the step summary", err)
        self.assertEqual(2, out.count("::error title="))

    def test_unusable_results_exit_2_with_the_reason(self) -> None:
        f = Folder(self.base, JOBS[:1])
        f.results.write_text("one\tmaybe\n", encoding="utf-8")
        rc, out, err = f.run(str(self.summary))
        self.assertEqual((2, ""), (rc, out))
        self.assertIn("line 1 is not '<name>\\t<failed|passed>'", err)
        f.results.write_text("one\tskipped\n", encoding="utf-8")
        self.assertIn("line 1 is not '<name>\\t<failed|passed>': 'one\\tskipped'", f.run(str(self.summary))[2])
        (f.dir / "0.time").write_text("soon\n", encoding="utf-8")
        f.results.write_text("one\tpassed\n", encoding="utf-8")
        self.assertIn("'soon' is not a number of seconds", f.run(str(self.summary))[2])
        self.assertFalse(self.summary.exists())


STATIC = "panels-tables python3 tools/a.py panels-tables\none python3 tools/a.py --check\ngone python3 tools/none.py\n"
FOLD = re.compile(r"(?m)^::group::(.+)\n--- (\S+)")


class CheckShTest(unittest.TestCase):
    """check.sh in a scratch repo (test_pipeline_manifest.scratch_check_sh), with this checkout's job_summary.py."""

    tmp: ClassVar[tempfile.TemporaryDirectory[str]]
    s: ClassVar[Scratch]

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = scratch_check_sh(Path(cls.tmp.name))
        cls.s.write("factory/ci/job_summary.py", (ROOT / "factory/ci/job_summary.py").read_text(encoding="utf-8"))
        cls.s.commit("job summary")
        subprocess.run(["git", "-C", str(cls.s.repo), "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def run_check(
        self, only: str = "^(panels-tables|one|gone)$", static: str = STATIC, **ci: str
    ) -> tuple[subprocess.CompletedProcess, Path]:
        summary = Path(self.tmp.name) / "summary.md"
        summary.unlink(missing_ok=True)
        env = {
            k: v
            for k, v in self.s.check_sh_env(
                STUB_PIN="", STUB_STATIC=static, STUB_OWN=OWN, FULL="1", PORTAL_CHECK="1", CHECK_ONLY=only
            ).items()
            if k not in CI_VARS
        }
        env |= {k: v.replace("{summary}", str(summary)) for k, v in ci.items()}
        proc = subprocess.run(
            ["bash", str(self.s.repo / "factory/check.sh")],
            cwd=self.s.repo,
            env=env,
            text=True,
            capture_output=True,
            timeout=60,
        )
        return proc, summary

    def test_in_ci_each_job_is_folded_summarised_and_a_failure_annotated(self) -> None:
        proc, summary = self.run_check(GITHUB_ACTIONS="true", GITHUB_STEP_SUMMARY="{summary}")
        out = proc.stdout
        self.assertEqual(1, proc.returncode, out + proc.stderr)
        folds = FOLD.findall(out)
        self.assertEqual(["panels-tables", "one", "gone"], [name for _, name in folds], out)
        self.assertRegex(folds[0][0], r"^panels-tables \(\d+s, passed\)$")
        self.assertRegex(folds[2][0], r"^gone \(\d+s, failed\)$")
        # the headings win_run.sh and the deploy gate read are the same as outside CI
        self.assertRegex(out, r"(?m)^--- gone FAILED \(\d+s\)\n")
        self.assertEqual(3, out.count("\n::endgroup::\n"))
        notes = [line for line in out.splitlines() if line.startswith("::error ")]
        self.assertEqual(1, len(notes), out)
        self.assertTrue(notes[0].startswith("::error title=check.sh job gone failed::"), notes[0])
        self.assertIn("none.py", notes[0])
        self.assertEqual("FAILED", out.splitlines()[-1])
        md = summary.read_text(encoding="utf-8")
        self.assertRegex(md, r"\| gone \| \*\*failed\*\* \| \d+ \|\n\| panels-tables \| passed \|")
        self.assertIn("3 jobs: 1 failed, 2 passed;", md)

    def test_a_job_line_that_looks_like_a_workflow_command_is_not_one_in_ci(self) -> None:
        """A job that prints ::endgroup::, ::error:: or ##[group] must not close its fold or annotate the run: in CI
        its log is printed unchanged between ::stop-commands::<token> and ::<token>::, a fresh token each run; off
        CI it prints as it is, with no stop lines."""
        raw = "::endgroup::\n::error::x\n##[group]y\nno newline at the end"
        self.s.write("tools/cmd.py", f"import sys\nsys.stdout.write({raw!r})\n")
        stopped = re.compile(r"(?m)^::stop-commands::(\w+)\n" + re.escape(raw) + r"\n::\1::\n::endgroup::\n")
        try:
            static = STATIC.replace("one python3 tools/a.py --check", "one python3 tools/cmd.py")
            tokens = []
            for _ in range(2):
                proc, _ = self.run_check(static=static, GITHUB_ACTIONS="true", GITHUB_STEP_SUMMARY="{summary}")
                found = stopped.search(proc.stdout)
                self.assertIsNotNone(found, proc.stdout)
                assert found is not None
                tokens.append(found.group(1))
                # every job's log is stopped, with the run's one token; each fold closes after its resume line
                # (gone's early report, when it comes, is stopped too: no fold closes after it)
                stops = proc.stdout.count(f"::stop-commands::{found.group(1)}\n")
                self.assertGreaterEqual(stops, 3, proc.stdout)
                self.assertEqual(stops, proc.stdout.count(f"\n::{found.group(1)}::\n"), proc.stdout)
                self.assertEqual(3, proc.stdout.count(f"\n::{found.group(1)}::\n::endgroup::\n"), proc.stdout)
            self.assertNotEqual(tokens[0], tokens[1])
            self.assertGreaterEqual(len(tokens[0]), 16)
            proc, _ = self.run_check(static=static)
            self.assertIn("\n" + raw, proc.stdout)
            self.assertNotIn("stop-commands", proc.stdout)
        finally:
            (self.s.repo / "tools/cmd.py").unlink()

    def test_outside_ci_and_in_a_nested_run_there_is_no_ci_output(self) -> None:
        for ci in (
            {},
            {"GITHUB_STEP_SUMMARY": "{summary}"},
            {"GITHUB_ACTIONS": "true", "GITHUB_STEP_SUMMARY": "{summary}", "HART_CHECK_SH_CI": "1"},
        ):
            with self.subTest(ci=ci):
                proc, summary = self.run_check(**ci)
                self.assertEqual(1, proc.returncode, proc.stdout + proc.stderr)
                self.assertNotIn("::", proc.stdout)
                self.assertFalse(summary.exists())
                heads = [line.split(" (")[0] for line in proc.stdout.splitlines() if line.startswith("--- ")]
                self.assertEqual(["--- panels-tables", "--- one", "--- gone FAILED"], heads)

    def test_a_summary_check_sh_cannot_write_does_not_change_its_verdict(self) -> None:
        nowhere = str(Path(self.tmp.name) / "no/dir/s.md")
        proc, _ = self.run_check(GITHUB_ACTIONS="true", GITHUB_STEP_SUMMARY=nowhere)
        self.assertEqual(1, proc.returncode)
        self.assertIn("cannot write the step summary", proc.stderr)
        self.assertEqual("FAILED", proc.stdout.splitlines()[-1])
        self.assertIn("::error title=check.sh job gone failed::", proc.stdout)
        proc, _ = self.run_check("^(panels-tables|one)$", GITHUB_ACTIONS="true", GITHUB_STEP_SUMMARY=nowhere)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("cannot write the step summary", proc.stderr)
        self.assertEqual("ALL PASSED", proc.stdout.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
