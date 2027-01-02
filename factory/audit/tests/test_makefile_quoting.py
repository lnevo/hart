"""Caller values reach the Makefile's recipes as plain words: lane RP-L1b of archive/history/wiki/projects/repo-python.md."""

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
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# why: sh starts in a tenth of Python's time; NUL ends each word, the one byte no argument holds
STUB = '#!/bin/sh\nprintf \'%s\\0\' "$#" "$@" >> "$STUB_LOG"\n'


@unittest.skipUnless(shutil.which("make"), "no make")
class Recipes(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stub = self.tmp / "stub"
        self.stub.write_text(STUB, encoding="utf-8")
        self.stub.chmod(0o755)
        self.log = self.tmp / "argv.log"
        # why: a run under make test inherits its TESTS through MAKEFLAGS; the child make gets only what each case sets
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.tmp), "STUB_LOG": str(self.log)}
        marks = " ".join(f"{c}touch {self.tmp}/m{i}" for i, c in enumerate(";|&", 1))
        self.evil = f'a\'b "c" {marks} `touch {self.tmp}/m4` $(touch {self.tmp}/m5) $(shell touch {self.tmp}/m6) #h'

    def calls(self) -> list[list[str]]:
        words = iter(self.log.read_text(encoding="utf-8").split("\0")[:-1])
        return [[next(words) for _ in range(int(count))] for count in words]

    def make_n(self, target: str, values: dict[str, str]) -> str:
        done = subprocess.run(
            ["make", "-n", "--no-print-directory", target, f"PY={self.stub}", *(f"{k}={v}" for k, v in values.items())],
            cwd=ROOT,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def run_recipe(self, target: str, values: dict[str, str]) -> list[list[str]]:
        script = self.make_n(target, values)
        # why: in an empty folder, so a recipe that does run a word of the value leaves its files there, not in the repo
        here = self.tmp / "run"
        here.mkdir(exist_ok=True)
        subprocess.run(["/bin/sh", "-c", script], cwd=here, env=self.env, capture_output=True, timeout=60)
        self.assertEqual(sorted(p.name for p in here.iterdir()), [])
        return self.calls() if self.log.exists() else []

    def assert_nothing_ran(self) -> None:
        self.assertEqual(sorted(p.name for p in self.tmp.glob("m*")), [])


class CallerValues(Recipes):
    def test_a_quoted_what_arrives_as_text_and_runs_nothing(self) -> None:
        calls = self.run_recipe("wt", {"TOPIC": "t", "WHAT": self.evil})
        self.assert_nothing_ran()
        self.assertTrue(any(f"--what={self.evil}" in argv for argv in calls), calls)


if __name__ == "__main__":
    unittest.main()
