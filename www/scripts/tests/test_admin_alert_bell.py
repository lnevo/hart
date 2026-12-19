import shutil
import subprocess
import unittest
from pathlib import Path

JS = Path(__file__).with_name("admin_alert_bell_test.js")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class AlertBell(unittest.TestCase):
    def test_kinds_grace_and_order(self):
        r = subprocess.run(["node", str(JS)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
