"""The CATS shell scripts that moved out of tools/cats: wiki/decisions/ADR-044-platform-domains.md"""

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
SCRIPTS = ("cats/scripts/fetch_cats_3.2.sh", "cats/scripts/fetch_cats_src.sh", "cats/scripts/install_into_jmri.sh")
GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main"]


def git(where: Path, *args: str) -> None:
    subprocess.run(["git", *GIT_ID, "-C", str(where), *args], check=True, capture_output=True, timeout=30)


def copy_script(tmp: Path, rel: str) -> Path:
    script = tmp / rel
    script.parent.mkdir(parents=True)
    shutil.copy2(ROOT / rel, script)
    return script


class CatsShellScripts(unittest.TestCase):
    def test_each_script_is_executable(self) -> None:
        for rel in SCRIPTS:
            with self.subTest(rel=rel):
                self.assertTrue(os.access(ROOT / rel, os.X_OK))

    def test_install_stops_when_the_folder_has_no_jmri(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = copy_script(Path(tmp), "cats/scripts/install_into_jmri.sh")
            done = subprocess.run(["bash", str(script), tmp], capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 1)
            self.assertIn(f"JMRI not found at {tmp} (no jmri.jar)", done.stderr)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["cats"])

    def test_install_stops_when_the_cats_release_is_not_fetched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as jmri:
            (Path(jmri) / "jmri.jar").write_text("")
            script = copy_script(Path(tmp), "cats/scripts/install_into_jmri.sh")
            done = subprocess.run(["bash", str(script), jmri], capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 1)
            self.assertIn("CATS package missing", done.stderr)
            self.assertEqual(sorted(p.name for p in Path(jmri).iterdir()), ["jmri.jar"])

    def test_fetch_src_clones_then_pulls_into_the_gitignored_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            upstream = Path(tmp) / "upstream"
            upstream.mkdir()
            git(upstream, "init", "-q")
            (upstream / "A.java").write_text("class A {}\n")
            git(upstream, "add", "A.java")
            git(upstream, "commit", "-q", "-m", "one")
            script = copy_script(Path(tmp) / "repo", "cats/scripts/fetch_cats_src.sh")
            env = {**os.environ, "CATS_SRC_GIT": str(upstream)}
            first = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(first.returncode, 0, first.stderr)
            dest = Path(tmp) / "repo/tools/cats/src-repo"
            self.assertEqual((dest / "A.java").read_text(), "class A {}\n")
            (upstream / "B.java").write_text("class B {}\n")
            git(upstream, "add", "B.java")
            git(upstream, "commit", "-q", "-m", "two")
            second = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn(f"Updating {dest}", second.stdout)
            self.assertTrue((dest / "B.java").is_file())


if __name__ == "__main__":
    unittest.main()
