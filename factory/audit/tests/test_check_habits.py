"""check_habits counts each habit per file, and a count may not grow against the base commit."""

from __future__ import annotations

import ast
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
import check_habits as H  # noqa: E402
import tests_held  # noqa: E402


def counts(text: str, rel: str = "tools/x.py", imported: bool = True) -> dict[str, int]:
    return H.count_file(rel, text, imported)


class HabitCounts(unittest.TestCase):
    def test_lost_cause_only_when_the_error_text_is_kept(self) -> None:
        text = (
            "try:\n    f()\nexcept OSError as err:\n    raise ValueError(str(err)) from None\n"
            "try:\n    f()\nexcept OSError as e:\n    raise ValueError(f'bad {e.strerror}') from None\n"
            "try:\n    f()\nexcept KeyError:\n    raise ValueError('no key') from None\n"
            "try:\n    f()\nexcept OSError as err:\n    raise ValueError(str(err)) from err\n"
        )
        self.assertEqual(counts(text), {"lost-cause": 2})

    def test_dated_note_in_comments_and_docstrings_only(self) -> None:
        note = "(owner, " + "2026-11-25)"  # split, so this file holds no note of its own
        text = f'"""Kept {note}."""\nX = 1  # {note.title()}\nY = "{note}" + ""\n'
        self.assertEqual(counts(text)["dated-note"], 3)  # a plain string is a string token too
        self.assertEqual(counts("X = 1  # owner said so\n"), {})

    def test_a_raise_in_nested_handlers_counts_once(self) -> None:
        text = (
            "try:\n    f()\nexcept OSError as err:\n    try:\n        g()\n    except KeyError as key:\n"
            "        raise ValueError(f'{err} {key}') from None\n"
        )
        self.assertEqual(counts(text), {"lost-cause": 1})

    def test_dated_note_without_brackets_or_with_more_text(self) -> None:
        year = "2026"  # split, so this file holds no note of its own
        text = f"# kept, owner {year}-12-01\n# (owner, {year}-12-01: the reason)\n# owner said so in {year}\n"
        self.assertEqual(counts(text), {"dated-note": 2})

    def test_exit_outside_main_counts_only_in_imported_files(self) -> None:
        text = (
            "import sys\nif not sys.argv:\n    sys.exit(1)\n"
            "def helper():\n    raise SystemExit('no')\n"
            "def main():\n    sys.exit(2)\n"
            "if __name__ == '__main__':\n    raise SystemExit(main())\n"
        )
        self.assertEqual(counts(text), {"import-exit": 2})
        self.assertEqual(counts(text, imported=False), {})

    def test_hartlib_bootstrap_line_is_not_an_exit(self) -> None:
        text = f"import sys\n{H.STANDARD_LINE}\nx = [] or sys.exit('real')\n"
        self.assertEqual(counts(text), {"import-exit": 1})

    def test_exec_and_globals_update(self) -> None:
        self.assertEqual(
            counts("exec(open('a.py').read())\nglobals().update(vars(m))\nd.update(x)\n"), {"exec-parts": 2}
        )

    def test_python2_file_uses_line_patterns(self) -> None:
        text = "print 'x'\nexec code in ns\n# (owner, " + "2026-01-01)\n"
        self.assertEqual(counts(text), {"dated-note": 1, "exec-parts": 1})

    def test_imported_stems_from_imports_and_file_names(self) -> None:
        stems = H.imported_stems({"a.py": "import os, json as j\nfrom pkg.mod import x\nload('tools/b.py')\n"})
        self.assertTrue({"os", "json", "mod", "b"} <= stems)

    def test_imported_stems_take_the_names_a_from_import_brings(self) -> None:
        text = "from hartlib import level_masts, paths as p\nfrom pkg import (\n    one,  # why: x\n    two as t,\n)\n"
        stems = H.imported_stems({"t.py": text + "from x import *\n"})
        self.assertTrue({"hartlib", "level_masts", "paths", "pkg", "one", "two", "x"} <= stems)
        self.assertFalse({"p", "t", "as", "why", "*"} & stems)


