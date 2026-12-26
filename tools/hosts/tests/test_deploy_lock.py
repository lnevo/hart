"""The layout deploy's deploy lock in the preflight harness (archive/history/wiki/projects/multi-lead.md, ML-L2)."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/tests")
    from deploy_harness import PI, DeployHarness

HELD = "Refusing to deploy: the deploy lock is held: site deploy by hart-99"


class LayoutDeployLockTest(DeployHarness):
    real_holds = True

    def setUp(self) -> None:
        super().setUp()
        self.holds = self.tmp / "holds"
        self.env.update(HART_HOLDS_DIR=str(self.holds))

    def hold(self) -> None:
        other = subprocess.Popen(["sleep", "60"])  # why: a live holder that is not the deploy's ancestor
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        self.holds.mkdir()
        record = dict(what="site deploy", session="hart-99", pid=other.pid, started="", since="2026-12-11T02:00")
        (self.holds / "deploy.json").write_text(json.dumps(dict(record, where="/elsewhere")), encoding="utf-8")

    def test_a_held_lock_stops_the_deploy_before_any_host_is_asked(self) -> None:
        self.hold()
        done = self.deploy("--pi")
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn(HELD, done.stderr)
        self.assertEqual(self.pi_calls(), [])

    def test_the_lock_is_given_back_when_the_deploy_stops(self) -> None:
        self.down(PI)
        done = self.deploy("--pi")
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("deploy lock", done.stderr)
        self.assertTrue(self.holds.is_dir())
        self.assertFalse((self.holds / "deploy.json").exists())

    def test_the_checks_alone_take_no_lock(self) -> None:
        self.hold()
        self.down(PI)
        done = self.deploy("--check-only", "--pi")
        self.assertNotIn(HELD, done.stderr)

    def test_a_redeploy_refused_by_the_lock_leaves_no_temp_folder(self) -> None:
        self.hold()
        done = subprocess.run(
            ["bash", str(self.tree / "tools/hosts/redeploy_commit.sh"), "HEAD", "--allow-unmerged", "--pi"],
            cwd=self.tree,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn(HELD, done.stderr)
        self.assertEqual([], list(Path(self.env["TMPDIR"]).glob("hart-redeploy.*")))
        self.assertTrue((self.holds / "deploy.json").exists())  # why: the other holder's lock stays
        self.assertEqual(self.pi_calls(), [])


if __name__ == "__main__":
    unittest.main()
