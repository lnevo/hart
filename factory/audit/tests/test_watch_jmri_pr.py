"""The JMRI watch mentions the owner only when they must act, lane P-L29 of wiki/projects/process-reset.md."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "factory/ci/watch_jmri_pr.sh"
FAKE_GH = """#!/usr/bin/env python3
import os, sys
args = " ".join(sys.argv[1:])
if "issues?state=all" in args:
    print("7 open")
elif args.startswith("api repos/lnevo/hart/issues/7 "):
    print("<!-- watch-jmri-pr cutoff=2026-12-01T00:00:00Z head=aaaaaaaa -->")
elif args == "api repos/JMRI/JMRI/pulls/16004":
    print(os.environ["FAKE_PR"])
"""


class Mention(unittest.TestCase):
    def watch(self, state: str, merged: bool) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            gh = Path(tmp) / "gh"
            gh.write_text(FAKE_GH, encoding="utf-8")
            gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
            pr = {"state": state, "merged": merged, "head": {"sha": "b" * 40}, "labels": [], "merged_by": None}
            env = {
                **os.environ,
                "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
                "FAKE_PR": json.dumps(pr),
                "DRY_RUN": "1",
                "GITHUB_REPOSITORY": "lnevo/hart",
            }
            done = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.split("--- would post to 7 ---\n", 1)[1]

    def test_a_routine_update_is_a_record_without_a_mention(self) -> None:
        body = self.watch("open", False)
        self.assertIn("NEW head commit", body)
        self.assertNotIn("@", body)

    def test_a_merged_pull_request_mentions_the_owner(self) -> None:
        body = self.watch("closed", True)
        self.assertTrue(body.startswith("@lnevo JMRI/JMRI PR 16004"), body)
        self.assertIn("Merged.", body)


if __name__ == "__main__":
    unittest.main()
