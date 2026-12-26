"""The code card's lint counts, lint_ratchet.py (wiki/report-cards.md): counted per file, and no rise fails check_ruff.py."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit", "factory/agent")
import check_ruff as cr  # noqa: E402
import lint_ratchet as lr  # noqa: E402

SIMPLE = "def f(x):\n    return x\n"
BLIND = "def g():\n    try:\n        return 1\n    except Exception:\n        return 0\n"


def branches(n: int) -> str:
    return "def f(x):\n" + "".join(f"    if x == {i}:\n        x += {i}\n" for i in range(n)) + "    return x\n"


class Ruff(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.ruff = cr.find_ruff(cr.pinned_version(ROOT), cr.candidates(ROOT))
        except cr.RuffSetupError as err:
            self.skipTest(str(err))


class CountsTests(Ruff):
    def test_each_rule_is_counted_per_file(self) -> None:
        got = lr.counts(self.ruff, {"a.py": SIMPLE, "b.py": BLIND, "c.py": branches(12) + BLIND})
        self.assertEqual(got, {"a.py": {}, "b.py": {"BLE001": 1}, "c.py": {"C901": 1, "BLE001": 1}})

    def test_a_count_per_rule_adds_up_over_the_functions_of_a_file(self) -> None:
        text = BLIND + BLIND.replace("def g", "def h")
        self.assertEqual(lr.counts(self.ruff, {"a.py": text}), {"a.py": {"BLE001": 2}})

    def test_no_files_gives_no_counts(self) -> None:
        self.assertEqual(lr.counts(self.ruff, {}), {})


class GradedTests(unittest.TestCase):
    def test_only_the_code_card_files_are_graded(self) -> None:
        self.assertTrue(lr.graded("tools/a.py"))
        for path in ("tools/tests/test_a.py", "tools/test_a.py", "archive/old.py", "external/x/y.py", "tools/a.sh"):
            with self.subTest(path=path):
                self.assertFalse(lr.graded(path))

    def test_jython_and_python_2_files_are_not_lintable(self) -> None:
        self.assertTrue(lr.lintable(SIMPLE))
        self.assertFalse(lr.lintable("print 'x'\n"))
        self.assertFalse(lr.lintable("import jmri\n" + BLIND))


class UnreadableTests(unittest.TestCase):
    def test_output_that_is_not_ruffs_json_is_a_lint_error_not_a_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "ruff"
            for out in ("not json", "[1, 2]"):
                fake.write_text(f"#!/bin/sh\necho '{out}'\n", encoding="utf-8")
                fake.chmod(0o755)
                with self.subTest(out=out), self.assertRaises(lr.LintError):
                    lr.counts(fake, {"a.py": SIMPLE})


class WholeRepoRunTests(Ruff):
    """check_ruff.py on a scratch repo whose base commit holds a file and whose working tree makes its counts rise."""

    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.git("init", "-q")
        self.write("requirements.txt", (ROOT / "requirements.txt").read_text(encoding="utf-8"))
        self.write("ruff.toml", '[lint]\nselect = ["E", "F"]\n')
        self.write("mypy.ini", (ROOT / "mypy.ini").read_text(encoding="utf-8"))
        self.write("tools/a.py", SIMPLE)
        self.git("add", ".")
        self.git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
        self.patches = (
            mock.patch.object(cr, "ROOT", self.root),
            mock.patch.object(cr, "candidates", lambda root: [self.ruff]),
            mock.patch.dict(os.environ, {"CHECK_BASE": self.git("rev-parse", "HEAD").strip()}),
        )
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True).stdout

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")

    def run_main(self) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return cr.main([]), out.getvalue()

    def test_a_file_with_a_new_lint_rise_passes_and_prints_nothing_about_it(self) -> None:
        self.write("tools/a.py", "\n\n".join((SIMPLE, BLIND, branches(12).replace("def f", "def h"))))
        self.git("add", ".")
        self.assertEqual(lr.counts(self.ruff, {"a.py": (self.root / "tools/a.py").read_text()})["a.py"].get("C901"), 1)
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertNotIn("rose", out)
        self.assertIn("no findings, and every CPython file is formatted", out)

    def test_a_plain_ruff_finding_still_fails(self) -> None:
        self.write("tools/a.py", "import os\n\n\n" + SIMPLE)
        self.git("add", ".")
        code, out = self.run_main()
        self.assertEqual(code, 1, out)
        self.assertIn("F401", out)

    def test_an_unformatted_file_still_fails(self) -> None:
        self.write("tools/a.py", "def f(x):\n    return   x\n")
        self.git("add", ".")
        code, out = self.run_main()
        self.assertEqual(code, 1, out)
        self.assertIn("not as ruff format writes them", out)


if __name__ == "__main__":
    unittest.main()
