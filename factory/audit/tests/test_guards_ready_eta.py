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


class ReadyEta(unittest.TestCase):
    def test_make_ready_takes_eta_so_a_lane_agent_can_clear_a_passed_one(self) -> None:
        for command in (
            "make ready TITLE=t BODY_FILE=/tmp/b.md TOPIC=p-l42 ETA=+35m",
            "make ready PR=12 BODY_FILE=/tmp/b.md ETA=14:30",
            "make ready BG=1 TITLE=t BODY_FILE=/tmp/b.md ETA='Thu 14:00'",
            "python3 factory/agent/ready.py --title t --body-file /tmp/b.md --eta +35m",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 0)

    def test_an_expansion_in_eta_an_assignment_in_front_or_another_name_is_still_blocked(self) -> None:
        for command in (
            "make ready TITLE=t ETA=$(date +%H:%M)",
            "make ready TITLE=t ETA=${X}",
            "ETA=+35m make ready TITLE=t",
            "make ready TITLE=t ETAS=1",
            "python3 factory/agent/ready.py --title t --etas 1",
            "make land PR=12 ETA=+35m",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(SUBAGENT_GUARD, command, str(ROOT)).returncode, 2)


if __name__ == "__main__":
    unittest.main()
