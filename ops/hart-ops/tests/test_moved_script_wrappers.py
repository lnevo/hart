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

    def test_help_prints_the_moved_scripts_header_and_runs_nothing(self) -> None:
        for old, new in WRAPPERS.items():
            if old == "tools/ops/check_roster.py":  # why: its own argparse prints --help, options included
                continue
            for flag in ("-h", "--help"):
                with self.subTest(old=old, flag=flag), tempfile.TemporaryDirectory() as tmp:
                    fake = Path(tmp)
                    (fake / old).parent.mkdir(parents=True)
                    shutil.copy2(ROOT / old, fake / old)
                    (fake / new).parent.mkdir(parents=True, exist_ok=True)
                    ran = fake / "ran"
                    if new.endswith(".py"):
                        stub = f'"""Usage: the moved check."""\nopen({str(ran)!r}, "w").close()\n'
                    else:
                        stub = f"#!/usr/bin/env bash\n# Usage: the moved script.\ntouch {ran}\n"
                    (fake / new).write_text(stub, encoding="utf-8")
                    (fake / new).chmod(0o755)
                    run = [sys.executable] if old.endswith(".py") else ["bash"]
                    done = subprocess.run([*run, str(fake / old), flag], capture_output=True, text=True, timeout=30)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertIn("Usage: the moved", done.stdout)
                    self.assertFalse(ran.exists())

    def test_help_on_a_moved_script_stops_before_it_does_anything(self) -> None:
        heads = {
            "pull_ops.sh": "Operations Pro session state",
            "rebuild_publications.sh": "Regenerate the publications",
            "setup_car_cards_workspace.sh": "Wire the car-cards workspace",
        }
        for name, head in heads.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                script = Path(tmp) / "ops/hart-ops/bin" / name
                script.parent.mkdir(parents=True)
                shutil.copy2(ROOT / "ops/hart-ops/bin" / name, script)
                done = subprocess.run(["bash", str(script), "--help"], capture_output=True, text=True, timeout=30)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn(head, done.stdout)
                self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["ops"])


if __name__ == "__main__":
    unittest.main()
