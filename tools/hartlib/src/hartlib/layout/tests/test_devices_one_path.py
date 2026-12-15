"""The device master is reached through hartlib.layout.devices only (T6a step 0), so splitting it in two changes one module.

The scan of the repo for code outside hartlib that names or opens the devices files is a static check,
factory/audit/check_devices_one_path.py (check.sh job data-readers). Here: the path helpers place the files under a
folder.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import devices  # noqa: E402

REPO = hartlib.root.REPO_ROOT


class OnePathTest(unittest.TestCase):
    def test_the_master_is_the_generated_file(self):
        self.assertEqual(devices.MASTER_FILE, devices.GENERATED_FILE)

    def test_master_path_under_a_folder(self):
        self.assertEqual(devices.master_path(Path("/x")), Path("/x") / devices.MASTER_FILE)
        self.assertEqual(devices.master_path(), devices.MASTER)
        self.assertEqual(devices.field_path(Path("/x")), Path("/x") / devices.FIELD_FILE)
        self.assertEqual(devices.Files.under(Path("/x")).field, Path("/x") / devices.FIELD_FILE)


if __name__ == "__main__":
    unittest.main()
