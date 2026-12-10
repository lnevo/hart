"""check_py_sizes.py: a file over its line limit may not be longer than at the base commit. Run against scratch git
repos with a base commit, plus the real repo."""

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
hartlib.root.use("factory/audit")
import check_py_sizes as CPS  # noqa: E402


def lines(n: int) -> str:
    return "".join(f"x{i} = {i}\n" for i in range(n))


class ScratchRepo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        env = {k: v for k, v in os.environ.items() if k != "CHECK_BASE"}
        for patch in (mock.patch.object(CPS, "ROOT", self.root), mock.patch.dict(os.environ, env, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def put(self, rel: str, n: int, track: bool = True) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(lines(n))
        if track:
            self.git("add", rel)

    def commit(self) -> str:
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")

    def base(self) -> None:
        os.environ["CHECK_BASE"] = self.commit()

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = CPS.main(list(argv))
        return rc, out.getvalue(), err.getvalue()


class Scratch(ScratchRepo):
    def test_unchanged_sizes_pass(self) -> None:
        self.put("a/big.py", 900)
        self.put("a/small.py", 100)
        self.base()
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertIn("(1 over)", out)

    def test_a_file_over_its_limit_may_not_grow(self) -> None:
        self.put("a/big.py", 900)
        self.base()
        self.put("a/big.py", 901)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("a/big.py: grew from 900 to 901 lines", out)

    def test_only_the_file_that_grew_is_named_and_untouched_debt_passes(self) -> None:
        self.put("a/big.py", 900)
        self.put("a/old.sh", 600)
        self.put("a/small.py", 100)
        self.base()
        self.put("a/small.py", 120)
        self.assertEqual(self.run_main()[0], 0)
        self.put("a/big.py", 901)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("1 problem(s)", out)
        self.assertNotIn("a/old.sh", out)

    def test_a_file_over_its_limit_may_shrink(self) -> None:
        self.put("a/big.py", 900)
        self.base()
        self.put("a/big.py", 850)
        self.assertEqual(self.run_main()[0], 0)

    def test_shrink_then_grow_fails(self) -> None:
        self.put("a/big.py", 1000)
        self.commit()
        self.put("a/big.py", 900)
        self.base()
        self.put("a/big.py", 950)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("grew from 900 to 950", out)

    def test_a_file_crossing_the_limit_fails(self) -> None:
        self.put("a/big.py", 800)
        self.base()
        self.assertEqual(self.run_main()[0], 0)
        self.put("a/big.py", 801)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("a/big.py: 801 lines, over its 800-line limit: split it", out)

    def test_a_new_file_over_its_limit_fails(self) -> None:
        self.base()
        self.put("a/new.py", 900)
        self.assertEqual(self.run_main()[0], 1)

    def test_a_split_part_over_its_limit_fails_while_the_rest_shrinks(self) -> None:
        self.put("a/big.py", 1800)
        self.base()
        self.put("a/big.py", 900)
        self.put("a/part.py", 900)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("a/part.py: 900 lines, over its 800-line limit: split it", out)
        self.assertNotIn("a/big.py", out)

    def test_a_renamed_file_is_measured_against_its_source(self) -> None:
        self.put("a/big.py", 1000)
        self.base()
        (self.root / "b").mkdir()
        self.git("mv", "a/big.py", "b/moved.py")
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 0, out)
        self.put("b/moved.py", 1001)
        self.assertEqual(self.run_main()[0], 1)

    def test_no_base_stops_with_exit_2(self) -> None:
        self.put("a/big.py", 900)
        self.commit()
        rc, _, err = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("no base commit", err)

    def test_the_merge_base_with_origin_main_is_the_base_without_check_base(self) -> None:
        self.put("a/big.py", 900)
        self.git("update-ref", "refs/remotes/origin/main", self.commit())
        self.put("a/big.py", 901)
        self.commit()
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("grew from 900 to 901", out)

    def test_a_check_base_that_is_no_commit_stops(self) -> None:
        self.commit()
        os.environ["CHECK_BASE"] = "nope"
        rc, _, err = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("CHECK_BASE=nope is not a commit", err)

    def test_a_new_untracked_file_is_measured_but_an_ignored_one_is_not(self) -> None:
        self.base()
        self.put("a/new.py", 900, track=False)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("a/new.py: 900 lines", out)
        (self.root / ".gitignore").write_text("a/new.py\n")
        self.assertEqual(self.run_main()[0], 0)

    def test_lines_are_counted_as_wc_l_does(self) -> None:
        p = self.root / "t.py"
        p.write_text("a\fb\n c\n")
        self.assertEqual(CPS.count_lines(p), 2)
        p.write_text("a\nb")
        self.assertEqual(CPS.count_lines(p), 2)
        p.write_text("")
        self.assertEqual(CPS.count_lines(p), 0)

    def test_excluded_folders_and_other_suffixes_are_not_measured(self) -> None:
        self.base()
        for rel in (
            "archive/old.js",
            "external/x/y.sh",
            "reference/r.js",
            "tools/cats/src-repo/c.sh",
            "jmri/layouts/hart/parked/p.js",
            "www/a.mjs",
            "www/a.json",
            "tools/a.bash",
            "www/node_modules/pkg/index.js",
            "node_modules/x/y.sh",
            "www/remote/vendor/qrcode.js",
            "vendor/lib.py",
            "a/notes.txt",
        ):
            self.put(rel, 2000)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("WARNING", out)

    def test_vendor_is_left_out_only_as_a_folder(self) -> None:
        self.assertFalse(CPS.in_scope("www/remote/vendor/qrcode.js"))
        self.assertTrue(CPS.in_scope("tools/vendor.py"))
        self.assertTrue(CPS.in_scope("tools/vendored/x.py"))

    def test_each_kind_has_its_limit_and_its_globs(self) -> None:
        self.assertEqual(CPS.LIMITS, {".py": 800, ".js": 800, ".sh": 500})
        self.assertEqual(CPS.SCAN_GLOBS, ("**/*.py", "**/*.js", "**/*.sh"))

    def test_a_shell_file_over_500_may_not_grow(self) -> None:
        self.put("tools/a.sh", 600)
        self.base()
        self.put("tools/a.sh", 601)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("over its 500-line limit", out)

    def test_git_that_fails_is_a_message_not_a_traceback(self) -> None:
        self.base()
        with mock.patch.object(CPS.subprocess, "run", side_effect=OSError("no git")):
            rc, _, err = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("could not run", err)


class FormattedBase(ScratchRepo):
    def setUp(self) -> None:
        super().setUp()
        try:
            ruff = CPS.check_ruff.find_ruff(CPS.check_ruff.pinned_version(ROOT), CPS.check_ruff.candidates(ROOT))
        except CPS.check_ruff.RuffSetupError as err:
            self.skipTest(str(err))
        patch = mock.patch.object(CPS.check_ruff, "candidates", lambda root: [ruff])
        patch.start()
        self.addCleanup(patch.stop)
        for rel in ("ruff.toml", "mypy.ini", "requirements.txt"):
            (self.root / rel).write_text((ROOT / rel).read_text(encoding="utf-8"), encoding="utf-8")
            self.git("add", rel)
        self.base_text = lines(850) + "y = [1, 2,]\n"

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")
        self.git("add", rel)

    def test_a_cpython_file_may_grow_to_its_formatted_base(self) -> None:
        self.write("a/big.py", self.base_text)
        self.base()
        formatted = lines(850) + "y = [\n    1,\n    2,\n]\n"
        self.write("a/big.py", formatted)
        rc, out, err = self.run_main()
        self.assertEqual(rc, 0, out + err)
        self.write("a/big.py", formatted + "z = 1\n")
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("a/big.py: grew from 854 to 855 lines", out)

    def test_a_jython_file_is_measured_as_it_is(self) -> None:
        self.write("a/jy.py", "import jmri\n" + self.base_text)
        self.base()
        self.write("a/jy.py", "import jmri\n" + lines(850) + "y = [\n    1,\n    2,\n]\n")
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("a/jy.py: grew from 852 to 855 lines", out)


class Warnings(ScratchRepo):
    def test_the_warning_lines_are_at_90_percent(self) -> None:
        self.assertEqual(
            {s: CPS.warn_at(limit) for s, limit in CPS.LIMITS.items()}, {".py": 720, ".js": 720, ".sh": 450}
        )

    def test_a_file_near_its_limit_warns_and_passes(self) -> None:
        for rel, n in (
            ("a/near.py", 720),
            ("a/under.py", 719),
            ("www/near.js", 800),
            ("tools/near.sh", 450),
            ("tools/under.sh", 449),
        ):
            self.put(rel, n)
        self.base()
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 0, out)
        warned = [line for line in out.splitlines() if "WARNING" in line]
        self.assertEqual(
            warned,
            [
                "check_py_sizes: WARNING: a/near.py: 720 lines, at 90 percent of its 800-line limit; over 800 it fails: "
                "split it first",
                "check_py_sizes: WARNING: tools/near.sh: 450 lines, at 90 percent of its 500-line limit; over 500 it "
                "fails: split it first",
                "check_py_sizes: WARNING: www/near.js: 800 lines, at 100 percent of its 800-line limit; over 800 it "
                "fails: split it first",
            ],
        )

    def test_a_file_over_its_limit_is_a_problem_not_a_warning(self) -> None:
        self.put("a/near.py", 750)
        self.base()
        self.put("a/big.py", 900)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("WARNING: a/near.py: 750 lines, at 93 percent", out)
        self.assertNotIn("WARNING: a/big.py", out)


if __name__ == "__main__":
    unittest.main()
