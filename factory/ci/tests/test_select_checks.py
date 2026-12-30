"""factory/ci/select_checks.py --kept: the unit tests CI runs."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/ci")
import select_checks as sc


class Names(unittest.TestCase):
    def test_ci_runs_only_the_kept_files(self) -> None:
        self.assertEqual(set(sc.kept()), {u.test for u in sc.units()})
        self.assertLessEqual({t.split("::")[0] for t in sc.ALWAYS_TESTS}, set(sc.kept()))
        hosts = "tools/hosts/tests"
        self.assertEqual(
            {
                f"{hosts}/test_deploy_gates.py::PiChangedSinceLastDeploy",
                f"{hosts}/test_deploy_gates_ship.py::LiveCheckoutRuns",
                f"{hosts}/test_deploy_gates_ship.py::OperatingFlagRefusal",
                f"{hosts}/test_deploy_gates_ship.py::StepsRunAlone",
            },
            set(sc.kept_lines()) - set(sc.kept()),
        )


if __name__ == "__main__":
    unittest.main()
