from __future__ import annotations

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
HELPER = ROOT / "tools/env/repo_python.sh"


class RepoPython(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        (self.repo / "tools/env").mkdir(parents=True)
        shutil.copy(HELPER, self.repo / "tools/env/repo_python.sh")
        (self.repo / ".python-version").write_text("3.13\n", encoding="utf-8")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.home = self.tmp / "home"
        self.home.mkdir()
        # why: PATH holds only `dirname`, so a python3.13 under /usr/bin on Linux is not found.
        self.sys = self.tmp / "sys"
        self.sys.mkdir()
        (self.sys / "dirname").symlink_to(shutil.which("dirname") or "/usr/bin/dirname")

    def tool(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        path.chmod(0o755)
        return path

    def py(self, **env: str) -> str:
        base = {"PATH": f"{self.bin}:{self.sys}", "HOME": str(self.home)}
        done = subprocess.run(
            [
                "/bin/bash",
                "-c",
                'set -euo pipefail; source "$1"; printf %s "$PY"',
                "x",
                str(self.repo / "tools/env/repo_python.sh"),
            ],
            cwd=self.tmp,
            env={**base, **env},
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_a_py_in_the_environment_is_kept(self) -> None:
        self.tool(self.home / ".cache/hart/venv-3.13/bin/python")
        self.assertEqual(self.py(PY="/some/python"), "/some/python")

    def test_the_repo_venv_comes_first(self) -> None:
        venv = self.tool(self.home / ".cache/hart/venv-3.13/bin/python")
        self.tool(self.bin / "python3.13")
        self.assertEqual(self.py(), str(venv))

    def test_hart_venv_names_another_venv(self) -> None:
        venv = self.tool(self.tmp / "other/bin/python")
        self.assertEqual(self.py(HART_VENV=str(self.tmp / "other")), str(venv))

    def test_without_a_venv_python_of_the_version_on_path(self) -> None:
        self.tool(self.bin / "python3.13")
        self.assertEqual(self.py(), "python3.13")

    def test_with_neither_python3(self) -> None:
        self.assertEqual(self.py(), "python3")

    def test_a_missing_or_odd_version_file_gives_python3(self) -> None:
        self.tool(self.bin / "python3.13")
        self.tool(self.bin / "pythonx")
        for text in (None, "x\n", "3.13; rm -rf /\n", ""):
            with self.subTest(text=text):
                version = self.repo / ".python-version"
                if text is None:
                    version.unlink(missing_ok=True)
                else:
                    version.write_text(text, encoding="utf-8")
                self.assertEqual(self.py(), "python3")

    def test_a_version_file_without_a_newline_is_read(self) -> None:
        (self.repo / ".python-version").write_text("3.13", encoding="utf-8")
        self.tool(self.bin / "python3.13")
        self.assertEqual(self.py(), "python3.13")


if __name__ == "__main__":
    unittest.main()