class RootClimbsAndPathEdits(unittest.TestCase):
    def test_climbs_from_file_count_and_other_paths_do_not(self) -> None:
        text = (
            "from pathlib import Path\nHERE = Path(__file__).resolve()\nROOT = HERE.parents[2]\n"
            "A = Path(__file__).resolve().parents[3]\nB = HERE.parents[0]\nC = Path('x/y/z').parents[1]\n"
            "D = Path(__file__).parent.parent.parent\nE = HERE.parent\n"
            "def f(p):\n    return p.parent.parent\n"
        )
        self.assertEqual(counts(text), {"root-climb": 3})

    def test_each_sys_path_edit_counts_but_the_standard_line(self) -> None:
        text = (
            "import sys\nsys.path.insert(0, 'a')\nsys.path.append('b')\nsys.path.extend(['c'])\n"
            "sys.path[:0] = ['d']\nsys.path += ['e']\nsys.path = ['f']\n"
            f"{H.STANDARD_LINE}\n"
        )
        self.assertEqual(counts(text, imported=False), {"path-edit": 6})

    def test_only_the_exact_standard_line_is_free(self) -> None:
        near = (
            "sys.path[:0] = [str(ROOT / 'tools/hartlib/src')]\n"
            "sys.path[:0] = [str(p / 'tools/hartlib/src') for p in Path(__file__).parents][:1] or sys.exit('no')\n"
            + H.STANDARD_LINE.replace("[:1]", "")
            + "\n"
        )
        self.assertEqual(counts(near, imported=False), {"path-edit": 3})

    def test_a_climb_inside_a_function_counts(self) -> None:
        text = (
            "def main():\n    here = Path(__file__).resolve()\n    root = here.parents[2]\n"
            "    up = here.parent.parent\n    return root, up\n"
        )
        self.assertEqual(counts(text), {"root-climb": 2})

    def test_jython_files_count_neither(self) -> None:
        text = "import jmri\nimport sys\nsys.path.append('a')\nR = Path(__file__).parents[2]\n"
        self.assertEqual(counts(text), {})
        self.assertEqual(counts("from java.lang import X\nsys.path.append('a')\n"), {})
        nested = "import sys\ntry:\n    import jmri\nexcept ImportError:\n    pass\nsys.path.append('a')\n"
        self.assertEqual(counts(nested, rel="jmri/layouts/hart/scripts/x.py"), {})
        self.assertEqual(counts(nested, rel="tools/x.py"), {"path-edit": 1})
        self.assertEqual(counts(nested, rel="jmri/layouts/hart/scripts/tests/test_x.py"), {"path-edit": 1})
        late = "import sys\nsys.path.append('a')\ndef f():\n    from java.lang import X\n"
        self.assertEqual(counts(late, rel="tools/x.py"), {"path-edit": 1})

    def test_the_root_helper_may_edit_the_path(self) -> None:
        text = "import sys\nsys.path[:] = ['a']\nR = Path(__file__).parents[2]\n"
        self.assertEqual(counts(text, rel=H.PATH_HELPER), {"root-climb": 1})
        self.assertEqual(counts(text), {"root-climb": 1, "path-edit": 1})


class SourceAsserts(unittest.TestCase):
    def test_calibration_file(self) -> None:
        # the flagged calibration file (cats/scripts/tests/test_signal_coordinator.py) became behaviour tests on main;
        # the synthetic cases below cover the flagged side
        clean = ROOT / "factory/audit/tests/test_ci_shards.py"
        self.assertEqual(H.source_asserts(ast.parse(clean.read_text(encoding="utf-8"))), 0)

    def test_mostly_text_checks_flags_each_one(self) -> None:
        text = (
            "SRC = ROOT / 'a.py'\n"
            "def test_a(self):\n    src = SRC.read_text()\n    self.assertIn('def f', src)\n"
            "    self.assertNotIn('x', src)\n    assert 'y' in src\n    self.assertEqual(f(), 1)\n"
        )
        self.assertEqual(counts(text, rel="tests/test_a.py"), {"source-asserts": 3})

    def test_mostly_behaviour_is_not_flagged(self) -> None:
        text = (
            "def test_a(self):\n    src = open('a.py').read()\n    self.assertIn('def f', src)\n"
            "    self.assertEqual(f(), 1)\n    self.assertEqual(g(), 2)\n"
        )
        self.assertEqual(counts(text, rel="tests/test_a.py"), {})


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True
    )


