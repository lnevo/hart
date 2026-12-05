"""tools/hosts/deploy/ci_pass.py: the gate skips G4 only on CI's full passing check.sh run for the exact commit shipped.

Each test builds a throwaway git repo (its origin a GitHub URL) and answers gh with canned GitHub API replies; nothing
reaches GitHub. The API replies follow the shapes of a real main push run (2026-11-24, run 45488560774); the job
log (fixtures/ci_pass/shard_pass.txt) is a real one, shard 1/3 of run 47469331483, the first run of check.sh with
every job run each time (ADR-037, amendment of 2026-12-04); the tests edit copies of it, one failure each.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/deploy")
    import ci_pass

SLUG = "owner/repo"
RUN_ID = 111
JOB_ID = 222


def git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_SYSTEM=os.devnull,
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
    )
    return env


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-C", str(repo), *args],
        env=git_env(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


FIXTURES = Path(__file__).resolve().parent / "fixtures/ci_pass"
# The plugin commit pinned at 5beabc16, the commit of the real log in shard_pass.txt (its tables job printed
# "plugin: submodule at 2437afd5"); each test repo pins it too.
PIN = "2437afd5912d37adc19b284638e822f335464c2e"
TABLES = "--- panels-tables (3s)"
PLUGIN_LINE = "plugin: submodule at 2437afd5"


def fixture(name: str) -> str:
    """A job log as GitHub serves it. shard_pass.txt is check.yml run 47469331483 (job 145513890761, shard 1/3, the
    pull request run of 13e3913e, 2026-12-05 UTC), trimmed: the log's first three lines, the check.sh step from its
    start (env block, the panels-<step> jobs, the Layout Editor job, phase02 and tables-browser), its last job (mypy)
    and "ALL PASSED", and the step after it. Each job's fold and its stop-commands lines (token masked) are as
    GitHub served them."""
    return (FIXTURES / name).read_text(encoding="utf-8")


def edited(old: str, new: str, name: str = "shard_pass.txt") -> str:
    """The fixture with `old` (which must be in it, once) replaced by `new`."""
    text = fixture(name)
    assert text.count(old) == 1, f"{name} holds {text.count(old)} copies of {old!r}, not one"
    return text.replace(old, new)


def unfolded(log: str) -> str:
    """The log without check.sh's job folds: each "##[group]<name> (Ns, passed)" line of the check.sh step and the
    "##[endgroup]" closing it, as check.sh prints outside CI. The env block's "##[endgroup]" stays."""
    out, in_step, env_closed = [], False, False
    for raw in log.splitlines(keepends=True):
        at = ci_pass.LOG_TIME.match(raw)
        line = raw[len(at.group(0)) if at else 0 :].rstrip("\r\n")
        if line == f"##[group]{ci_pass.CHECK_STEP}":
            in_step = True
        elif in_step and line.startswith("##[group]") and not ci_pass.JOB_FOLD.fullmatch(line):
            in_step = False
        if in_step and line == ci_pass.FOLD_END and not env_closed:
            env_closed = True
        elif in_step and (line == ci_pass.FOLD_END or ci_pass.JOB_FOLD.fullmatch(line)):
            continue
        out.append(raw)
    return "".join(out)


def job_block(log: str, name: str) -> str:
    """A job's lines in the log: from its "##[group]<name> (" fold to the "##[endgroup]" line closing it."""
    at = log.index(f"##[group]{name} (")
    start = log.rindex("\n", 0, at) + 1
    end = log.index("##[endgroup]\n", at) + len("##[endgroup]\n")
    return log[start:end]


SHARD_IDS = {"1/3": JOB_ID, "2/3": JOB_ID + 1, "3/3": JOB_ID + 2}
CHECK_ID = 220


def sharded(log: str, shard: str) -> str:
    """The log with "CHECK_SHARD: <shard>" first in its check.sh step's env block, as check.yml's shards print it (the
    real log's own CHECK_SHARD line taken out)."""
    log = re.sub(r"(?m)^.*  CHECK_SHARD: .*\n", "", log)
    at = log.find(f"##[group]{ci_pass.CHECK_STEP}")
    env = log.find("env:\n", max(at, 0))
    if at < 0 or env < 0:
        return log  # no check.sh step: the log of another shape a test serves
    env += len("env:\n")
    stamp = ci_pass.LOG_TIME.match(log[log.rindex("\n", 0, env - 1) + 1 :])
    return log[:env] + (stamp.group(0) if stamp else "") + f"  CHECK_SHARD: {shard}\n" + log[env:]


def other_shard(shard: str) -> str:
    """A passing shard's log without the panels jobs: the main log's check.sh step up to its env block, one job."""
    log = sharded(fixture("shard_pass.txt"), shard)
    at = log.index(f"##[group]{ci_pass.CHECK_STEP}")
    end = log.index("##[endgroup]\n", log.index("env:\n", at)) + len("##[endgroup]\n")
    return log[:end] + f"shard {shard}: 2 of 310 queued jobs\n--- unit-other (1s)\n--- ruff (2s)\nALL PASSED\n"


