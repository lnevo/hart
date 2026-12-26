"""The deploy lock and deploy row after their move out of factory/agent (archive/history/wiki/projects/multi-lead.md ML-L2)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

REPO = hartlib.root.REPO_ROOT
NEW_LOCK = REPO / "tools/hosts/deploy/deploy_lock.py"
OLD_LOCK = REPO / "factory/agent/holds.py"  # why: a checkout from before the move calls this path
ROW = REPO / "tools/hosts/deploy/deploy_row.py"
EVENTS = REPO / "factory/agent/events.py"


class DeployLockPathsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.env = {
            **os.environ,
            "HART_HOLDS_DIR": str(self.tmp / "holds"),
            "HART_EVENTS_DIR": str(self.tmp / "events"),
            "HART_STEP_TIMINGS_LOG": "",
        }

    def run_py(self, script: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(script), *args], env=self.env, capture_output=True, text=True, timeout=60
        )

    def sleeper(self) -> int:
        other = subprocess.Popen(["sleep", "60"])  # why: a live pid that is not an ancestor of the takers
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        return other.pid

    def test_a_taker_from_each_checkout_is_refused_by_the_other(self) -> None:
        a, b = self.sleeper(), self.sleeper()
        for first, second in ((OLD_LOCK, NEW_LOCK), (NEW_LOCK, OLD_LOCK)):
            with self.subTest(first=first.name):
                self.assertEqual(
                    self.run_py(first, "deploy-take", "--pid", str(a), "--what", "site deploy").returncode, 0
                )
                done = self.run_py(second, "deploy-take", "--pid", str(b), "--what", "layout deploy")
                self.assertEqual(done.returncode, 3, done.stderr)
                self.assertIn("Refusing to deploy: the deploy lock is held: site deploy by", done.stderr)
                self.assertEqual(self.run_py(second, "deploy-release", "--pid", str(b)).returncode, 0)
                self.assertTrue((self.tmp / "holds/deploy.json").exists())  # why: a release by another pid leaves it
                self.assertEqual(self.run_py(first, "deploy-release", "--pid", str(a)).returncode, 0)
                self.assertFalse((self.tmp / "holds/deploy.json").exists())

    def test_a_bad_wait_is_a_bad_call_from_either_path(self) -> None:
        self.env["HART_DEPLOY_WAIT"] = "soon"
        for script in (OLD_LOCK, NEW_LOCK):
            done = self.run_py(script, "deploy-take", "--pid", str(self.sleeper()), "--what", "x")
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertIn("holds: HART_DEPLOY_WAIT must be a number of seconds, not 'soon'", done.stderr)

    def test_the_deploy_row_matches_what_events_py_wrote(self) -> None:
        args = ["host=pi", "exit=0", "commit=abc", "branch=main"]
        self.assertEqual(self.run_py(EVENTS, "deploy", "layout deploy to pi exit 0", *args).returncode, 0)
        self.assertEqual(self.run_py(ROW, "layout deploy to pi exit 0", *args).returncode, 0)
        files = list((self.tmp / "events").glob("*.jsonl"))
        self.assertEqual(len(files), 1)
        old, new = (json.loads(line) for line in files[0].read_text().splitlines())
        old.pop("at"), new.pop("at")
        self.assertEqual(old, new)
        self.assertEqual(
            new,
            {
                "kind": "deploy",
                "text": "layout deploy to pi exit 0",
                "host": "pi",
                "exit": 0,
                "commit": "abc",
                "branch": "main",
            },
        )

    def test_a_deploy_row_with_a_bad_exit_is_refused_and_writes_nothing(self) -> None:
        done = self.run_py(ROW, "x", "exit=soon")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertFalse((self.tmp / "events").exists())


if __name__ == "__main__":
    unittest.main()
