"""factory/audit/check_factory_ceiling.py, the Factory size ceiling: wiki/projects/repo-trim.md, criterion 12."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import check_factory_ceiling as CFC  # noqa: E402

DOMAINS = textwrap.dedent(
    """\
    no_domain = []

    [[domain]]
    id = "factory"
    label = "Factory"
    paths = ["factory/**"]
    publishes = []

    [[domain]]
    id = "layout"
    label = "Layout"
    paths = ["jmri/**"]
    publishes = []
    """
)
HEADER = "date,pr_or_branch,lines_added,reason\n"
ROW = '2026-12-12,agent/claude/f3,{n},"F3 ceiling check"\n'


class Ceiling(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        self.put(CFC.MANIFEST, DOMAINS)
        self.put(CFC.REASONS, HEADER)
        self.put("factory/agent/a.py", "a = 1\n" * 10)
        self.put("factory/agent/tests/test_a.py", "t = 1\n" * 5)
        self.put("jmri/b.py", "b = 1\n" * 3)
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        env = {**os.environ, "CHECK_BASE": self.git("rev-parse", "HEAD")}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def put(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def check(self) -> tuple[int, str]:
        self.git("add", ".")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = CFC.main([], root=self.root)
        return rc, out.getvalue() + err.getvalue()

    def test_a_rise_without_a_row_fails_and_says_how_to_add_one(self) -> None:
        self.put("factory/agent/a.py", "a = 1\n" * 12)
        self.put("factory/agent/c.py", "c = 1\n")
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("base 10 ", out)
        self.assertIn("head 13, delta +3", out)
        self.assertIn("+2 factory/agent/a.py", out)
        self.assertIn("+1 factory/agent/c.py", out)
        self.assertIn(f"add a row to {CFC.REASONS}", out)

    def test_a_rise_with_a_row_passes(self) -> None:
        self.put("factory/agent/a.py", "a = 1\n" * 13)
        self.put(CFC.REASONS, HEADER + ROW.format(n=3))
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn("F3 ceiling check", out)

    def test_a_row_for_fewer_lines_than_the_rise_fails(self) -> None:
        self.put("factory/agent/a.py", "a = 1\n" * 13)
        self.put(CFC.REASONS, HEADER + ROW.format(n=2))
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("give 2 lines, the change adds 3", out)

    def test_a_row_already_in_the_base_does_not_count(self) -> None:
        self.put(CFC.REASONS, HEADER + ROW.format(n=50))
        self.git("add", ".")
        self.git("commit", "-qm", "row")
        os.environ["CHECK_BASE"] = self.git("rev-parse", "HEAD")
        self.put("factory/agent/a.py", "a = 1\n" * 11)
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("adds no row", out)

    def test_lines_going_down_pass(self) -> None:
        self.put("factory/agent/a.py", "a = 1\n" * 4)
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn("delta -6", out)

    def test_unchanged_passes(self) -> None:
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn("delta +0", out)

    def test_a_growing_test_file_or_other_domain_is_not_counted(self) -> None:
        self.put("factory/agent/tests/test_a.py", "t = 1\n" * 50)
        self.put("factory/agent/test_b.py", "t = 1\n" * 50)
        self.put("jmri/b.py", "b = 1\n" * 50)
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn("delta +0", out)

    def test_a_file_moved_into_factory_by_domains_toml_counts(self) -> None:
        moved = DOMAINS.replace('paths = ["factory/**"]', 'paths = ["factory/**", "jmri/b.py"]')
        self.put(CFC.MANIFEST, moved.replace('paths = ["jmri/**"]', 'paths = ["jmri/**"]\nexclude = ["jmri/b.py"]'))
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("delta +3", out)

    def test_a_deleted_file_counts_down(self) -> None:
        (self.root / "factory/agent/a.py").unlink()
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn("head 0, delta -10", out)

    def test_a_base_row_changed_or_a_bad_file_stops_with_2(self) -> None:
        self.put(CFC.REASONS, HEADER + ROW.format(n=5))
        self.git("add", ".")
        self.git("commit", "-qm", "row")
        os.environ["CHECK_BASE"] = self.git("rev-parse", "HEAD")
        self.put(CFC.REASONS, HEADER + ROW.format(n=6))
        rc, out = self.check()
        self.assertEqual(rc, 2, out)
        self.assertIn("changed or removed", out)
        for bad in (
            "date,reason\n",
            HEADER + "12/12,x,3,why\n",
            HEADER + "2026-12-12,x,0,why\n",
            HEADER + "2026-12-12,x,3,\n",
        ):
            with self.subTest(bad=bad):
                self.put(CFC.REASONS, bad)
                self.assertEqual(self.check()[0], 2)
        (self.root / CFC.REASONS).unlink()
        self.assertEqual(self.check()[0], 2)

    def test_a_bad_count_or_date_names_the_file_row_and_value(self) -> None:
        for bad, says in (
            ("2026-12-12,x,²,why\n", "lines_added must be a whole number above 0, not '²'"),
            ("2026-12-12,x,٣,why\n", "not '٣'"),
            ("2026-13-45,x,3,why\n", "the date '2026-13-45' is not a real YYYY-MM-DD date"),
            ("2026-02-30,x,3,why\n", "'2026-02-30'"),
            ("٢026-12-12,x,3,why\n", "is not a real YYYY-MM-DD date"),
        ):
            with self.subTest(bad=bad):
                self.put(CFC.REASONS, HEADER + ROW.format(n=1) + bad)
                rc, out = self.check()
                self.assertEqual(rc, 2, out)
                self.assertIn(f"{CFC.REASONS} line 3: ", out)
                self.assertIn(says, out)

    def test_the_example_row_uses_today(self) -> None:
        self.put("factory/agent/a.py", "a = 1\n" * 11)
        with mock.patch.object(CFC.datetime, "date", wraps=CFC.datetime.date) as date:
            date.today.return_value = CFC.datetime.date(2027, 3, 4)
            rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("  2027-03-04,agent/claude/<topic>,1,", out)

    def test_a_base_that_is_no_commit_stops_with_2(self) -> None:
        os.environ["CHECK_BASE"] = "0" * 40
        rc, out = self.check()
        self.assertEqual(rc, 2, out)
        self.assertIn("CHECK_BASE", out)


if __name__ == "__main__":
    unittest.main()
