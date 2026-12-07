"""Every www/js/*.js file must parse (node --check)."""

import shutil
import subprocess
import unittest
from pathlib import Path

JS = Path(__file__).resolve().parents[2] / "js"


@unittest.skipUnless(shutil.which("node"), "node not installed")
class JsSyntax(unittest.TestCase):
    def test_all_parse(self):
        for f in sorted(JS.glob("*.js")):
            with self.subTest(file=f.name):
                r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
