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
    "tools/cats/fetch_cats_3.2.sh": "cats/scripts/fetch_cats_3.2.sh",
    "tools/cats/fetch_cats_src.sh": "cats/scripts/fetch_cats_src.sh",
    "tools/cats/install_into_jmri.sh": "cats/scripts/install_into_jmri.sh",
    "tools/ops/pull_tables.sh": "jmri/scripts/pull_tables.sh",
    "tools/ops/pull_tables_pi.sh": "jmri/scripts/pull_tables_pi.sh",
}


class MovedScriptWrappers(unittest.TestCase):
    def test_each_moved_script_is_there_and_runnable(self) -> None:
        for old, new in WRAPPERS.items():
            with self.subTest(old=old):
                self.assertTrue(os.access(ROOT / old, os.X_OK))
                self.assertTrue(os.access(ROOT / new, os.X_OK))

    def test_a_wrapper_runs_its_moved_script_with_the_same_arguments(self) -> None:
        for old, new in WRAPPERS.items():
            with self.subTest(old=old), tempfile.TemporaryDirectory() as tmp:
                fake = Path(tmp)
                (fake / old).parent.mkdir(parents=True)
                shutil.copy2(ROOT / old, fake / old)
                (fake / new).parent.mkdir(parents=True, exist_ok=True)
                (fake / new).write_text('#!/usr/bin/env bash\necho "moved $*"\n', encoding="utf-8")
                (fake / new).chmod(0o755)
                done = subprocess.run(
                    ["bash", str(fake / old), "--status", "a b"], capture_output=True, text=True, timeout=30
                )
                self.assertEqual((done.returncode, done.stdout), (0, "moved --status a b\n"), done.stderr)


if __name__ == "__main__":
    unittest.main()
