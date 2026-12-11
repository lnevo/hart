"""The Ops shell scripts that moved out of tools/ops: wiki/decisions/ADR-044-platform-domains.md"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
SCRIPTS = (
    "ops/hart-ops/bin/cs105.sh",
    "ops/hart-ops/bin/loco_roster_import.sh",
    "ops/hart-ops/bin/pull_ops.sh",
    "ops/hart-ops/bin/pull_roster.sh",
    "ops/hart-ops/bin/rebuild_publications.sh",
    "ops/hart-ops/bin/setup_car_cards_workspace.sh",
)
HELP_HEADS = {
    "ops/hart-ops/bin/pull_ops.sh": "Operations Pro session state",
    "ops/hart-ops/bin/rebuild_publications.sh": "Regenerate the publications",
    "ops/hart-ops/bin/setup_car_cards_workspace.sh": "Wire the car-cards workspace",
}


class BinShellScripts(unittest.TestCase):
    def test_each_script_is_executable(self) -> None:
        for rel in SCRIPTS:
            with self.subTest(rel=rel):
                self.assertTrue((ROOT / rel).is_file() and os.access(ROOT / rel, os.X_OK))

    def test_help_stops_before_it_does_anything(self) -> None:
        for rel, head in HELP_HEADS.items():
            for flag in ("-h", "--help"):
                with self.subTest(rel=rel, flag=flag), tempfile.TemporaryDirectory() as tmp:
                    script = Path(tmp) / rel
                    script.parent.mkdir(parents=True)
                    shutil.copy2(ROOT / rel, script)
                    done = subprocess.run(["bash", str(script), flag], capture_output=True, text=True, timeout=30)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertIn(head, done.stdout)
                    self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["ops"])


if __name__ == "__main__":
    unittest.main()
