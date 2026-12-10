"""The wrappers W4 left at old script paths run the moved scripts: wiki/decisions/ADR-044-platform-domains.md"""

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
WRAPPERS = {
    "tools/ops/cs105.sh": "ops/hart-ops/bin/cs105.sh",
    "tools/ops/loco_roster_import.sh": "ops/hart-ops/bin/loco_roster_import.sh",
    "tools/ops/pull_ops.sh": "ops/hart-ops/bin/pull_ops.sh",
    "tools/ops/pull_roster.sh": "ops/hart-ops/bin/pull_roster.sh",
    "tools/ops/rebuild_publications.sh": "ops/hart-ops/bin/rebuild_publications.sh",
    "tools/ops/setup_car_cards_workspace.sh": "ops/hart-ops/bin/setup_car_cards_workspace.sh",
    "tools/ops/check_locos.py": "ops/hart-ops/bin/check_locos.py",
    "tools/ops/check_roster.py": "ops/hart-ops/bin/check_roster.py",
}


class MovedScriptWrappers(unittest.TestCase):
    def test_each_moved_script_is_there_and_runnable(self) -> None:
        for old, new in WRAPPERS.items():
            with self.subTest(old=old):
                self.assertTrue((ROOT / old).is_file() and (ROOT / new).is_file())
                if old.endswith(".sh"):
                    self.assertTrue(os.access(ROOT / old, os.X_OK) and os.access(ROOT / new, os.X_OK))

    def test_a_wrapper_runs_its_moved_script_with_the_same_arguments(self) -> None:
        for old, new in WRAPPERS.items():
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                fake = Path(tmp)
                (fake / old).parent.mkdir(parents=True)
                shutil.copy2(ROOT / old, fake / old)
                (fake / new).parent.mkdir(parents=True, exist_ok=True)
                stub = "import sys\nprint('moved', *sys.argv[1:])\n" if new.endswith(".py") else 'echo "moved $*"\n'
                (fake / new).write_text(stub, encoding="utf-8")
                (fake / new).chmod(0o755)
                run = [sys.executable] if old.endswith(".py") else ["bash"]
                done = subprocess.run(
                    [*run, str(fake / old), "--status", "a b"], capture_output=True, text=True, timeout=30
                )
                self.assertEqual((done.returncode, done.stdout), (0, "moved --status a b\n"), done.stderr)


if __name__ == "__main__":
    unittest.main()
