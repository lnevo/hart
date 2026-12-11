"""The subagent guard on make sync-main PR=N and make ready PR=N (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, run  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"


class ContinuePr(unittest.TestCase):
    def test_pr_forms_pass(self) -> None:
        for command in (
            "make sync-main PR=1712",
            "python3 factory/agent/sync_main.py --pr 1712",
            "make ready PR=1712 TITLE=t BODY_FILE=/tmp/b.md",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 0)

    def test_other_pr_forms_are_blocked(self) -> None:
        for command in (
            "make sync-main PR=0",
            "make sync-main PR=x",
            "make sync-main PR=1 PR=2",
            "make sync-main PR=1 CONTINUE=1",
            "make sync-main PR=1 deploy-layout",
            "python3 factory/agent/sync_main.py --pr",
            "python3 factory/agent/sync_main.py --pr 1 --continue",
            "make ready PR=$(echo 1)",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 2)


if __name__ == "__main__":
    unittest.main()
