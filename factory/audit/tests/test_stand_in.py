from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stand_in import source, stand_in

SSH = '#!/bin/sh\necho "$(basename "$0") $*"\ncase "$1" in true) exit 0 ;; esac\necho "unknown call" >&2\nexit 99\n'
PYTHON = f"#!{sys.executable}\nimport sys\nprint(sys.argv[1:])\nsys.exit(0 if sys.argv[1] == 'true' else 99)\n"


class StandIn(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name)
        self.env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}

    def ssh(self, *args: str) -> tuple[int, str, str]:
        done = subprocess.run(["ssh", *args], env=self.env, capture_output=True, text=True, timeout=30)
        return done.returncode, done.stdout, done.stderr

    def test_a_known_call_passes_and_an_unknown_one_fails_with_the_stand_ins_own_code(self) -> None:
        stand_in(self.bin / "ssh", SSH)
        self.assertEqual(self.ssh("true"), (0, "ssh true\n", ""))
        self.assertEqual(self.ssh("rm", "a b"), (99, "ssh rm a b\n", "unknown call\n"))
        stand_in(self.bin / "ssh", PYTHON)
        self.assertEqual(self.ssh("true", "a b"), (0, "['true', 'a b']\n", ""))
        self.assertEqual(self.ssh("rm")[0], 99)

    def test_a_lost_text_fails_and_a_write_to_the_link_is_refused(self) -> None:
        link = stand_in(self.bin / "ssh", SSH)
        if os.geteuid():  # why: root may write to any file
            with self.assertRaises(PermissionError):
                link.write_text("#!/bin/sh\nexit 0\n")
        source(link).unlink()
        self.assertEqual(self.ssh("true")[0], 126)


if __name__ == "__main__":
    unittest.main()
