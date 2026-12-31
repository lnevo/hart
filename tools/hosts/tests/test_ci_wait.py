"""The Pi deploy's wait of docs/hosts/DEPLOY.md, G0c (ci_wait.py); the site list's tests: test_site_wait.py."""

from __future__ import annotations

import io
import json
import sys
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout

from ci_pass_fixtures import RUN_ID, SLUG, GhRepoCase, git
from hartlib import root

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/deploy")
    import ci_pass
    import ci_wait

URL = f"https://github.com/{SLUG}/actions/runs/{RUN_ID}"


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += max(s, 1.0)


class WaitCase(GhRepoCase):
    def answers(self, *runs: dict | None) -> None:
        # why: each poll reads the next answer (None: no run yet), the last one from then on
        replies = [
            {"total_count": 0, "workflow_runs": []}
            if r is None
            else {"total_count": 1, "workflow_runs": [self.gh.run(html_url=URL, **r)]}
            for r in runs
        ]
        real = self.gh.__call__

        def gh(args: list[str], timeout: int) -> str:
            if not args[3].endswith("/jobs"):
                self.gh.runs = replies.pop(0) if len(replies) > 1 else replies[0]
            return real(args, timeout)

        self.ask = gh

    def wait(self, limits: ci_wait.Limits = ci_wait.Limits()) -> tuple[bool, str, str, FakeClock]:
        clock = FakeClock()
        err = io.StringIO()
        with redirect_stderr(err):
            red, line = ci_wait.wait_for_main(
                self.sha, self.repo, self.ask, limits, ci_wait.Clock(clock.now, clock.sleep)
            )
        return red, line, err.getvalue(), clock


PENDING = {"status": "in_progress", "conclusion": None}


class PiWaitTest(WaitCase):
    def test_pending_then_success_goes_on(self) -> None:
        self.answers(PENDING, PENDING, {})
        red, line, err, clock = self.wait()
        self.assertFalse(red)
        self.assertEqual(f"main red check: main's push run for {self.sha[:12]} passed ({URL})", line)
        self.assertIn(f"waiting for main's push run for {self.sha[:12]}: it is in_progress ({URL})", err)
        self.assertEqual([ci_wait.POLL_SECONDS] * 2, clock.slept)

    def test_pending_then_failure_stops(self) -> None:
        self.answers(PENDING, {"conclusion": "failure"})
        red, line, _, _ = self.wait()
        self.assertTrue(red)
        self.assertTrue(line.startswith("STOP: main is red: "), line)

    def test_the_check_job_decides_while_the_run_goes_on(self) -> None:
        for conclusion, red, says in (
            ("success", False, "the check job of main's push run for"),
            ("failure", True, "STOP: main is red: the check job of the push run"),
            ("cancelled", True, "ended cancelled"),
        ):
            with self.subTest(conclusion=conclusion):
                self.answers(PENDING)
                self.gh.jobs = {
                    "jobs": [
                        {"name": "check", "status": "completed", "conclusion": conclusion},
                        {"name": "pyenv-warm", "status": "in_progress", "conclusion": None},
                    ]
                }
                got, line, _, clock = self.wait()
                self.assertEqual((red, []), (got, clock.slept))
                self.assertIn(says, line)

    def test_a_check_job_still_going_is_waited_for(self) -> None:
        self.answers(PENDING, {"conclusion": "failure"})
        self.gh.jobs = {"jobs": [{"name": "check", "status": "in_progress", "conclusion": None}]}
        red, _, _, clock = self.wait()
        self.assertEqual((True, [ci_wait.POLL_SECONDS]), (red, clock.slept))

    def test_a_finished_run_is_not_waited_for(self) -> None:
        self.answers({})
        red, line, err, clock = self.wait()
        self.assertFalse(red)
        self.assertIn("passed", line)
        self.assertEqual(("", []), (err, clock.slept))

    def test_a_run_still_going_at_the_limit_stops(self) -> None:
        self.answers(PENDING)
        red, line, _, clock = self.wait(ci_wait.Limits(wait=600, poll=20, no_run=90))
        self.assertTrue(red)
        self.assertEqual(
            f"STOP: main's push run of .github/workflows/check.yml for {self.sha[:12]} is still in_progress after "
            f"10 min ({URL}). Nothing was sent to any host. Deploy again once it finishes "
            "(HART_CI_WAIT_MINUTES=<n> waits longer).",
            line,
        )
        self.assertEqual(600, clock.t)

    def test_no_run_waits_the_grace_then_goes_on(self) -> None:
        self.answers(None)
        red, line, err, clock = self.wait(ci_wait.Limits(wait=600, poll=20, no_run=90))
        self.assertFalse(red)
        self.assertEqual(
            f"main red check: no push run of check.yml on main for {self.sha[:12]} after 90 s; not blocking", line
        )
        self.assertIn("has not started yet", err)

    def test_a_run_that_appears_is_waited_for(self) -> None:
        self.answers(None, PENDING, {"conclusion": "cancelled"})
        red, line, _, _ = self.wait()
        self.assertTrue(red)
        self.assertIn("ended cancelled", line)

    def test_github_unreadable_does_not_block(self) -> None:
        self.answers(PENDING)
        self.gh.fail["/workflows/check.yml/runs"] = ci_pass.Unreadable("gh is not installed")
        red, line, _, _ = self.wait()
        self.assertFalse(red)
        self.assertEqual("main red check: could not ask GitHub (gh is not installed); not blocking", line)

    def test_the_cli_exits_4_on_a_stop_and_0_otherwise(self) -> None:
        for runs, rc in (((PENDING, {"conclusion": "timed_out"}), 4), (({},), 0)):
            with self.subTest(rc=rc):
                self.answers(*runs)
                clock = FakeClock()
                out = io.StringIO()
                with redirect_stdout(out), redirect_stderr(io.StringIO()):
                    got = ci_wait.main(
                        ["--commit", self.sha], self.repo, self.ask, ci_wait.Clock(clock.now, clock.sleep)
                    )
                self.assertEqual(rc, got, out.getvalue())

    def test_a_bad_commit_or_call_does_not_block(self) -> None:
        for argv in (["--commit", "abc"], ["--nope"]):
            with self.subTest(argv=argv):
                out = io.StringIO()
                with redirect_stdout(out), redirect_stderr(io.StringIO()):
                    self.assertEqual(0, ci_wait.main(argv, self.repo, self.gh))
                self.assertIn("not blocking", out.getvalue())


