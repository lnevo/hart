"""setup_wsl_python.sh with stand-in uv and make on PATH (wiki/projects/repo-python.md, lane RP-L3w)."""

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
from hartlib import root  # noqa: E402

SCRIPT = root.REPO_ROOT / "tools/hosts/remote/setup_wsl_python.sh"
UV = (
    'echo "uv $*" >>"$LOG"\n'
    "printf '#!/bin/sh\\necho Python 3.15.2\\n' >\"$HOME/.local/bin/python3.15\"\n"
    'chmod +x "$HOME/.local/bin/python3.15"'
)


class SetupWslPython(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.bin = self.home / ".local/bin"
        self.bin.mkdir(parents=True)
        self.log = self.tmp / "calls"
        # why: a scratch checkout holds a copy of the script, so its make venv runs the stand-in make
        repo = self.tmp / "repo"
        (repo / "tools/hosts/remote").mkdir(parents=True)
        (repo / ".python-version").write_text("3.15\n", encoding="utf-8")
        self.script = repo / "tools/hosts/remote/setup_wsl_python.sh"
        self.script.write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
        self.script.chmod(0o755)
        self.stub("make", 'echo "make $*" >>"$LOG"')
        self.stub("uv", UV)

    def stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def run_it(self, *args: str) -> subprocess.CompletedProcess:
        env = dict(os.environ, HOME=str(self.home), LOG=str(self.log), PATH="/usr/bin:/bin")
        return subprocess.run(["bash", str(self.script), *args], env=env, capture_output=True, text=True, timeout=60)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def test_installs_when_missing_then_builds_venv(self) -> None:
        r = self.run_it()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), ["uv python install 3.15", "make venv"])

    def test_second_run_skips_the_install(self) -> None:
        self.run_it()
        self.log.unlink()
        r = self.run_it()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), ["make venv"])

    def test_bad_version_refused_before_any_call(self) -> None:
        r = self.run_it("python")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_missing_uv_fails(self) -> None:
        (self.bin / "uv").unlink()
        r = self.run_it()
        self.assertEqual(r.returncode, 1)
        self.assertIn("uv is not installed", r.stderr)


if __name__ == "__main__":
    unittest.main()