class CommentGrowth(unittest.TestCase):
    def test_directive_lines_shebang_and_coding_are_exempt(self) -> None:
        new = (
            "#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\nimport os  # noqa: F401\nx = 1  # type: int\n"
            "# pragma: no cover\n# pylint: disable=x\n# fmt: off\n# ruff: noqa\n# mypy: strict\n"
        )
        self.assertEqual(H.comment_growth("", new), [])

    def test_a_why_comment_is_free_and_narration_still_counts(self) -> None:
        new = "# why: car_repo first, it sets HART_CAR_CARDS_ROOT\nimport car_repo\nx = 1  #why: units are mm\n"
        self.assertEqual(H.comment_growth("", new), [])
        for narration in ("# loop over the rows\n", "# why\n", "# why:\n", "# the why: rows\n", "# Why it fails\n"):
            with self.subTest(narration):
                self.assertEqual(H.comment_growth("", narration), ["comments 0 -> 1, new at line(s) 1"])

    def test_hash_inside_strings_is_not_a_comment(self) -> None:
        self.assertEqual(H.comment_growth("", 'x = "# not"\ny = f"{x} # no"\nz = """\n# none\n"""\n'), [])

    def test_a_removed_or_shortened_comment_passes(self) -> None:
        self.assertEqual(H.comment_growth("# a\n# b\nx = 1  # c\n", "# a\nx = 1\n"), [])
        self.assertEqual(H.comment_growth('def f():\n    """One.\n\n    Two."""\n', 'def f():\n    """One."""\n'), [])

    def test_an_added_inline_comment_fails_and_names_its_line(self) -> None:
        self.assertEqual(H.comment_growth("# a\nx = 1\n", "# a\nx = 1  # why\n"), ["comments 1 -> 2, new at line(s) 2"])

    def test_a_moved_file_is_held_to_its_old_path_comments_and_docstrings(self) -> None:
        old = 'def f():\n    """One.\n\n    Two."""\n# a\n# b\n# c\nx = 1\n'
        root, both, moved = Path("."), ["new.py", "old.py"], {"new.py": "old.py"}
        self.assertEqual(H.comment_rises(root, both, {"new.py": old}, {"old.py": old}, moved), [])
        unmapped = H.comment_rises(root, ["new.py"], {"new.py": old}, {"old.py": old})
        self.assertIn("new.py: comments 0 -> 3, new at line(s) 5, 6, 7", unmapped)
        grown = H.comment_rises(root, both, {"new.py": old + "# d\n"}, {"old.py": old}, moved)
        self.assertEqual(grown, ["new.py: comments 3 -> 4, new at line(s) 9"])
        longer = old.replace("    Two.", "    Two.\n    Three.")
        self.assertEqual(
            H.comment_rises(root, both, {"new.py": longer}, {"old.py": old}, moved),
            ["new.py: docstring of <module>.f 3 -> 4 line(s)"],
        )

    def test_a_reworded_comment_is_not_a_rise(self) -> None:
        self.assertEqual(H.comment_growth("x = 1  # old\n", "x = 1  # new words\n"), [])

    def test_docstring_growth_fails_per_name(self) -> None:
        old = 'class C:\n    def f(self):\n        """One."""\n'
        new = 'class C:\n    def f(self):\n        """One.\n\n        Three."""\n\n\ndef g():\n    """New."""\n'
        self.assertEqual(
            H.comment_growth(old, new),
            ["docstring of <module>.C.f 1 -> 3 line(s)", "docstring of <module>.g 0 -> 1 line(s)"],
        )

    def test_a_new_module_may_point_to_its_ruling_page_in_one_line(self) -> None:
        page = "docs/pipeline-map/checks-and-remote.md"
        fix = f"docstring of <module> 0 -> 1 line(s): {H.MODULE_FIX}"
        self.assertEqual(H.comment_growth("", f'"""Rules: {page}."""\n', ROOT), [])
        self.assertEqual(H.comment_growth("x = 1\n", f'"""See {page}."""\nx = 1\n', ROOT), [])
        self.assertEqual(H.comment_growth("", '"""Counts habits per file."""\n', ROOT), [fix])
        self.assertEqual(H.comment_growth("", '"""See docs/no-such-page.md."""\n', ROOT), [fix])
        self.assertEqual(
            H.comment_growth("", f'"""See {page}.\n\nMore."""\n', ROOT),
            [f"docstring of <module> 0 -> 3 line(s): {H.MODULE_FIX}"],
        )
        self.assertEqual(
            H.comment_growth("", f'def f():\n    """See {page}."""\n', ROOT), ["docstring of <module>.f 0 -> 1 line(s)"]
        )

    def test_a_new_file_with_a_comment_fails(self) -> None:
        self.assertEqual(H.comment_growth("", "x = 1\n# why\n"), ["comments 0 -> 1, new at line(s) 2"])

    def test_python2_text_still_counts_comments(self) -> None:
        self.assertEqual(
            H.comment_growth("print 'a'\n", "print 'a'\n# why\nx = `1`\n"), ["comments 0 -> 1, new at line(s) 2"]
        )


