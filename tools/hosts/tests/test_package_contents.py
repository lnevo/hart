"""A parked Dispatcher System's traininfo is mirrored only from a package that holds it. The Pi's apply step runs here
on a made-up drop (pi_drop); the staged package is checked in test_deploy_stage.py.
"""

from __future__ import annotations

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
    from pi_drop import applied, files_under


class ParkedFeatures(unittest.TestCase):
    """The deploy ships none of the Dispatcher System's files, and no apply step removes the copies already
    installed on a host: they stay until removed by hand."""

    OLD = "JMRI_UserFiles/dispatcher/traininfo/Old_Route.xml"

    def test_the_pi_keeps_its_traininfo_when_the_package_has_none(self) -> None:
        with applied({}, installed={self.OLD: "<old/>\n"}) as pi:
            self.assertEqual(pi.code, 0, pi.out)
            self.assertEqual(files_under(pi.user_files / "dispatcher"), ["traininfo/Old_Route.xml"])
            self.assertIn("dispatcher files not in the package (parked)", pi.out)

    def test_the_pi_mirrors_the_traininfo_a_package_holds(self) -> None:
        package = {"jmri/layouts/hart/dispatcher/traininfo/New_Route.xml": "<new/>\n"}
        with applied(package, installed={self.OLD: "<old/>\n"}) as pi:
            self.assertEqual(pi.code, 0, pi.out)
            self.assertEqual(files_under(pi.user_files / "dispatcher"), ["traininfo/New_Route.xml"])


if __name__ == "__main__":
    unittest.main()
