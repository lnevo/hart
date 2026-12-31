"""What the ci_pass.py and ci_wait.py tests share: a throwaway git repo whose origin is a GitHub URL, and canned GitHub
API replies in the shape of a real main push run, so nothing reaches GitHub."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from git_env import git_env  # noqa: E402
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/deploy")
    import ci_pass  # noqa: F401

SLUG = "owner/repo"
RUN_ID = 111


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-C", str(repo), *args],
        env=git_env(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


class FakeGitHub:
    """Answers the runs list and a run's jobs (none unless set); the reply can be replaced, or set to an exception."""

    def __init__(self, sha: str) -> None:
        self.sha = sha
        self.calls: list[list[str]] = []
        self.runs: dict[str, Any] = {"total_count": 1, "workflow_runs": [self.run()]}
        self.jobs: dict[str, Any] = {"total_count": 0, "jobs": []}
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
        name = "/workflows/check.yml/runs"
        path = next(a for a in args if a.startswith("repos/"))
        if path.endswith(f"/actions/runs/{RUN_ID}/jobs"):
            return json.dumps(self.jobs)
        if not path.endswith(name):
            raise AssertionError(f"unexpected gh call: {args}")
        if name in self.fail:
            raise self.fail[name]
        return self.runs if isinstance(self.runs, str) else json.dumps(self.runs)


class GhRepoCase(unittest.TestCase):
    """A throwaway repo with its origin on GitHub, and a FakeGitHub for its one commit."""

    def setUp(self) -> None:
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "first")
        git(self.repo, "remote", "add", "origin", f"https://github.com/{SLUG}.git")
        self.sha = git(self.repo, "rev-parse", "HEAD")
        self.gh = FakeGitHub(self.sha)