class Ratchet(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(os.path.realpath(self.enterContext(tempfile.TemporaryDirectory())))
        env = {k: v for k, v in os.environ.items() if k != "CHECK_BASE"}
        env["HART_CACHE_DIR"] = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, env, clear=True))
        (self.root / "tools").mkdir()
        git(self.root, "init", "-q")
        self.enterContext(mock.patch.object(tests_held, "untested", return_value=[]))

    def put(self, rel: str, text: str) -> None:
        (self.root / rel).write_text(text, encoding="utf-8")
        git(self.root, "add", rel)

    def base(self) -> None:
        git(self.root, "commit", "-q", "--allow-empty", "-m", "base")
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")

    def run_main(self) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = H.main([], root=self.root)
        return code, out.getvalue(), err.getvalue()

    def test_same_counts_pass(self) -> None:
        self.put("tools/a.py", "exec('x')\n")
        self.base()
        code, out, _ = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("exec-parts 1", out)

    def test_a_rise_fails(self) -> None:
        self.put("tools/a.py", "exec('x')\n")
        self.base()
        self.put("tools/a.py", "exec('x')\nexec('y')\n")
        self.put("tools/b.py", "globals().update({})\n")
        code, out, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("tools/a.py: exec-parts 1 -> 2", out)
        self.assertIn("tools/b.py: exec-parts 0 -> 1", out)

    def test_a_new_root_climb_fails_and_names_the_helper(self) -> None:
        self.put("tools/a.py", "x = 1\n")
        self.base()
        self.put("tools/b.py", "import sys\nR = Path(__file__).parents[1]\nsys.path.insert(0, str(R))\n")
        code, out, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("tools/b.py: root-climb 0 -> 1 (take the root from hartlib.root", out)
        self.assertIn("tools/b.py: path-edit 0 -> 1 (use the standard hartlib line and hartlib.root.use", out)

    def test_untouched_debt_passes_while_other_files_change(self) -> None:
        self.put("tools/parts.py", "exec('x')\nglobals().update({})\n")
        self.put("tools/lib.py", "import sys\nif not sys.argv:\n    sys.exit(1)\n")
        self.put("tools/user.py", "import lib\n")
        self.base()
        self.put("tools/user.py", "import lib\nimport parts\nx = 1\n")
        self.put("tools/other.py", "y = 2\n")
        code, out, _ = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("import-exit 1, exec-parts 2", out)

    def test_a_touched_file_with_debt_passes_while_its_count_stays(self) -> None:
        self.put("tools/lib.py", "import sys\nif not sys.argv:\n    sys.exit(1)\nexec('x')\n")
        self.put("tools/user.py", "import lib\n")
        self.base()
        self.put("tools/lib.py", "import sys\nX = 1\nif not sys.argv:\n    sys.exit(1)\nexec('x')\n")
        self.assertEqual(self.run_main()[0], 0)

    def test_a_touched_file_with_debt_may_not_grow(self) -> None:
        self.put("tools/lib.py", "import sys\nif not sys.argv:\n    sys.exit(1)\nexec('x')\n")
        self.put("tools/user.py", "import lib\n")
        self.base()
        self.put(
            "tools/lib.py",
            "import sys\nif not sys.argv:\n    sys.exit(1)\n    raise SystemExit(2)\nexec('x')\nexec('y')\n",
        )
        code, out, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("tools/lib.py: import-exit 1 -> 2", out)
        self.assertIn("tools/lib.py: exec-parts 1 -> 2", out)

    def test_a_new_imported_file_that_exits_fails(self) -> None:
        self.put("tools/user.py", "x = 1\n")
        self.base()
        self.put("tools/lib.py", "import sys\nsys.exit(1)\n")
        self.put("tools/user.py", "import lib\n")
        code, out, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("tools/lib.py: import-exit 0 -> 1", out)

    def test_a_count_may_not_move_between_files(self) -> None:
        self.put("tools/a.py", "exec('x')\nexec('y')\n")
        self.put("tools/b.py", "x = 1\n")
        self.base()
        self.put("tools/a.py", "x = 1\n")
        self.put("tools/b.py", "exec('x')\nexec('y')\n")
        code, out, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("tools/b.py: exec-parts 0 -> 2", out)
        self.assertNotIn("tools/a.py: exec-parts", out)

    def test_a_split_into_a_new_file_fails(self) -> None:
        self.put("tools/lib.py", "import sys\nif not sys.argv:\n    sys.exit(1)\nexec('x')\nY = 2\n")
        self.put("tools/user.py", "import lib\nimport part\n")
        self.base()
        self.put("tools/lib.py", "Y = 2\n")
        self.put("tools/part.py", "import sys\nif not sys.argv:\n    sys.exit(1)\nexec('x')\n")
        code, out, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("tools/part.py: import-exit 0 -> 1", out)
        self.assertIn("tools/part.py: exec-parts 0 -> 1", out)
        self.assertIn("each file is held to its own count", out)

    def test_habit_rises_holds_each_file_to_its_rename_source(self) -> None:
        was = {"tools/old.py": {"exec-parts": 2}, "tools/gone.py": {"import-exit": 1}}
        now = {"tools/new.py": {"exec-parts": 2}, "tools/other.py": {"import-exit": 1}}
        self.assertEqual(
            H.habit_rises(now, was, {"tools/new.py": "tools/old.py"}), ["tools/other.py: import-exit 0 -> 1"]
        )
        self.assertEqual(len(H.habit_rises(now, was)), 2)

    def test_a_fall_passes_and_a_later_rise_counts_from_the_fall(self) -> None:
        self.put("tools/a.py", "exec('x')\nexec('y')\n")
        self.base()
        self.put("tools/a.py", "exec('x')\n")
        self.assertEqual(self.run_main()[0], 0)
        self.base()
        self.put("tools/a.py", "exec('x')\nexec('y')\n")
        self.assertEqual(self.run_main()[0], 1)

    def test_a_renamed_file_keeps_its_count(self) -> None:
        self.put("tools/a.py", "exec('x')\n# why\n")
        self.base()
        git(self.root, "mv", "tools/a.py", "tools/b.py")
        code, out, _ = self.run_main()
        self.assertEqual(code, 0, out)

    def test_comments_follow_the_count_rule(self) -> None:
        self.put("tools/a.py", "x = 1  # kept\n# gone\n")
        self.put("tools/b.py", "y = 2\n")
        self.base()
        self.put("tools/a.py", "x = 1  # kept\n")
        self.put("tools/b.py", "y = 2  # why\n")
        self.assertEqual(self.run_main()[0], 0)
        self.put("tools/c.py", "# new\n")
        code, out, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("tools/b.py: comments 0 -> 1, new at line(s) 1", out)
        self.assertIn("tools/c.py: comments 0 -> 1, new at line(s) 1", out)

    def test_docstrings_follow_the_count_rule(self) -> None:
        self.put("tools/a.py", 'def f():\n    """One."""\n')
        self.base()
        self.put("tools/a.py", 'def f():\n    """One.\n\n    Two."""\n')
        code, out, _ = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("tools/a.py: docstring of <module>.f 1 -> 3 line(s)", out)

    def test_no_base_stops_with_exit_2(self) -> None:
        self.put("tools/a.py", "x = 1\n")
        git(self.root, "commit", "-q", "-m", "c")
        code, _, err = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("no base commit", err)

    def test_git_failure_is_a_habits_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(H.HabitsError) as caught:
            H.scan(Path(tmp))
        self.assertIsInstance(caught.exception.__cause__, H.GitError)


