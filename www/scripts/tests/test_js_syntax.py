import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

JS = hartlib.root.REPO_ROOT / "www" / "js"


@unittest.skipUnless(shutil.which("node"), "node not installed")
class JsSyntax(unittest.TestCase):
    def test_every_site_script_parses(self):
        for f in sorted(JS.glob("*.js")):
            with self.subTest(file=f.name):
                r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
