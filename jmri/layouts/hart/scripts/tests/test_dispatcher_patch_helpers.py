import unittest
from pathlib import Path


import sys
sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

JYTHON_RUNTIME_SCRIPTS = (
    hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/hide_cats_desk_windows.py",
    hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/panel_status.py",
    hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/jmri_cmd_watcher.py",
)


class DispatcherJythonRuntimeGuardTest(unittest.TestCase):
    def test_preference_jython_scripts_do_not_enable_print_function(self):
        for path in JYTHON_RUNTIME_SCRIPTS:
            self.assertTrue(path.is_file(), msg="missing %s" % path.name)
            for line in path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                self.assertNotEqual(
                    stripped,
                    "from __future__ import print_function",
                    msg=(
                        "%s would leak print_function into JMRI's shared Jython "
                        "engine and break stock DispatcherSystem/Startup.py"
                        % path.name
                    ),
                )


if __name__ == "__main__":
    unittest.main()
