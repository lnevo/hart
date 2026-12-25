"""Scripts moved onto hartlib: they find this checkout's files and edit a copy the same way.

Each writer runs on a copy of tables.xml in a temp folder with a throwaway HOME, so the repo
file and ~/JMRI_UserFiles stay untouched.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts"


def run(script: str, *args: str, home: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ, HOME=str(home))
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=home,
    )


class AuditTest(unittest.TestCase):
    def test_panel_contract_audit_passes_on_the_repo_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run("audit_panel_contracts.py", home=Path(tmp))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
