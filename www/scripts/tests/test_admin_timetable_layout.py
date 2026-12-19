import shutil
import subprocess
import unittest
from pathlib import Path

JS = Path(__file__).with_name("admin_timetable_layout_test.js")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TimetableLayout(unittest.TestCase):
    def test_rebuild_cases(self):
        r = subprocess.run(["node", str(JS)], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
