import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


@unittest.skipUnless(shutil.which("node"), "node not installed")
class NavCrumb(unittest.TestCase):
    def test_home_icon_heads_every_trail_and_menu_lines(self):
        r = subprocess.run(["node", str(HERE / "nav_crumb_test.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
