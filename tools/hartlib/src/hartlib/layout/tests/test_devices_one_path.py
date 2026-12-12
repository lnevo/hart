"""The device master is reached through hartlib.layout.devices only (T6a step 0), so splitting it in two changes one module.

The scan of the repo for code outside hartlib that names or opens the devices files is a static check,
factory/audit/check_devices_one_path.py (check.sh job devices-one-path). Here: the one file that check allows to name
them (jmri/build/schematic/panel_stamps.py, which cannot import hartlib in its shell test) holds hartlib's names, and the
path helpers place the files under a folder.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import devices  # noqa: E402

REPO = hartlib.root.REPO_ROOT

ALLOWED = "jmri/build/schematic/panel_stamps.py"  # check_devices_one_path.ALLOWED


class OnePathTest(unittest.TestCase):
    def test_the_allowed_copy_is_hartlibs_name(self):
        spec = importlib.util.spec_from_file_location("panel_stamps", REPO / ALLOWED)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["panel_stamps"] = mod  # dataclasses look their module up here
        spec.loader.exec_module(mod)
        self.assertEqual(mod.DEVICES_FILE, devices.MASTER_FILE)
        self.assertEqual(mod.DEVICES_FIELD_FILE, devices.FIELD_FILE)
        self.assertEqual(devices.MASTER_FILE, devices.GENERATED_FILE)

    def test_master_path_under_a_folder(self):
        self.assertEqual(devices.master_path(Path("/x")), Path("/x") / devices.MASTER_FILE)
        self.assertEqual(devices.master_path(), devices.MASTER)
        self.assertEqual(devices.field_path(Path("/x")), Path("/x") / devices.FIELD_FILE)
        self.assertEqual(devices.Files.under(Path("/x")).field, Path("/x") / devices.FIELD_FILE)


if __name__ == "__main__":
    unittest.main()
