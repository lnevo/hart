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
                        "steps": [{"name": "Run ./factory/check.sh", "conclusion": "success"}],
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
