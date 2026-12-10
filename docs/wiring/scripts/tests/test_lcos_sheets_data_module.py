"""The mast sheets module and its siblings load from one folder: wiki/projects/lcos-standard-build.md."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("docs/wiring/scripts")


class SheetsModuleTest(unittest.TestCase):
    def test_the_sheets_module_loads_its_siblings_from_the_wiring_scripts_folder(self) -> None:
        import lcos_sheets_data as sheets

        here = ROOT / "docs/wiring/scripts"
        for mod in (sheets, sheets.rules, sheets.slots, sheets.standard):
            self.assertEqual(here, Path(mod.__file__).resolve().parent, mod.__name__)
        self.assertIn("ruling 15", sheets.RULE_SOURCE)


if __name__ == "__main__":
    unittest.main()
