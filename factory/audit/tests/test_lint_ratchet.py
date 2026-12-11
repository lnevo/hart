"""The code card's lint ratchet, lint_ratchet.py and check_ruff.py (wiki/report-cards.md)."""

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
import report_cards_measure as rm  # noqa: E402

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


class RisesTests(Ruff):
    def test_worse_fails_naming_the_file_the_counts_and_the_fix(self) -> None:
        got = lr.rises(self.ruff, {"tools/a.py": SIMPLE + BLIND}, {"tools/a.py": SIMPLE})
        self.assertEqual(got, [lr.Rise("tools/a.py", "BLE001", 0, 1)])
        self.assertIn("tools/a.py: BLE001 findings rose from 0 at the base to 1", got[0].message())
        self.assertIn("catch the exceptions the code raises", got[0].message())

    def test_same_and_better_pass(self) -> None:
        self.assertEqual(lr.rises(self.ruff, {"a.py": BLIND}, {"a.py": BLIND}), [])
        self.assertEqual(lr.rises(self.ruff, {"a.py": SIMPLE}, {"a.py": BLIND + branches(12)}), [])

    def test_a_new_file_starts_at_zero(self) -> None:
        got = lr.rises(self.ruff, {"a.py": branches(12)}, {"a.py": None})
        self.assertEqual([r.rule for r in got], ["C901"])
        self.assertEqual(lr.rises(self.ruff, {"a.py": SIMPLE}, {}), [])

    def test_a_count_moved_to_another_rule_still_fails_there(self) -> None:
        got = lr.rises(self.ruff, {"a.py": "def f(a, b, c, d, e, f):\n    return a\n"}, {"a.py": BLIND})
        self.assertEqual([(r.rule, r.before, r.after) for r in got], [("PLR0913", 0, 1)])

    def test_jython_and_python_2_files_are_not_counted(self) -> None:
        self.assertEqual(lr.rises(self.ruff, {"a.py": "print 'x'\n" + BLIND}, {"a.py": None}), [])
        self.assertEqual(lr.rises(self.ruff, {"a.py": "import jmri\n" + BLIND}, {"a.py": None}), [])

    def test_the_report_card_counts_the_same_rules(self) -> None:
        self.assertEqual(rm.RUFF_RULES, lr.RULES)
        self.assertEqual(rm.ruff_counts(self.ruff, {"a.py": BLIND}), {"a.py": {"BLE001": 1}})


class HeldTests(Ruff):
    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.git("init", "-q")
        self.write("tools/a.py", BLIND)
        self.write("tools/tests/test_a.py", SIMPLE)
        self.git("add", ".")
        self.git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True).stdout

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")

    def test_a_changed_file_is_held_to_its_base_count(self) -> None:
        self.write("tools/a.py", BLIND + BLIND.replace("def g", "def h"))
        with mock.patch.dict(os.environ, {"CHECK_BASE": self.base}):
            got = lr.check(self.root, self.ruff)
        self.assertEqual(got, [lr.Rise("tools/a.py", "BLE001", 1, 2)])

    def test_a_renamed_file_is_held_to_its_source(self) -> None:
        self.git("mv", "tools/a.py", "tools/b.py")
        self.assertEqual(lr.held(self.root, self.ruff, self.base, ["tools/b.py"]), [])

    def test_a_test_file_is_not_graded(self) -> None:
        self.write("tools/tests/test_a.py", BLIND)
        self.assertEqual(lr.held(self.root, self.ruff, self.base, ["tools/tests/test_a.py"]), [])

    def test_the_hook_compares_the_edited_file_with_head(self) -> None:
        self.write("tools/a.py", BLIND + branches(12))
        (self.root / "requirements.txt").write_text(
            (ROOT / "requirements.txt").read_text(encoding="utf-8"), encoding="utf-8"
        )
        with mock.patch.object(cr, "candidates", lambda root: [self.ruff]):
            got = cr.held_to_head(self.root, str(self.root / "tools/a.py"))
        self.assertEqual(len(got), 1)
        self.assertIn("C901 findings rose from 0 at the base to 1", got[0])

    def test_a_git_failure_in_the_hook_is_a_setup_error_so_the_edit_is_not_blocked(self) -> None:
        (self.root / "requirements.txt").write_text(
            (ROOT / "requirements.txt").read_text(encoding="utf-8"), encoding="utf-8"
        )
        failing = mock.patch.object(lr, "held", side_effect=lr.ratchet_base.BaseError("git timed out"))
        with mock.patch.object(cr, "candidates", lambda root: [self.ruff]), failing:
            with self.assertRaisesRegex(cr.RuffSetupError, "lint ratchet: git timed out"):
                cr.held_to_head(self.root, str(self.root / "tools/a.py"))


class MainTests(unittest.TestCase):
    def test_a_rise_fails_the_whole_repo_run_and_a_base_error_cannot_run(self) -> None:
        rise = lr.Rise("tools/a.py", "C901", 2, 3)
        quiet = (
            mock.patch.object(cr, "run", return_value=(0, "")),
            mock.patch.object(cr, "format_check", return_value=(0, "")),
        )
        with quiet[0], quiet[1], mock.patch.object(cr, "held_to_base", return_value=[rise]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cr.main([]), 1)
        self.assertIn("tools/a.py: C901 findings rose from 2 at the base to 3", out.getvalue())
        with (
            quiet[0],
            quiet[1],
            mock.patch.object(cr, "held_to_base", side_effect=cr.ratchet_base.BaseError("no base")),
        ):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cr.main([]), 2)
        with quiet[0], quiet[1], mock.patch.object(cr, "held_to_base", return_value=[]):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cr.main([]), 0)

    def test_named_files_skip_the_ratchet(self) -> None:
        quiet = (
            mock.patch.object(cr, "run", return_value=(0, "")),
            mock.patch.object(cr, "format_check", return_value=(0, "")),
        )
        with quiet[0], quiet[1], mock.patch.object(cr, "held_to_base") as held:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cr.main(["x.py"]), 0)
        held.assert_not_called()


class UnreadableTests(unittest.TestCase):
    def test_output_that_is_not_ruffs_json_is_a_lint_error_not_a_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "ruff"
            for out in ("not json", "[1, 2]"):
                fake.write_text(f"#!/bin/sh\necho '{out}'\n", encoding="utf-8")
                fake.chmod(0o755)
                with self.subTest(out=out), self.assertRaises(lr.LintError):
                    lr.counts(fake, {"a.py": SIMPLE})


class UnreadableBaseTests(Ruff):
    def test_a_base_that_did_not_parse_is_not_compared_as_zero(self) -> None:
        self.assertEqual(lr.rises(self.ruff, {"a.py": BLIND}, {"a.py": "print 'x'\n"}), [])
        self.assertEqual(lr.rises(self.ruff, {"a.py": BLIND}, {"a.py": "import jmri\n"}), [])


if __name__ == "__main__":
    unittest.main()
