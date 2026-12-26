from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ci_pass_fixtures import (
    CHECK_ID,
    JOB_ID,
    PLUGIN_LINE,
    RUN_ID,
    SHARD_IDS,
    SLUG,
    TABLES,
    FakeGitHub,
    GhRepoCase,
    check_one,
    ci_pass,
    edited,
    fixture,
    git,
    job_block,
    other_shard,
    unfolded,
)


class CiPassTest(GhRepoCase):
    # ---- the pass ----

    def test_a_full_pass_for_this_commit_skips(self) -> None:
        rc, out = self.verdict()
        self.assertEqual(0, rc, out)
        self.assertEqual(f"skipped G4: CI full pass for {self.sha[:12]} (check.yml run {RUN_ID})\n", out)
        self.assertIn(f"head_sha={self.sha}", self.gh.calls[0])

    def test_the_ssh_origin_url_is_read_too(self) -> None:
        git(self.repo, "remote", "set-url", "origin", f"git@github.com:{SLUG}.git")
        self.assertEqual(0, self.verdict()[0])

    # ---- the commit ----

    def test_a_pass_for_another_commit_does_not_count(self) -> None:
        self.gh.runs["workflow_runs"] = [self.gh.run(head_sha="f" * 40)]
        self.assert_runs_g4("CI has no push run")

    def test_the_checkout_at_another_commit_does_not_count(self) -> None:
        rc, out = self.verdict("e" * 40)
        self.assertEqual(1, rc)
        self.assertIn(f"the checkout is at {self.sha[:12]}, not the commit eeeeeeeeeeee", out)
        self.assertEqual([], self.gh.calls, "asked GitHub about a commit the checkout is not")

    def test_an_uncommitted_file_does_not_count(self) -> None:
        (self.repo / "tables.xml").write_text("edited\n", encoding="utf-8")
        self.assert_runs_g4("1 uncommitted or untracked path(s) (first: ?? tables.xml)")
        self.assertEqual([], self.gh.calls)

    def test_a_pull_request_or_branch_run_does_not_count(self) -> None:
        for over in ({"event": "pull_request"}, {"head_branch": "feature"}, {"path": ".github/workflows/other.yml"}):
            with self.subTest(over=over):
                self.gh.runs["workflow_runs"] = [self.gh.run(**over)]
                self.assert_runs_g4("CI has no push run")

    def test_a_failed_or_unfinished_newest_run_does_not_count(self) -> None:
        older = self.gh.run(id=100, run_number=6)
        for over, text in (
            ({"conclusion": "failure"}, f"CI's run {RUN_ID} ended failure"),
            ({"status": "in_progress", "conclusion": None}, f"CI's run {RUN_ID} is in_progress"),
        ):
            with self.subTest(over=over):
                self.gh.runs = {"total_count": 2, "workflow_runs": [older, self.gh.run(**over)]}
                self.assert_runs_g4(text)

    def test_a_failed_job_or_check_step_does_not_count(self) -> None:
        job = self.gh.jobs["jobs"][0]
        job["steps"][0]["conclusion"] = "skipped"
        self.assert_runs_g4("check.sh step in job 222 ended skipped")
        job["conclusion"] = "failure"
        self.assert_runs_g4("CI's job 222 ended failure")

    # ---- a partial run ----

    def test_the_real_log_passes(self) -> None:
        """The log of a real passing shard (shard_pass.txt) is a pass: the check reads check.sh as it prints today, not
        a shape of its own. check.sh keeps no state between runs: the log has none of the old stamp variables."""
        log = fixture("shard_pass.txt")
        for gone in ("CHECK_RECORD_TO", "CHECK_SKIP_FROM", "CHECK_SKIP_NOTE", "--- stamps", "(skipped)"):
            self.assertNotIn(gone, log)
        check_one(log)
        self.assertEqual(0, self.verdict()[0])

    def test_a_partial_run_does_not_count(self) -> None:
        cases = (
            (
                edited("  CHECK_GUARDS: elsewhere\n", "  CHECK_GUARDS: elsewhere\n  CHECK_ONLY: unit-\n"),
                "CHECK_ONLY: a partial run",
            ),
            (
                edited("  CHECK_GUARDS: elsewhere\n", "  CHECK_GUARDS: elsewhere\n  CHECK_PLAN_ONLY: ^(a|b)$\n"),
                "CHECK_ONLY: a partial run",
            ),
            (
                edited("  SCHEMATIC_REQUIRED: 1\n", "  SCHEMATIC_REQUIRED: 0\n"),
                "SCHEMATIC_REQUIRED '0', not 1 as G4 runs",
            ),
        )
        for log, text in cases:
            with self.subTest(text=text):
                self.gh.log = log
                self.assert_runs_g4(text)

    def test_a_run_that_did_not_run_g4s_tables_check_does_not_count(self) -> None:
        """G4 is build_tables.py --check with the plugin at its pin: the panels-tables job must show it ran and
        passed. Each case is the real log with one thing wrong."""
        log = fixture("shard_pass.txt")
        tables = job_block(log, "panels-tables")
        first, after = log.index("##[group]panels-schematic ("), log.index("##[group]unit-guards ")
        panels = log[log.rindex("\n", 0, first) + 1 : log.rindex("\n", 0, after) + 1]
        skipped = "\n".join(line for line in tables.splitlines() if "tables.xml current" not in line) + "\n"
        skipped = skipped.replace(PLUGIN_LINE, "SKIPPED tables check: schematic-maps plugin not found")
        plugin_at = log.index(PLUGIN_LINE, log.index(TABLES))
        cases = (
            (log.replace(panels, ""), "0 '--- panels-tables (Ns)' job headings, not one"),
            (log.replace(tables, skipped), "panels-tables job was skipped or failed: SKIPPED tables check"),
            (
                log.replace(tables, tables.replace(PLUGIN_LINE, "plugin: /tmp/other-plugin (SCHEMATIC_PLUGIN)")),
                "did not draw with the commit's plugin pin 2437afd5 (it printed 'plugin: /tmp/other-plugin "
                "(SCHEMATIC_PLUGIN)')",
            ),
            (log[: plugin_at + len(PLUGIN_LINE) + 1], f"does not end ALL PASSED (last line '{PLUGIN_LINE}')"),
            (edited("ALL PASSED", "FAILED"), "does not end ALL PASSED (last line 'FAILED')"),
            (edited(TABLES, "--- panels-tables FAILED (3s)"), "its panels-tables job FAILED"),
            (edited(TABLES, f"{TABLES}\n--- panels-tables (1s)"), "2 '--- panels-tables (Ns)' job headings"),
            (edited(TABLES, "--- tables-renamed (3s)"), "0 '--- panels-tables (Ns)' job headings"),
            (
                edited("ok: jmri/layouts/hart/output/tables.xml current (", "STALE ("),
                "did not print that tables.xml is current",
            ),
        )
        for log, text in cases:
            with self.subTest(text=text):
                self.gh.log = log
                self.assert_runs_g4(text)

    def test_the_tables_proof_is_the_tables_jobs_own_lines(self) -> None:
        """Another job's lines (the next job, or check.sh's lines after the job's fold) prove nothing for G4, and a log
        of the shape before stage 6 (one panels job, "== tables" in it) is no pass."""
        log = fixture("shard_pass.txt")
        tables = job_block(log, "panels-tables")
        ok = next(line for line in tables.splitlines() if "ok: jmri/layouts/hart/output/tables.xml current (" in line)
        self.gh.log = log.replace(ok + "\n", "")
        self.assert_runs_g4("did not print that tables.xml is current")
        # the "ok" line after the job's fold has ended: not the job's own
        self.gh.log = log.replace(ok + "\n", "").replace(tables, tables + ok + "\n")
        self.assert_runs_g4("did not print that tables.xml is current")
        old = log.replace(TABLES, "== tables").replace("--- panels-hands (1s)", "--- panels (69s)")
        self.gh.log = old
        self.assert_runs_g4("0 '--- panels-tables (Ns)' job headings, not one")

    def test_panels_tables_as_the_shards_last_job(self) -> None:
        """When panels-tables is the shard's last job, its output ends at its fold's end, or unfolded at the step's
        last line: neither "ALL PASSED" nor a line check.sh prints after the jobs is the job's."""
        log = fixture("shard_pass.txt")
        tables = job_block(log, "panels-tables")
        last = log.replace(tables, "")
        done = last.index("ALL PASSED")
        done = last.rindex("\n", 0, done) + 1
        last = last[:done] + tables + last[done:]
        self.assertGreater(last.index(TABLES), last.index("##[group]mypy"))
        check_one(last)
        check_one(unfolded(last))
        after = (
            last[: done + len(tables)]
            + "1 job(s) printed SKIPPED and checked only part of their inputs: x\n"
            + last[done + len(tables) :]
        )
        check_one(after)
        self.gh.log = after
        self.assertEqual(0, self.verdict()[0])
        # the job's own SKIPPED still counts, as the last job too
        ok = next(line for line in tables.splitlines() if "tables.xml current" in line)
        self.gh.log = last.replace(ok, "SKIPPED tables check: x")
        self.assert_runs_g4("panels-tables job was skipped or failed: SKIPPED tables check: x")

    def test_a_notice_job_fold_is_a_job_fold_and_the_shard_still_passes(self) -> None:
        # why: owner 12-20 Q5; check.sh folds a ratchet's notice as "<name> (Ns, notice)" (#2958 round-2 review)
        log = fixture("shard_pass.txt")
        noticed = log.replace("##[group]mypy (35s, passed)", "##[group]mypy (35s, notice)").replace(
            "--- mypy (35s)", "--- mypy NOTICE (35s)"
        )
        self.assertIn("##[group]mypy (35s, notice)\n", noticed)
        check_one(noticed)

    def test_a_log_without_check_sh_job_folds_reads_as_the_folded_one(self) -> None:
        """In CI check.sh folds each job (factory/check.sh, ci_group): "##[group]<name> (Ns, passed)" before its
        heading, "##[endgroup]" after its log. A fold is not the next step, and its lines are not the job's; the same
        log without the folds reads the same."""
        log = fixture("shard_pass.txt")
        self.assertIn("##[group]panels-tables (3s, passed)\n", log)
        check_one(unfolded(log))
        # each job's log between "::stop-commands::<token>" and "::<token>::" (check.sh's job_log): a "##[group]" or
        # "##[endgroup]" line the job printed itself is its text, not the next step or the fold's end
        at = log.index("::stop-commands::***\n", log.index(TABLES))
        at = log.index("\n", at) + 1
        stopped = log[:at] + "##[group]printed by the job\n##[endgroup]\n" + log[at:]
        check_one(stopped)
        tok = "0f" * 16
        self.assertEqual(
            ["a", "b", "", "::other::"],
            ci_pass.without_command_stops(
                ["a", f"::stop-commands::{tok}", "b", "##[endgroup]", f"::{tok}::", "::other::"]
            ),
        )
        # every title factory/check.sh's ci_group prints is a fold: a killed job's "?s", a name with parentheses
        for title in (
            "one (?s, failed)",
            "portal skipped: x (PORTAL_CHECK=1 runs it) (0s, passed)",
            "unit-x test_y (12s, passed)",
            "habits (2s, notice)",
        ):
            self.assertTrue(ci_pass.JOB_FOLD.fullmatch(f"##[group]{title}"), title)
        self.assertFalse(ci_pass.JOB_FOLD.fullmatch("##[group]Run python3 factory/ci/shards.py merge-results x"))
        self.assertFalse(ci_pass.JOB_FOLD.fullmatch("##[group]x (skipped)"), "check.sh skips no job")
        cases = (
            (log.replace("ALL PASSED", "FAILED"), "does not end ALL PASSED (last line 'FAILED')"),
            (log.replace(TABLES, "--- panels-tables FAILED (3s)"), "its panels-tables job FAILED"),
        )
        for text, reason in cases:
            with self.subTest(reason=reason):
                self.gh.log = text
                self.assert_runs_g4(reason)

    # ---- the shards ----

    def test_every_shard_log_is_read(self) -> None:
        self.assertEqual(0, self.verdict()[0])
        read = [a for a in self.gh.calls if a[-1].endswith("/logs")]
        self.assertEqual([f"repos/{SLUG}/actions/jobs/{k}/logs" for k in SHARD_IDS.values()], [a[-1] for a in read])

    def test_a_missing_or_odd_shard_does_not_count(self) -> None:
        jobs = self.gh.jobs["jobs"]
        cases = (
            (lambda: jobs.pop(1), "hold the shards 1/3, 3/3: one is missing"),
            (lambda: jobs[2].update(name="check shard 3/4"), "hold the shards 1/3, 2/3, 3/4"),
            (lambda: [jobs.pop(0) for _ in range(3)], "no 'check shard <i>/<n>' job: not a sharded check.sh run"),
        )
        for change, text in cases:
            with self.subTest(text=text):
                self.gh = FakeGitHub(self.sha)
                jobs = self.gh.jobs["jobs"]
                change()
                self.assert_runs_g4(text)

    def test_a_failed_shard_or_check_job_does_not_count(self) -> None:
        self.gh.jobs["jobs"][2]["conclusion"] = "cancelled"
        self.assert_runs_g4(f"CI's job {JOB_ID + 2} ended cancelled")
        self.gh = FakeGitHub(self.sha)
        self.gh.jobs["jobs"][1]["steps"][0]["conclusion"] = "failure"
        self.assert_runs_g4(f"check.sh step in job {JOB_ID + 1} ended failure")
        self.gh = FakeGitHub(self.sha)
        self.gh.jobs["jobs"][3]["conclusion"] = "failure"
        self.assert_runs_g4(f"CI's job {CHECK_ID} ended failure")

    def test_a_shard_log_that_is_not_its_own_full_pass_does_not_count(self) -> None:
        cases = (
            (
                {JOB_ID + 1: other_shard("2/3").replace("ALL PASSED", "FAILED")},
                "log of shard 2/3 does not end ALL PASSED (last line 'FAILED')",
            ),
            ({JOB_ID + 2: other_shard("2/3")}, "shard 3/3 ran with CHECK_SHARD '2/3', not '3/3'"),
            ({JOB_ID + 2: other_shard("3/3").replace("  CHECK_SHARD: 3/3\n", "")}, "with CHECK_SHARD None"),
            (
                {JOB_ID + 1: other_shard("2/3").replace("--- unit-other (1s)", "--- panels-tables (1s)")},
                "logs hold 2 '--- panels-tables (Ns)' job headings in all, not one",
            ),
        )
        for others, text in cases:
            with self.subTest(text=text):
                self.gh = FakeGitHub(self.sha)
                self.gh.others.update(others)
                self.assert_runs_g4(text)
        self.gh = FakeGitHub(self.sha)
        self.gh.shard_line = False
        self.assert_runs_g4("shard 1/3 ran with CHECK_SHARD None")

    def test_a_commit_with_another_plugin_pin_does_not_count(self) -> None:
        """CI drew with 2437afd5; a commit pinning another plugin is not what that log checked."""
        other = "a" * 40
        git(self.repo, "update-index", "--cacheinfo", f"160000,{other},{ci_pass.PLUGIN}")
        git(self.repo, "commit", "-q", "-m", "another pin")
        self.sha = git(self.repo, "rev-parse", "HEAD")
        self.gh = FakeGitHub(self.sha)
        self.assert_runs_g4("did not draw with the commit's plugin pin aaaaaaaa")

    def test_a_commit_that_pins_no_plugin_does_not_count(self) -> None:
        git(self.repo, "rm", "-q", "--cached", ci_pass.PLUGIN)
        git(self.repo, "commit", "-q", "-m", "no plugin")
        self.sha = git(self.repo, "rev-parse", "HEAD")
        self.gh = FakeGitHub(self.sha)
        self.assert_runs_g4("the commit pins no schematic-maps plugin at external/model-railroad-skills (no entry)")
        self.assertEqual([], self.gh.calls, "asked GitHub about a commit G4 cannot check")

    # ---- unreadable ----

    def test_gh_failing_is_unreadable(self) -> None:
        for name in ("/workflows/check.yml/runs", f"/runs/{RUN_ID}/jobs", f"/jobs/{JOB_ID}/logs"):
            with self.subTest(call=name):
                self.gh.fail = {name: ci_pass.Unreadable("gh api repos/x failed (exit 1): HTTP 401")}
                self.assert_runs_g4("HTTP 401", lead="CI record unreadable")

    def test_malformed_replies_are_unreadable(self) -> None:
        cases = (
            ("runs", "<html>rate limited</html>", "the check.yml runs is not JSON"),
            ("runs", "[]", "not a JSON object"),
            ("runs", {"total_count": 1}, "has no list 'workflow_runs'"),
            ("runs", {"total_count": 150, "workflow_runs": [None]}, "more than one page"),
            ("runs", {"total_count": 1, "workflow_runs": ["x"]}, "not an object"),
            ("jobs", {"jobs": []}, "0 jobs named 'check'"),
            ("log", "no groups here", "0 check.sh steps"),
        )
        for attr, reply, text in cases:
            with self.subTest(text=text):
                self.gh = FakeGitHub(self.sha)
                setattr(self.gh, attr, reply)
                self.assert_runs_g4(text, lead="CI record unreadable")

    def test_records_of_another_shape_are_unreadable(self) -> None:
        """Every GitHub record the check reads is typed: an entry that is not an object, or a field of another type,
        is unreadable, never skipped or taken as it is."""

        def run_with(**over: object) -> None:
            self.gh.runs = {"total_count": 1, "workflow_runs": [self.gh.run(**over)]}

        cases: tuple[tuple[Callable[[], object], str], ...] = (
            (lambda: run_with(id="111"), "a check.yml run has no int 'id'"),
            (lambda: run_with(run_number=True), "a check.yml run has no int 'run_number'"),
            (lambda: run_with(conclusion=0), "a check.yml run has 'conclusion' 0, not a string or null"),
            (lambda: self.gh.jobs["jobs"].append("x"), "run 111's jobs hold an entry that is not an object"),
            (lambda: self.gh.jobs["jobs"][0]["steps"].append(None), "job 222 hold an entry that is not an object"),
            (lambda: self.gh.jobs["jobs"][0]["steps"][0].pop("name"), "a step of job 222 has no str 'name'"),
        )
        for change, text in cases:
            with self.subTest(text=text):
                self.gh = FakeGitHub(self.sha)
                change()
                self.assert_runs_g4(text, lead="CI record unreadable")

    def test_a_job_for_another_commit_is_unreadable(self) -> None:
        self.gh.jobs["jobs"][0]["head_sha"] = "f" * 40
        self.assert_runs_g4("job 222 names commit ffffffffffff", lead="CI record unreadable")

    def test_an_origin_off_github_is_unreadable(self) -> None:
        git(self.repo, "remote", "set-url", "origin", "https://example.invalid/owner/repo.git")
        self.assert_runs_g4("origin is not a GitHub repository", lead="CI record unreadable")

    def test_a_git_failure_is_named_not_a_traceback(self) -> None:
        shutil.rmtree(self.repo / ".git")
        out = self.assert_runs_g4(
            "git rev-parse --verify HEAD^{commit} failed (exit", lead="the checkout cannot be read"
        )
        self.assertNotIn("Traceback", out)

    def test_a_submodule_at_another_commit_counts_and_edits_inside_one_do_not(self) -> None:
        """Local edits inside a submodule (sts-docker's compose data) do not block the skip; a submodule checked out
        at another commit than the one recorded does."""
        sub = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, sub, True)
        git(sub, "init", "-q", "-b", "main")
        git(sub, "commit", "-q", "--allow-empty", "-m", "one")
        git(self.repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "ext")
        git(self.repo, "commit", "-q", "-m", "add ext")
        self.sha = git(self.repo, "rev-parse", "HEAD")
        self.gh = FakeGitHub(self.sha)
        (self.repo / "ext/local.txt").write_text("compose data\n", encoding="utf-8")
        self.assertEqual(0, self.verdict()[0], "an untracked file inside a submodule blocked the skip")
        git(self.repo / "ext", "commit", "-q", "--allow-empty", "-m", "two")
        self.assert_runs_g4("uncommitted or untracked path(s) (first: M ext)")

    def test_an_unexpected_failure_is_exit_3_with_its_reason(self) -> None:
        def boom(args, timeout):
            raise KeyError("a bug")

        rc, out = self.verdict_with(boom)
        self.assertEqual(3, rc, out)
        self.assertIn(f"ran G4: the CI pass check failed for {self.sha[:12]}: KeyError", out)

    def verdict_with(self, gh) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            rc = ci_pass.main(["--commit", self.sha], root=self.repo, gh=gh)
        return rc, out.getvalue()

    def test_a_bad_commit_is_refused_up_front(self) -> None:
        for bad in ("abc", self.sha.upper(), self.sha + "0", "HEAD"):
            with self.subTest(bad=bad):
                rc, out = self.verdict(bad)
                self.assertEqual(2, rc)
                self.assertIn("--commit must be a full 40-character commit sha", out)
        self.assertEqual([], self.gh.calls)


