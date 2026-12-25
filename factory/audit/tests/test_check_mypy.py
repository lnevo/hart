"""factory/audit/check_mypy.py: which files are checked, the comparison with the base commit, and mypy's answers.

Fake pythons (bash scripts) stand in for mypy so the error paths run without it; one test runs the real pinned mypy
on a scratch checkout where it is installed.
"""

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
import check_mypy as cm  # noqa: E402

FAKE = """#!/usr/bin/env bash
if [[ "$3" == --version ]]; then echo "${FAKE_VERSION:-mypy 9.9.9 (compiled: no)}"; exit "${FAKE_VERSION_RC:-0}"; fi
printf '%b' "${FAKE_OUT:-}"
exit "${FAKE_RC:-0}"
"""

MYPY_INI = """[mypy]
mypy_path = src
exclude = (?x)(^skip/ | ^jy/dual\\.py$)

[mypy-pkg.*]
disallow_untyped_defs = True

[mypy-pkg.tests.*]
disallow_untyped_defs = False

[mypy-tools.*]
disallow_untyped_defs = True
warn_return_any = True

[mypy-loose.*]
warn_return_any = True
"""

RUFF = """extend-exclude = ["vendor", "old/one.py"]
[lint.per-file-ignores]
"jy/inside.py" = ["F821"]
"tools/x.py" = ["F401"]
"""


