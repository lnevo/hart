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


class ReadyOneoff(unittest.TestCase):
    def test_make_ready_takes_oneoff_alone_or_with_the_other_ready_arguments(self) -> None:
        for command in (
            "make ready ONEOFF=1",
            'make ready ONEOFF=1 TITLE="t" BODY_FILE=/tmp/b.md',
            "make ready TITLE=t BODY_FILE=/tmp/b.md TOPIC=le-9 ONEOFF=1 ETA=+20m",
            "make ready ONEOFF=1 BG=1 TITLE=t BODY_FILE=/tmp/b.md REMOTE=1 > /tmp/ready.log 2>&1",
            "make ready ONEOFF=yes FILES='a.py b.py' MSG=m BODY='x' NEW_PR=1 TOPIC=second REPLACE_BODY=1",
            "python3 factory/agent/ready.py --oneoff --title t --body-file /tmp/b.md",
            "python3 factory/agent/bgjob.py start ready --oneoff --title t",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 0)

    def test_oneoff_widens_nothing_else(self) -> None:
        for command in (
            "ONEOFF=1 make ready TITLE=t",
            "make ready TITLE=t ONEOFF=$(id -u)",
            "make ready TITLE=t ONEOFF=${X}",
            "make ready TITLE=t ONEOFFS=1",
            "make ready ONEOFF",
            "make ready land ONEOFF=1",
            "make land PR=12 ONEOFF=1",
            "make land-wait PR=12 ONEOFF=1",
            "make deploy-site ONEOFF=1",
            "make wt-rm ONEOFF=1",
            "make ready ONEOFF=1 TITLE=t > ~/ready.log",
            "python3 factory/agent/ready.py --oneoffs --title t",
            "python3 factory/agent/land.py 12 --oneoff",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 2)


if __name__ == "__main__":
    unittest.main()
