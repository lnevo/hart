import shutil
import subprocess
import unittest
from pathlib import Path

JS = Path(__file__).with_name("admin_build_times_test.js")
MEASURES_JS = Path(__file__).with_name("admin_build_times_measures_test.js")
PLATFORM_JS = Path(__file__).with_name("admin_build_times_platform_test.js")
CUTS_JS = Path(__file__).with_name("admin_build_times_cuts_test.js")
LANDING_JS = Path(__file__).with_name("admin_build_times_landing_test.js")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class BuildTimesCompare(unittest.TestCase):
    def test_compare_view(self):
        r = subprocess.run(["node", str(JS)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_top_row_measures(self):
        r = subprocess.run(["node", str(MEASURES_JS)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_platform_filter(self):
        r = subprocess.run(["node", str(PLATFORM_JS)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_cuts(self):
        r = subprocess.run(["node", str(CUTS_JS)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_landing_on_the_engineering_page(self):
        r = subprocess.run(["node", str(LANDING_JS)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