def check_one(log: str) -> None:
    """ci_pass's log checks on `log` as shard 1/3, the only shard."""
    ci_pass.check_logs([ci_pass.check_log(sharded(log, "1/3"), "1/3")], PIN)


class FakeGitHub:
    """Answers the four gh calls ci_pass makes; each reply can be replaced, or set to an exception, per test."""

    def __init__(self, sha: str) -> None:
        self.sha = sha
        self.calls: list[list[str]] = []
        self.runs: dict[str, Any] = {"total_count": 1, "workflow_runs": [self.run()]}
        self.jobs: dict[str, Any] = {
            "total_count": 4,
            "jobs": [
                *(
                    {
                        "id": job_id,
                        "name": f"check shard {shard}",
                        "head_sha": sha,
                        "status": "completed",
                        "conclusion": "success",
                        "steps": [{"name": "Run ./tools/check.sh", "conclusion": "success"}],
                    }
                    for shard, job_id in SHARD_IDS.items()
                ),
                {
                    "id": CHECK_ID,
                    "name": "check",
                    "head_sha": sha,
                    "status": "completed",
                    "conclusion": "success",
                    "steps": [
                        {"name": "The shards' job results", "conclusion": "success"},
                        {"name": "The guards and every shard passed", "conclusion": "success"},
                    ],
                },
            ],
        }
        self.log = fixture("shard_pass.txt")  # shard 1's, served with its CHECK_SHARD line (sharded)
        self.shard_line = True
        self.others = {JOB_ID + 1: other_shard("2/3"), JOB_ID + 2: other_shard("3/3")}
        self.fail: dict[str, Exception] = {}

    def run(self, **over) -> dict:
        r = {
            "id": RUN_ID,
            "run_number": 7,
            "head_sha": self.sha,
            "head_branch": "main",
            "event": "push",
            "path": ".github/workflows/check.yml",
            "status": "completed",
            "conclusion": "success",
        }
        r.update(over)
        return r

    def __call__(self, args: list[str], timeout: int) -> str:
        self.calls.append(args)
        path = next(a for a in args if a.startswith("repos/"))
        log = sharded(self.log, "1/3") if self.shard_line else re.sub(r"(?m)^.*  CHECK_SHARD: .*\n", "", self.log)
        for name, reply in (
            ("/workflows/check.yml/runs", self.runs),
            (f"/runs/{RUN_ID}/jobs", self.jobs),
            (f"/jobs/{JOB_ID}/logs", log),
            *((f"/jobs/{k}/logs", v) for k, v in self.others.items()),
        ):
            if path.endswith(name):
                if name in self.fail:
                    raise self.fail[name]
                return reply if isinstance(reply, str) else json.dumps(reply)
        raise AssertionError(f"unexpected gh call: {args}")


class GhRepoCase(unittest.TestCase):
    """A throwaway repo pinning the plugin, its origin on GitHub, and a FakeGitHub for its one commit."""

    def setUp(self) -> None:
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{PIN},{ci_pass.PLUGIN}")
        git(self.repo, "commit", "-q", "-m", "first, pinning the plugin")
        (self.repo / ci_pass.PLUGIN).mkdir(parents=True)  # an unpopulated submodule: git status lists nothing
        git(self.repo, "remote", "add", "origin", f"https://github.com/{SLUG}.git")
        self.sha = git(self.repo, "rev-parse", "HEAD")
        self.gh = FakeGitHub(self.sha)


class CiPassTest(GhRepoCase):
    def verdict(self, sha: str | None = None) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = ci_pass.main(["--commit", sha or self.sha], root=self.repo, gh=self.gh)
        return rc, out.getvalue() + err.getvalue()

    def assert_runs_g4(self, text: str, lead: str = "no CI pass") -> str:
        rc, out = self.verdict()
        self.assertEqual(1, rc, out)
        self.assertTrue(out.startswith(f"ran G4: {lead} for {self.sha[:12]}: "), out)
        self.assertIn(text, out)
        return out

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

    def test_a_log_without_check_sh_job_folds_reads_as_the_folded_one(self) -> None:
        """In CI check.sh folds each job (tools/check.sh, ci_group): "##[group]<name> (Ns, passed)" before its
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
        # every title tools/check.sh's ci_group prints is a fold: a killed job's "?s", a name with parentheses
        for title in (
            "one (?s, failed)",
            "portal skipped: x (PORTAL_CHECK=1 runs it) (0s, passed)",
            "unit-x test_y (12s, passed)",
        ):
            self.assertTrue(ci_pass.JOB_FOLD.fullmatch(f"##[group]{title}"), title)
        self.assertFalse(ci_pass.JOB_FOLD.fullmatch("##[group]Run python3 tools/ci/shards.py merge-results x"))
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