class EnvSecondsTest(unittest.TestCase):
    def test_a_set_value_is_scaled_and_a_bad_or_negative_one_gives_the_default(self) -> None:
        for given, want in (("2", 120.0), ("0", 0.0), ("-1", 9.0), ("x", 9.0), ("", 9.0)):
            with self.subTest(given=given), unittest.mock.patch.dict("os.environ", {"HART_X_TEST": given}):
                self.assertEqual(want, ci_wait.env_seconds("HART_X_TEST", 9.0, 60))


class SiteCliTest(GhRepoCase):
    def test_the_cli_without_a_need_asks_once_and_does_not_wait_for_a_pending_run(self) -> None:
        self.gh.runs = {"total_count": 1, "workflow_runs": [self.gh.run(**PENDING)]}
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            manifest = self.repo / ".deploy-manifest.json"
            manifest.write_text(json.dumps({"deploy": {"commit": self.sha}}), encoding="utf-8")
            rc = ci_wait.main(["--commit", self.sha, "--site", str(manifest)], self.repo, self.gh)
        self.assertEqual(0, rc)
        self.assertIn("not waiting for it, not blocking", out.getvalue())
        self.assertEqual(1, len(self.gh.calls))


class ChangesSinceTest(GhRepoCase):
    def test_only_a_folder_that_held_a_feed_is_an_old_feed_folder(self) -> None:
        for rel in ("www/page/index.html", "www/runs/a.json"):
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / rel).write_text("x", encoding="utf-8")
        git(self.repo, "add", "www")
        git(self.repo, "commit", "-q", "-m", "a page and a feed")
        base = git(self.repo, "rev-parse", "HEAD")
        for rel in ("www/page/feed.json", "www/runs/b.json"):
            (self.repo / rel).write_text("{}", encoding="utf-8")
        git(self.repo, "add", "www")
        git(self.repo, "commit", "-q", "-m", "two new json files")
        changes, old_dirs = ci_wait.changes_since(self.repo, base, git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(frozenset({"www/runs"}), old_dirs)
        self.assertEqual([("www/page/feed.json", ci_wait.site_wait.FEED)], ci_wait.site_wait.reasons(changes, old_dirs))


if __name__ == "__main__":
    unittest.main()
