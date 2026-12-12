from __future__ import annotations

import io
import os
import subprocess
import sys
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout

from ci_pass_fixtures import (
    ROOT,
    RUN_ID,
    SLUG,
    FakeGitHub,
    GhRepoCase,
    ci_pass,
    git,
)


class MainRedTest(GhRepoCase):
    """--main-red (the gate's G0c): exit 4 only for a finished push run on main that ended failure, cancelled or
    timed_out; exit 0 with the reason for every other case, a bad commit and a bug here included."""

    URL = f"https://github.com/{SLUG}/actions/runs/{RUN_ID}"
    NOT_BLOCKING = ci_pass.NOT_BLOCKING

    def red(self, sha: str | None = None) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            rc = ci_pass.main(["--main-red", "--commit", sha or self.sha], root=self.repo, gh=self.gh)
        return rc, out.getvalue()

    def newest(self, **over) -> None:
        """The newest run for the commit takes `over`; an older passing run stands beside it."""
        self.gh.runs = {"total_count": 2, "workflow_runs": [self.gh.run(id=100, run_number=6), self.gh.run(**over)]}

    def test_a_red_run_stops_and_names_it(self) -> None:
        for conclusion in ci_pass.RED:
            with self.subTest(conclusion=conclusion):
                self.newest(conclusion=conclusion, html_url=self.URL)
                rc, out = self.red()
                self.assertEqual(4, rc, out)
                self.assertEqual(
                    f"STOP: main is red: the push run of .github/workflows/check.yml on main for "
                    f"{self.sha[:12]} ended {conclusion} ({self.URL}). Fix forward or revert first, then "
                    "deploy the fixed main. Nothing was sent to any host.\n",
                    out,
                )

    def test_the_url_falls_back_to_the_run_id(self) -> None:
        self.newest(conclusion="failure")
        rc, out = self.red()
        self.assertEqual(4, rc)
        self.assertIn(f"({self.URL})", out)

    def test_odd_fields_on_an_older_run_or_a_link_still_stop_a_red_main(self) -> None:
        """Only the newest run is read as a record, and a link that is not a string is no link: neither turns a red
        main into an unreadable reply that lets the deploy go on."""
        self.gh.runs = {
            "total_count": 2,
            "workflow_runs": [
                self.gh.run(id="x", run_number=6, status=7, conclusion=[], html_url=5),
                self.gh.run(conclusion="failure", html_url={"href": self.URL}),
            ],
        }
        rc, out = self.red()
        self.assertEqual(4, rc, out)
        self.assertIn(f"ended failure ({self.URL})", out)

    def test_help_with_main_red_keeps_stdout_to_the_gates_line(self) -> None:
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    rc = ci_pass.main(["--main-red", flag], root=self.repo, gh=self.gh)
                self.assertEqual(0, rc)
                self.assertEqual(f"main red check: help only, no check; {self.NOT_BLOCKING}\n", out.getvalue())
                self.assertIn("usage: ci_pass.py", err.getvalue())
                self.assertEqual([], self.gh.calls)

    def test_a_green_run_passes(self) -> None:
        self.newest(html_url=self.URL)
        self.assertEqual((0, f"main red check: main's push run for {self.sha[:12]} passed ({self.URL})\n"), self.red())
        self.assertEqual(1, len(self.gh.calls), "asked more than the runs list")

    def test_a_run_still_going_is_not_waited_for(self) -> None:
        for status in ("queued", "in_progress", "waiting"):
            with self.subTest(status=status):
                self.newest(status=status, conclusion=None)
                rc, out = self.red()
                self.assertEqual(0, rc, out)
                self.assertEqual(
                    f"main red check: main's push run for {self.sha[:12]} is {status} ({self.URL}); "
                    f"not waiting for it, {self.NOT_BLOCKING}\n",
                    out,
                )

    def test_an_older_red_run_does_not_count_when_the_newest_passed(self) -> None:
        self.gh.runs = {
            "total_count": 2,
            "workflow_runs": [self.gh.run(), self.gh.run(id=100, run_number=6, conclusion="failure")],
        }
        self.assertEqual(0, self.red()[0])

    def test_another_ending_goes_on(self) -> None:
        for conclusion in ("startup_failure", "neutral", "skipped", "action_required", "stale", None):
            with self.subTest(conclusion=conclusion):
                self.newest(conclusion=conclusion)
                rc, out = self.red()
                self.assertEqual(0, rc, out)
                self.assertIn(
                    f"ended {conclusion} ({self.URL}), not failure, cancelled, timed_out; {self.NOT_BLOCKING}", out
                )

    def test_no_run_yet_for_the_commit_does_not_block(self) -> None:
        """Not queued yet, a branch or a pull request's run only: none of them blocks."""
        for runs in (
            [],
            [self.gh.run(event="pull_request", conclusion="failure")],
            [self.gh.run(head_branch="feature", conclusion="failure")],
        ):
            with self.subTest(runs=runs):
                self.gh.runs = {"total_count": len(runs), "workflow_runs": runs}
                rc, out = self.red()
                self.assertEqual(0, rc, out)
                self.assertEqual(
                    f"main red check: no push run of check.yml on main for {self.sha[:12]} yet; {self.NOT_BLOCKING}\n",
                    out,
                )

    def test_a_github_error_does_not_block_and_is_named(self) -> None:
        for err in (
            "gh (the GitHub CLI) is not installed",
            "gh api -X failed (exit 1): HTTP 401: Bad credentials",
            "gh api -X took over 30 s",
        ):
            with self.subTest(err=err):
                self.gh.fail = {"/workflows/check.yml/runs": ci_pass.Unreadable(err)}
                rc, out = self.red()
                self.assertEqual(0, rc, out)
                self.assertEqual(f"main red check: could not ask GitHub ({err}); {self.NOT_BLOCKING}\n", out)
        for reply, text in (
            ("<html>", "is not JSON"),
            (
                {
                    "total_count": 1,
                    "workflow_runs": [
                        {
                            "head_sha": self.sha,
                            "event": "push",
                            "head_branch": "main",
                            "path": ".github/workflows/check.yml",
                            "run_number": 1,
                        }
                    ],
                },
                "has no str 'status'",
            ),
        ):
            with self.subTest(text=text):
                self.gh = FakeGitHub(self.sha)
                self.gh.runs = reply  # type: ignore[assignment]
                rc, out = self.red()
                self.assertEqual(0, rc, out)
                self.assertIn(text, out)
                self.assertTrue(out.startswith("main red check: could not ask GitHub ("), out)

    def test_an_origin_off_github_does_not_block(self) -> None:
        git(self.repo, "remote", "set-url", "origin", "https://example.invalid/owner/repo.git")
        rc, out = self.red()
        self.assertEqual(0, rc, out)
        self.assertIn("could not ask GitHub (origin is not a GitHub repository", out)
        self.assertEqual([], self.gh.calls)

    def test_hart_ci_repo_names_the_repository(self) -> None:
        """The site deploy's tests run in a repo whose origin is a local folder: HART_CI_REPO names the one to ask."""
        git(self.repo, "remote", "set-url", "origin", "/tmp/not-github.git")
        self.addCleanup(os.environ.pop, "HART_CI_REPO", None)
        os.environ["HART_CI_REPO"] = SLUG
        self.newest(conclusion="failure")
        self.assertEqual(4, self.red()[0])
        self.assertIn(f"repos/{SLUG}/actions/workflows/check.yml/runs", self.gh.calls[-1])
        os.environ["HART_CI_REPO"] = "not a slug"
        rc, out = self.red()
        self.assertEqual(0, rc)
        self.assertIn("HART_CI_REPO is not owner/name", out)

    def test_it_reads_no_checkout_state(self) -> None:
        """A dirty checkout or another HEAD does not hide a red main: the question is about the commit's run."""
        (self.repo / "tables.xml").write_text("edited\n", encoding="utf-8")
        other = "e" * 40
        self.gh = FakeGitHub(other)
        self.gh.runs = {"total_count": 1, "workflow_runs": [self.gh.run(conclusion="failure")]}
        self.assertEqual(4, self.red(other)[0])

    def test_a_bug_does_not_block_and_names_itself(self) -> None:
        def boom(args, timeout):
            raise KeyError("a bug")

        self.gh = boom  # type: ignore[assignment]
        rc, out = self.red()
        self.assertEqual(0, rc, out)
        self.assertEqual(f"main red check: failed for {self.sha[:12]}: KeyError: 'a bug'; {self.NOT_BLOCKING}\n", out)

    def test_a_bad_call_does_not_block(self) -> None:
        """A --main-red call argparse refuses still prints the gate's line and exits 0; without --main-red a bad call
        is exit 2, and an abbreviation does not stand for --main-red."""
        for argv, text in (
            (["--main-red"], "the following arguments are required: --commit"),
            (["--main-red", "--commit"], "argument --commit: expected one argument"),
            (["--main-red", "--commit", self.sha, "--extra"], "unrecognized arguments: --extra"),
        ):
            with self.subTest(argv=argv):
                out = io.StringIO()
                with redirect_stdout(out), redirect_stderr(out):
                    rc = ci_pass.main(argv, root=self.repo, gh=self.gh)
                self.assertEqual(0, rc, out.getvalue())
                self.assertEqual(f"main red check: a bad call ({text}); {self.NOT_BLOCKING}\n", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            rc = ci_pass.main(["--main", "--commit", self.sha], root=self.repo, gh=self.gh)
        self.assertEqual(2, rc, out.getvalue())
        self.assertIn("unrecognized arguments: --main", out.getvalue())
        self.assertEqual([], self.gh.calls)

    def test_a_bug_in_the_check_is_named_and_does_not_block(self) -> None:
        for bug in (TypeError("boom"), KeyError("k"), OSError("disk")):
            with unittest.mock.patch.object(ci_pass, "main_red", side_effect=bug):
                rc, out = self.red()
            self.assertEqual(0, rc, out)
            self.assertEqual(
                f"main red check: failed for {self.sha[:12]}: {type(bug).__name__}: {bug}; {self.NOT_BLOCKING}\n", out
            )

    def test_a_bug_in_the_g4_check_exits_3_with_its_reason(self) -> None:
        out = io.StringIO()
        with unittest.mock.patch.object(ci_pass, "decide", side_effect=ValueError("odd")), redirect_stdout(out):
            rc = ci_pass.main(["--commit", self.sha], root=self.repo, gh=self.gh)
        self.assertEqual(3, rc)
        self.assertEqual(f"ran G4: the CI pass check failed for {self.sha[:12]}: ValueError: odd\n", out.getvalue())

    def test_the_root_is_the_checkout_the_script_sits_in(self) -> None:
        self.assertEqual(ROOT.resolve(), ci_pass.ROOT)

    def test_a_crash_before_the_checks_handler_does_not_block(self) -> None:
        """A failure while the call is read, before main_red_verdict's own handler, still ends in the line."""
        out = io.StringIO()
        with (
            unittest.mock.patch.object(ci_pass, "parser", side_effect=RuntimeError("no parser")),
            redirect_stdout(out),
            redirect_stderr(out),
        ):
            rc = ci_pass.main(["--main-red", "--commit", self.sha], root=self.repo, gh=self.gh)
        self.assertEqual(0, rc, out.getvalue())
        self.assertEqual(
            f"main red check: failed before the check: RuntimeError: no parser; {self.NOT_BLOCKING}\n", out.getvalue()
        )

    def test_the_script_run_alone_prints_the_line_for_a_bad_call(self) -> None:
        done = subprocess.run(
            [sys.executable, str(ROOT / "tools/hosts/deploy/ci_pass.py"), "--main-red"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(
            f"main red check: a bad call (the following arguments are required: --commit); {self.NOT_BLOCKING}\n",
            done.stdout,
        )
        self.assertEqual("", done.stderr)

    def test_a_bad_commit_does_not_block(self) -> None:
        rc, out = self.red("HEAD")
        self.assertEqual(0, rc)
        self.assertEqual(
            f"main red check: --commit must be a full 40-character commit sha, not 'HEAD'; {self.NOT_BLOCKING}\n", out
        )
        self.assertEqual([], self.gh.calls)


if __name__ == "__main__":
    unittest.main()
