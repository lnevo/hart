"""The subagent guard on make ready BG=1 and factory/agent/bgjob.py (wiki/projects/process-reset.md, P-L23b)."""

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


class BackgroundForms(unittest.TestCase):
    def test_background_forms_pass(self) -> None:
        for command in (
            "make ready BG=1 TITLE=t BODY_FILE=/tmp/b.md TOPIC=x",
            "make ready-wait",
            "make panels BG=1",
            "make panels-wait",
            "python3 factory/agent/bgjob.py start ready --title t --body-file /tmp/b.md",
            "python3 factory/agent/bgjob.py wait ready",
            "python3 factory/agent/bgjob.py wait panels",
            "python3 factory/agent/bgjob.py start panels --check",
            "python3 factory/agent/bgjob.py run panels --check",
            "cd /tmp/wt && make ready BG=1 TITLE=t > /tmp/r.log 2>&1",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 0)

    def test_other_background_forms_are_blocked(self) -> None:
        for command in (
            "make ready BG=$(echo 1)",
            "HART_READY_ATTRIBUTION=/tmp/x make ready BG=1",
            "python3 factory/agent/bgjob.py",
            "python3 factory/agent/bgjob.py start deploy",
            "python3 factory/agent/bgjob.py run ready --title t",
            "python3 factory/agent/bgjob.py start ready --force",
            "python3 factory/agent/bgjob.py start panels --check deploy-layout",
            "python3 factory/agent/bgjob.py wait",
            "python3 factory/agent/bgjob.py wait ready extra",
            "python3 factory/agent/bgjob.py 'wait ready'",
            "python3 factory/agent/bgjob.py start ready > ~/.zshrc",
            "GIT_SSH_COMMAND=/tmp/x python3 factory/agent/bgjob.py start ready --title t",
            "python3 factory/agent/bgjob.py wait ready; git push origin HEAD",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 2)


if __name__ == "__main__":
    unittest.main()