class RunGhTest(unittest.TestCase):
    """The real gh runner: a missing gh or a failing call is Unreadable with its message, never a traceback."""

    def setUp(self) -> None:
        self.bin = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.bin, True)
        self.path = os.environ.get("PATH", "")
        self.addCleanup(os.environ.__setitem__, "PATH", self.path)

    def test_no_gh(self) -> None:
        os.environ["PATH"] = str(self.bin)
        with self.assertRaisesRegex(ci_pass.Unreadable, "gh \\(the GitHub CLI\\) is not installed") as cm:
            ci_pass.run_gh(["api", "repos/x"], 5)
        self.assertIsInstance(cm.exception.__cause__, FileNotFoundError)

    def test_a_working_gh_returns_its_output(self) -> None:
        gh = self.bin / "gh"
        gh.write_text("#!/bin/sh\necho '{\"ok\": true}'\n", encoding="utf-8")
        gh.chmod(0o755)
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{self.path}"
        self.assertEqual('{"ok": true}\n', ci_pass.run_gh(["api", "repos/x"], 5))

    def test_a_failing_gh_names_its_last_error_line(self) -> None:
        gh = self.bin / "gh"
        gh.write_text('#!/bin/sh\necho "noise" >&2\necho "HTTP 404: Not Found" >&2\nexit 1\n', encoding="utf-8")
        gh.chmod(0o755)
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{self.path}"
        with self.assertRaisesRegex(ci_pass.Unreadable, r"gh api repos/x failed \(exit 1\): HTTP 404: Not Found"):
            ci_pass.run_gh(["api", "repos/x"], 5)

    def test_bytes_that_are_not_utf8_are_unreadable(self) -> None:
        gh = self.bin / "gh"
        gh.write_text("#!/bin/sh\nprintf 'log \\377\\376 bytes\\n'\n", encoding="utf-8")
        gh.chmod(0o755)
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{self.path}"
        with self.assertRaisesRegex(ci_pass.Unreadable, "not UTF-8") as cm:
            ci_pass.run_gh(["api", "repos/x/logs"], 5)
        self.assertIsInstance(cm.exception.__cause__, UnicodeDecodeError)

    def test_a_hung_gh_times_out(self) -> None:
        gh = self.bin / "gh"
        gh.write_text("#!/bin/sh\nexec sleep 5\n", encoding="utf-8")
        gh.chmod(0o755)
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{self.path}"
        with self.assertRaisesRegex(ci_pass.Unreadable, "took over 1 s"):
            ci_pass.run_gh(["api", "repos/x"], 1)


if __name__ == "__main__":
    unittest.main()
