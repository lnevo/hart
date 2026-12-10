"""factory/ci/changed_coverage.py: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import changed_coverage as cc  # noqa: E402
import random_order  # noqa: E402

DIFF = textwrap.dedent(
    """\
    diff --git a/tools/x.py b/tools/x.py
    --- a/tools/x.py
    +++ b/tools/x.py
    @@ -3,0 +4,2 @@ def f():
    +    a = 1
    +    b = 2
    @@ -10 +12 @@
    -old
    +new
    @@ -20,3 +21,0 @@
    -gone
    diff --git a/tools/new.py b/tools/new.py
    new file mode 100644
    --- /dev/null
    +++ b/tools/new.py
    @@ -0,0 +1,3 @@
    +x
    +y
    +z
    diff --git a/tools/only_cut.py b/tools/only_cut.py
    --- a/tools/only_cut.py
    +++ b/tools/only_cut.py
    @@ -5,2 +4,0 @@
    -a
    -b
    """
)


class Parse(unittest.TestCase):
    def test_changed_lines_are_the_added_lines_of_each_file(self) -> None:
        self.assertEqual(cc.changed_lines(DIFF), {"tools/x.py": {4, 5, 12}, "tools/new.py": {1, 2, 3}})

    def test_tests_vendor_and_other_files_are_left_out(self) -> None:
        self.assertTrue(cc.wanted("factory/ci/shards.py"))
        for path in ("factory/ci/tests/helper.py", "docs/x/test_y.py", "external/a/b.py", "tools/x.sh"):
            self.assertFalse(cc.wanted(path), path)

    def test_ranges_join_runs_and_stop_at_the_cap(self) -> None:
        self.assertEqual(cc.ranges([9, 3, 4, 5, 11]), "3-5, 9, 11")
        self.assertTrue(cc.ranges(range(0, 100, 2)).endswith(", ..."))

    def test_table_counts_only_lines_that_run(self) -> None:
        files = [
            cc.FileCoverage("a.py", frozenset({1, 2, 3, 4}), frozenset({1, 2, 3}), ""),
            cc.FileCoverage("b.py", frozenset({7}), frozenset(), "no test ran it"),
            cc.FileCoverage("j.py", frozenset(), frozenset(), "not measured (NotPython)"),
        ]
        headline, text = cc.table(files)
        self.assertEqual(headline, "3 of 5 changed executable lines ran under the unit tests (60%)")
        self.assertIn("| `a.py` | 4 | 3 | 4 |", text)
        self.assertIn("| `b.py` | 1 | 0 | no test ran it |", text)
        self.assertIn("not measured (NotPython)", text)
        self.assertIn("(n/a)", cc.table([])[0])


@unittest.skipUnless(importlib.util.find_spec("coverage"), "coverage.py is installed only in CI's order job")
class Measure(unittest.TestCase):
    def test_measure_reads_a_coverage_run_of_a_scratch_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data = root / "cov"
            data.mkdir()
            rc = random_order.coverage_rc(data, root)
            (root / "mod.py").write_text("def f(x):\n    if x:\n        return 1\n    return 2\n\n\nf(1)\n")
            (root / "idle.py").write_text("def g():\n    return 3\n")
            env = {k: v for k, v in os.environ.items() if not k.startswith("COVERAGE")}
            subprocess.run(
                [sys.executable, "-m", "coverage", "run", f"--rcfile={rc}", "mod.py"], cwd=root, env=env, check=True
            )
            got = {f.path: f for f in cc.measure(data, {"mod.py": {2, 3, 4, 5}, "idle.py": {2}}, root)}
            self.assertEqual((got["mod.py"].lines, got["mod.py"].covered), ({2, 3, 4}, {2, 3}))
            self.assertEqual(got["idle.py"].note, "no test ran it")


if __name__ == "__main__":
    unittest.main()
