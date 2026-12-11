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
MAIN = "/Users/someone/hart"


class Takeover(unittest.TestCase):
    def test_a_subagent_cannot_start_a_takeover_which_lands_a_pr_from_the_main_checkout(self) -> None:
        for command in (
            "make takeover PROJECT=process-reset",
            "make takeover PROJECT=process-reset NAME=hart-1",
            f"cd {MAIN} && make takeover PROJECT=process-reset",
            "python3 factory/agent/lanes.py takeover process-reset",
            f"python3 {MAIN}/factory/agent/lanes.py takeover process-reset --name hart-1",
            "./factory/agent/lanes.py takeover process-reset",
            "env python3 factory/agent/lanes.py takeover process-reset",
            "bash -c 'python3 factory/agent/lanes.py takeover p'",
            "python3 factory/agent/takeover_ship.py run --project p --name n --at 2026-12-06T22:00:00",
            "nohup python3 factory/agent/takeover_ship.py run --project p --name n --at x &",
            "python3 factory/agent/takeover_resync.py . wiki/projects/p.md --name n --at 2026-12-06T22:00:00",
            f"python3 {MAIN}/factory/agent/takeover_resync.py /tmp/t wiki/projects/p.md --name n --at x",
        ):
            with self.subTest(command=command):
                done = run(SUBAGENT_GUARD, command, str(ROOT))
                self.assertEqual(done.returncode, 2, done.stderr)

    def test_the_lane_commands_that_share_lanes_py_still_pass(self) -> None:
        for command in (
            'make note PROJECT=process-reset LANE=P-L46 ETA=+50m TEXT="build started"',
            'make note TEXT="takeover tested"',
            "python3 factory/agent/lanes.py status --short",
            "python3 factory/agent/lanes.py note 'takeover started' --project process-reset",
            "grep -n takeover factory/agent/lanes.py",
            "python3 -m unittest factory/audit/tests/test_takeover_ship.py",
        ):
            with self.subTest(command=command):
                done = run(SUBAGENT_GUARD, command, str(ROOT))
                self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