class CachedCounts(unittest.TestCase):
    TEXTS = {"tools/a.py": "import sys\nsys.path.insert(0, 'x')\n", "tools/b.py": "x = 1\n"}

    def test_a_warm_cache_gives_the_same_counts_and_a_changed_file_is_counted_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = H.scan_cache.ScanCache("habits", "rule", folder=Path(tmp))
            cold = H.count_texts(self.TEXTS, cache=first)
            first.save()
            second = H.scan_cache.ScanCache("habits", "rule", folder=Path(tmp))
            warm = H.count_texts(self.TEXTS, cache=second)
            self.assertEqual((first.loaded, second.loaded), (0, 2))
            changed = dict(self.TEXTS, **{"tools/b.py": "import sys\nsys.path.append('y')\n"})
            again = H.count_texts(changed, cache=second)
        self.assertEqual((cold, warm), (H.count_texts(self.TEXTS),) * 2)
        self.assertEqual(again, H.count_texts(changed))
        self.assertIn("tools/b.py", again)

    def test_a_changed_rule_starts_from_an_empty_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old = H.scan_cache.ScanCache("habits", "rule one", folder=Path(tmp))
            H.count_texts(self.TEXTS, cache=old)
            old.save()
            self.assertEqual(H.scan_cache.ScanCache("habits", "rule two", folder=Path(tmp)).loaded, 0)


if __name__ == "__main__":
    unittest.main()