class Scratch(unittest.TestCase):
    """A scratch git checkout with a pin, mypy.ini, ruff.toml and files of each kind."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.write("requirements.txt", "ruff==1\nmypy==9.9.9  # the pin\n")
        self.write("mypy.ini", MYPY_INI)
        self.write("ruff.toml", RUFF)
        for rel in (
            "a.py",
            "tools/x.py",
            "other/a.py",
            "vendor/v.py",
            "old/one.py",
            "old/two.py",
            "skip/s.py",
            "jy/dual.py",
            "jy/inside.py",
            "src/pkg/m.py",
            "src/pkg/tests/t.py",
        ):
            self.write(rel, "x = 1\n")
        self.write("jy/imports.py", "import os\nfrom java.lang import Thread\n")
        self.write("untracked.py", "x = 1\n")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "--", *[p for p in self.tracked()]], check=True)
        self.python = self.root / "fakepython"
        self.python.write_text(FAKE, encoding="utf-8")
        self.python.chmod(0o755)

    def tracked(self) -> list[str]:
        return [
            str(p.relative_to(self.root))
            for p in self.root.rglob("*")
            if p.is_file() and p.name != "untracked.py" and ".git" not in p.parts
        ]

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def env(self, **kw: str) -> contextlib.AbstractContextManager[object]:
        return mock.patch.dict(os.environ, {f"FAKE_{k.upper()}": v for k, v in kw.items()})


class Files(Scratch):
    def test_excludes_ruff_lists_jython_and_mypy_exclude(self) -> None:
        self.assertEqual(
            sorted(cm.checked_files(self.root)),
            ["a.py", "old/two.py", "other/a.py", "src/pkg/m.py", "src/pkg/tests/t.py", "tools/x.py"],
        )

    def test_under_matches_whole_segments(self) -> None:
        self.assertTrue(cm.under("vendor/v.py", ["vendor"]))
        self.assertTrue(cm.under("old/one.py", ["old/one.py"]))
        self.assertFalse(cm.under("vendored/v.py", ["vendor"]))

    def test_is_jython(self) -> None:
        self.assertTrue(cm.is_jython("x = 1\n  import jmri\n"))
        self.assertTrue(cm.is_jython("from javax.swing import JFrame\n"))
        self.assertFalse(cm.is_jython("import javascript_tools\n# import jmri in a comment\n"))

    def test_bad_ruff_toml(self) -> None:
        self.write("ruff.toml", "extend-exclude = [\n")
        with self.assertRaisesRegex(cm.MypySetupError, "cannot read .*ruff.toml"):
            cm.checked_files(self.root)
        self.write("ruff.toml", 'extend-exclude = "vendor"\n')
        with self.assertRaisesRegex(cm.MypySetupError, "must be a list"):
            cm.checked_files(self.root)

    def test_bad_mypy_ini(self) -> None:
        self.write("mypy.ini", "[other]\n")
        with self.assertRaisesRegex(cm.MypySetupError, r"no \[mypy\] section"):
            cm.checked_files(self.root)
        self.write("mypy.ini", "[mypy]\nexclude = (\n")
        with self.assertRaisesRegex(cm.MypySetupError, "not a regular expression"):
            cm.checked_files(self.root)
        (self.root / "mypy.ini").unlink()
        with self.assertRaisesRegex(cm.MypySetupError, "cannot read"):
            cm.checked_files(self.root)

    def test_no_git(self) -> None:
        with tempfile.TemporaryDirectory() as bare:
            Path(bare, "mypy.ini").write_text(MYPY_INI, encoding="utf-8")
            Path(bare, "ruff.toml").write_text(RUFF, encoding="utf-8")
            with self.assertRaises(cm.files.GitError):
                cm.checked_files(Path(bare))

    def test_batches_never_share_a_name(self) -> None:
        got = cm.batches(["a/x.py", "b/x.py", "a/y.py", "c/x.py", "b/y.py"])
        self.assertEqual(got, [["a/x.py", "a/y.py"], ["b/x.py", "b/y.py"], ["c/x.py"]])
        self.assertEqual(cm.batches([]), [])


class Strict(Scratch):
    def test_scope_from_package_sections(self) -> None:
        scope = cm.strict_scope(self.root)
        self.assertEqual(scope, cm.StrictScope(("src/pkg", "tools"), ("src/pkg/tests",)))
        self.assertTrue(scope.holds("src/pkg/m.py"))
        self.assertTrue(scope.holds("tools/deep/y.py"))
        self.assertFalse(scope.holds("src/pkg/tests/t.py"))
        self.assertFalse(scope.holds("src/pkgx/m.py"))
        self.assertFalse(scope.holds("a.py"))

    def test_package_found_under_mypy_path_before_root(self) -> None:
        self.write("pkg/other.py", "x = 1\n")
        self.assertEqual(cm.package_folder(self.root, "pkg", ["src"]), "src/pkg")
        self.assertEqual(cm.package_folder(self.root, "pkg", []), "pkg")

    def test_section_with_no_folder(self) -> None:
        self.write("mypy.ini", "[mypy]\n[mypy-gone.*]\ndisallow_untyped_defs = True\n")
        with self.assertRaisesRegex(cm.MypySetupError, r"\[mypy-gone\.\*\] names no folder"):
            cm.strict_scope(self.root)

    def test_strict_option_on_one_module_or_not_a_boolean(self) -> None:
        self.write("mypy.ini", "[mypy]\n[mypy-tools.x]\ndisallow_untyped_defs = True\n")
        with self.assertRaisesRegex(cm.MypySetupError, "set it on a whole package"):
            cm.strict_scope(self.root)
        self.write("mypy.ini", "[mypy]\n[mypy-tools.*]\ndisallow_untyped_defs = maybe\n")
        with self.assertRaisesRegex(cm.MypySetupError, "disallow_untyped_defs"):
            cm.strict_scope(self.root)

    def test_repo_scope(self) -> None:
        scope = cm.strict_scope(ROOT)
        for path in ("tools/hartlib/src/hartlib/layout/paths.py", "factory/audit/check_mypy.py"):
            self.assertTrue(scope.holds(path), path)
        for path in (
            "tools/hosts/tests/test_paths.py",
            "factory/audit/tests/test_check_mypy.py",
            "jmri/build/schematic/build.py",
        ):
            self.assertFalse(scope.holds(path), path)


class Pin(Scratch):
    def test_pin_found_once(self) -> None:
        self.assertEqual(cm.pinned_version(self.root), "9.9.9")

    def test_pin_missing_or_twice(self) -> None:
        self.write("requirements.txt", "ruff==1\n# mypy==1.0 in a comment\n")
        with self.assertRaisesRegex(cm.MypySetupError, "0 times"):
            cm.pinned_version(self.root)
        self.write("requirements.txt", "mypy==1\nmypy==2\n")
        with self.assertRaisesRegex(cm.MypySetupError, "2 times"):
            cm.pinned_version(self.root)
        (self.root / "requirements.txt").unlink()
        with self.assertRaisesRegex(cm.MypySetupError, "cannot read"):
            cm.pinned_version(self.root)

    def test_find_takes_the_pinned_one(self) -> None:
        with self.env(version="mypy 9.9.9 (compiled: yes)"):
            self.assertEqual(cm.find_mypy("9.9.9", [self.root / "nothing", self.python]), self.python)

    def test_find_refuses_other_version_or_none(self) -> None:
        with self.env(version="mypy 1.0.0"), self.assertRaisesRegex(cm.MypySetupError, "has mypy 1.0.0"):
            cm.find_mypy("9.9.9", [self.python])
        with (
            self.env(version="No module named mypy", version_rc="1"),
            self.assertRaisesRegex(cm.MypySetupError, "has no mypy"),
        ):
            cm.find_mypy("9.9.9", [self.python])
        with self.assertRaisesRegex(cm.MypySetupError, "no python at"):
            cm.find_mypy("9.9.9", [self.root / "nothing"])


class Runs(Scratch):
    def test_counts_errors_not_notes(self) -> None:
        out = "a.py:3: error: bad  [x]\na.py:4:2: error: bad  [y]\na.py:4: note: see\ntools/x.py:1: error: bad  [z]\n"
        with self.env(out=out, rc="1"):
            self.assertEqual(cm.run_batch(self.python, self.root, ["a.py"]), {"a.py": 2, "tools/x.py": 1})

    def test_clean_run(self) -> None:
        with self.env(rc="0"):
            self.assertEqual(cm.run_batch(self.python, self.root, ["a.py"]), {})

    def test_crash_and_unreadable_output(self) -> None:
        with self.env(out="Traceback", rc="2"), self.assertRaisesRegex(cm.MypyError, "exit 2"):
            cm.run_batch(self.python, self.root, ["a.py"])
        with self.env(out="something odd", rc="1"), self.assertRaisesRegex(cm.MypyError, "no error this check"):
            cm.run_batch(self.python, self.root, ["a.py"])

    def test_cannot_start(self) -> None:
        with self.assertRaisesRegex(cm.MypyError, "could not run"):
            cm.run_batch(self.root / "nothing", self.root, ["a.py"])


class Compare(Scratch):
    def test_compare(self) -> None:
        now = {"a.py": 3, "b.py": 1, "new.py": 2, "src/pkg/x.py": 1, "src/pkg/tests/t.py": 1}
        base = {"a.py": 2, "b.py": 4, "gone.py": 5, "src/pkg/tests/t.py": 1}
        v = cm.compare(now, base, cm.strict_scope(self.root))
        self.assertEqual(v.strict, {"src/pkg/x.py": 1})
        self.assertEqual(v.rose, {})
        self.assertFalse(v.ok)
        v = cm.compare({"a.py": 3, "new.py": 2}, {"a.py": 2, "b.py": 1}, cm.strict_scope(self.root))
        self.assertEqual(v.rose, {"a.py": (2, 3), "new.py": (0, 2)})

    def test_a_count_moved_between_files_passes(self) -> None:
        self.assertTrue(cm.compare({"a.py": 1, "b.py": 4}, {"a.py": 4, "b.py": 1}, cm.strict_scope(self.root)).ok)

    def test_a_strict_file_at_the_base_does_not_count_in_the_total(self) -> None:
        v = cm.compare({"a.py": 1}, {"src/pkg/x.py": 3}, cm.strict_scope(self.root))
        self.assertEqual(v.rose, {"a.py": (0, 1)})


class Base(Scratch):
    def commit(self) -> str:
        git = ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "commit", "-q", "-m", "c"], check=True, capture_output=True)
        return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    def test_extract_takes_the_base_files_and_this_checkouts_config(self) -> None:
        base = self.commit()
        self.write("a.py", "changed = 1\n")
        self.write("mypy.ini", MYPY_INI + "\n[mypy-new.*]\nwarn_return_any = True\n")
        tree = Path(self.enterContext(tempfile.TemporaryDirectory()))
        names = cm.extract(self.root, base, tree)
        self.assertIn("a.py", names)
        self.assertNotIn("untracked.py", names)
        self.assertEqual((tree / "a.py").read_text(encoding="utf-8"), "x = 1\n")
        self.assertIn("[mypy-new.*]", (tree / "mypy.ini").read_text(encoding="utf-8"))
        self.assertEqual(cm.checked_files(tree, names), cm.checked_files(self.root))

    def test_no_python_change_reuses_the_head_counts(self) -> None:
        base = self.commit()
        with mock.patch.object(cm, "run", side_effect=AssertionError("ran")):
            self.assertEqual(cm.base_counts(self.root, base, self.python, {"a.py": 2}), {"a.py": 2})

    def test_a_python_change_runs_mypy_on_the_base_tree(self) -> None:
        base = self.commit()
        self.write("a.py", "changed = 1\n")
        with (
            mock.patch.dict(os.environ, {"HART_CACHE_DIR": str(self.root / ".cache")}),
            self.env(out="a.py:1: error: one\\nother/a.py:2: error: two\\n", rc="1"),
        ):
            self.assertEqual(cm.base_counts(self.root, base, self.python, {}), {"a.py": 1, "other/a.py": 1})

    def test_a_bad_base_is_a_base_error(self) -> None:
        self.commit()
        tree = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with self.assertRaises(cm.ratchet_base.BaseError):
            cm.extract(self.root, "0" * 40, tree)


class Main(Scratch):
    def main(self, now: dict[str, int] | Exception, *argv: str, base: dict[str, int] | None = None) -> tuple[int, str]:
        out = io.StringIO()
        with (
            mock.patch.object(cm, "ROOT", self.root),
            mock.patch.object(cm.ratchet_base, "resolve", return_value="b" * 40),
            mock.patch.object(cm, "find_mypy", return_value=self.python),
            mock.patch.object(cm, "run", side_effect=[now]),
            mock.patch.object(cm, "base_counts", return_value=base or {}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            rc = cm.main(list(argv))
        return rc, out.getvalue()

    def test_pass_at_the_base(self) -> None:
        rc, out = self.main({"a.py": 2}, base={"a.py": 2})
        self.assertEqual(rc, 0)
        self.assertIn("no file's count rose with the total", out)

    def test_a_fall_passes(self) -> None:
        self.assertEqual(self.main({"a.py": 1}, base={"a.py": 2, "gone.py": 1})[0], 0)

    def test_a_fall_beside_a_bigger_rise_is_a_notice_and_passes(self) -> None:
        # why: owner 12-20 Q5, ratchets are notices; check.sh turns the NOTICE line into a CI warning
        rc, out = self.main({"a.py": 1, "b.py": 3}, base={"a.py": 2, "b.py": 1})
        self.assertEqual(rc, 0)
        self.assertIn("NOTICE: mypy rose: b.py: 1 -> 3", out)

    def test_a_new_file_with_errors_is_a_notice_and_passes(self) -> None:
        rc, out = self.main({"a.py": 1, "new.py": 1}, base={"a.py": 1})
        self.assertEqual(rc, 0)
        self.assertIn("NOTICE: mypy rose: new.py: 0 -> 1", out)

    def test_a_strict_error_beside_a_rise_still_fails(self) -> None:
        rc, out = self.main({"src/pkg/x.py": 1, "b.py": 2}, base={"b.py": 1})
        self.assertEqual(rc, 1)
        self.assertIn("NOTICE: mypy rose: b.py: 1 -> 2", out)

    def test_strict_folder_error_fails(self) -> None:
        rc, out = self.main({"src/pkg/x.py": 1}, base={"src/pkg/x.py": 1})
        self.assertEqual(rc, 1, "an error at the base does not excuse a strict file")
        self.assertIn("strict: src/pkg/x.py: 1 error(s)", out)

    def test_bad_strict_section_is_exit_2(self) -> None:
        self.write("mypy.ini", "[mypy]\n[mypy-gone.*]\ndisallow_untyped_defs = True\n")
        rc, out = self.main({})
        self.assertEqual(rc, 2)
        self.assertIn("names no folder", out)

    def test_setup_error_is_exit_2(self) -> None:
        rc, out = self.main(cm.MypySetupError("mypy 9.9.9 (requirements.txt) not found"))
        self.assertEqual(rc, 2)
        self.assertIn("check_mypy:", out)

    def test_no_base_is_exit_2(self) -> None:
        out = io.StringIO()
        with (
            mock.patch.object(cm, "ROOT", self.root),
            mock.patch.dict(os.environ, {"CHECK_BASE": ""}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            rc = cm.main([])
        self.assertEqual(rc, 2)
        self.assertIn("no base commit", out.getvalue())

    def test_list(self) -> None:
        rc, out = self.main({}, "--list")
        self.assertEqual(rc, 0)
        self.assertIn("other/a.py", out.splitlines())


class RealMypy(Scratch):
    def test_real_mypy_counts_a_type_error(self) -> None:
        try:
            python = cm.find_mypy(cm.pinned_version(ROOT), cm.interpreters(ROOT))
        except cm.MypySetupError as err:
            self.skipTest(str(err))
        self.write("mypy.ini", "[mypy]\n")
        self.write("bad.py", "x: int = 'one'\n")
        with mock.patch.dict(os.environ, {"HART_CACHE_DIR": str(self.root / ".cache")}):
            self.assertEqual(cm.run_batch(python, self.root, ["bad.py", "a.py"]), {"bad.py": 1})


if __name__ == "__main__":
    unittest.main()
