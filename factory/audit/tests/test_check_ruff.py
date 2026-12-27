"""factory/audit/check_ruff.py: the pinned ruff is found or refused with a reason, and ruff's answers map to exit codes.

Fake ruff binaries (bash scripts) stand in for the error paths; the real pinned ruff, where installed, checks that
ruff.toml's exclusions and Jython ignores hold on the real files.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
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
import check_ruff as cr  # noqa: E402

FAKE = """#!/usr/bin/env bash
if [[ "$1" == --version ]]; then echo "${FAKE_VERSION:-ruff 9.9.9}"; exit "${FAKE_VERSION_RC:-0}"; fi
printf '%s' "${FAKE_OUT:-}"
exit "${FAKE_RC:-0}"
"""


class Scratch(unittest.TestCase):
    """A scratch checkout: requirements.txt pinning ruff 9.9.9, a ruff.toml, one .py file and a fake ruff."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        (self.root / "requirements.txt").write_text("numpy==2.5.4\nruff==9.9.9   # the pin\n", encoding="utf-8")
        (self.root / "ruff.toml").write_text('[lint]\nselect = ["F"]\n', encoding="utf-8")
        (self.root / "a.py").write_text("x = 1\n", encoding="utf-8")
        self.ruff = self.fake("ruff")
        patcher = mock.patch.object(cr, "candidates", lambda root: [self.ruff])
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake(self, name: str) -> Path:
        path = self.root / "bin" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(FAKE, encoding="utf-8")
        path.chmod(0o755)
        return path

    def env(self, **values: str):
        return mock.patch.dict(os.environ, {f"FAKE_{k.upper()}": v for k, v in values.items()})


class PinTests(Scratch):
    def test_the_one_pin_is_read_past_its_comment(self) -> None:
        self.assertEqual(cr.pinned_version(self.root), "9.9.9")

    def test_no_pin_or_two_pins_are_refused(self) -> None:
        for text in ("numpy==1\n", "ruff==1\nruff==2\n", "# ruff==1 in a comment only\n"):
            (self.root / "requirements.txt").write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaisesRegex(cr.RuffSetupError, "pins ruff [02] times"):
                cr.pinned_version(self.root)

    def test_a_missing_requirements_file_is_refused(self) -> None:
        (self.root / "requirements.txt").unlink()
        with self.assertRaisesRegex(cr.RuffSetupError, "cannot read .*requirements.txt"):
            cr.pinned_version(self.root)


class CandidateTests(unittest.TestCase):
    def test_the_running_pythons_venv_is_searched_after_the_main_checkouts(self) -> None:
        found = cr.candidates(ROOT)
        self.assertEqual(found[1], Path(sys.executable).parent / "ruff")
        self.assertEqual(found[0].parts[-3:], (".venv", "bin", "ruff"))

    def test_the_repo_venv_from_make_venv_is_searched_before_path(self) -> None:
        with (
            mock.patch.dict(os.environ, {"HART_VENV": "/x/venv-9"}),
            mock.patch.object(cr.shutil, "which", return_value="/p/ruff"),
        ):
            found = cr.candidates(ROOT)
        self.assertEqual(found[2:], [Path("/x/venv-9/bin/ruff"), Path("/p/ruff")])

    def test_the_default_repo_venv_follows_the_python_version_file(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False) as env:
            env.pop("HART_VENV", None)
            scratch = tempfile.TemporaryDirectory()
            self.addCleanup(scratch.cleanup)
            tmp = Path(scratch.name)
            (tmp / ".python-version").write_text("3.15\n", encoding="utf-8")
            self.assertEqual(cr.hart_venv(tmp), Path.home() / ".cache" / "hart" / "venv-3.15")
            (tmp / ".python-version").write_text("3", encoding="utf-8")
            self.assertIsNone(cr.hart_venv(tmp))
            self.assertIsNone(cr.hart_venv(tmp / "none"))


class FindTests(Scratch):
    def test_the_first_place_with_the_pinned_version_wins(self) -> None:
        other = self.fake("ruff-other")
        other.write_text(FAKE.replace("${FAKE_VERSION:-ruff 9.9.9}", "ruff 1.0.0"), encoding="utf-8")
        self.assertEqual(cr.find_ruff("9.9.9", [self.root / "missing", other, self.ruff]), self.ruff)

    def test_another_version_is_refused_and_named(self) -> None:
        with (
            self.env(version="ruff 1.0.0"),
            self.assertRaisesRegex(cr.RuffSetupError, r"ruff 9\.9\.9 .*not found: .*ruff is 1\.0\.0"),
        ):
            cr.find_ruff("9.9.9", [self.ruff])

    def test_no_ruff_anywhere_says_where_it_looked_and_how_to_install(self) -> None:
        places = [self.root / ".venv/bin/ruff"]
        with self.assertRaises(cr.RuffSetupError) as got:
            cr.find_ruff("9.9.9", places)
        self.assertIn("not installed at", str(got.exception))
        self.assertIn(f"{self.root / '.venv/bin/pip'} install ruff==9.9.9", str(got.exception))

    def test_a_ruff_that_cannot_say_its_version_is_refused(self) -> None:
        with self.env(version="garbage", version_rc="1"), self.assertRaisesRegex(cr.RuffSetupError, "answered 1"):
            cr.find_ruff("9.9.9", [self.ruff])

    def test_a_broken_first_ruff_does_not_hide_a_good_one_later(self) -> None:
        broken = self.root / "bin" / "broken"
        broken.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
        broken.chmod(0o755)
        self.assertEqual(cr.find_ruff("9.9.9", [broken, self.ruff]), self.ruff)
        with self.assertRaisesRegex(cr.RuffSetupError, "broken --version answered 1"):
            cr.find_ruff("9.9.9", [broken])

    def test_pin_prints_the_requirement_for_ci_and_win_run(self) -> None:
        with mock.patch.object(cr, "ROOT", self.root), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cr.main(["--pin"]), 0)
        self.assertEqual(out.getvalue(), "ruff==9.9.9\n")
        (self.root / "requirements.txt").write_text("numpy==1\n", encoding="utf-8")
        with mock.patch.object(cr, "ROOT", self.root), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cr.main(["--pin"]), 2)
        self.assertIn("pins ruff 0 times", err.getvalue())


class RunTests(Scratch):
    def test_clean_findings_and_ruff_errors(self) -> None:
        with self.env(rc="0", out="All checks passed!\n"):
            self.assertEqual(cr.run(self.root), (0, "All checks passed!"))
        with self.env(rc="1", out="a.py:1:8: F401 [*] `os` imported but unused\nFound 1 error.\n"):
            self.assertEqual(cr.run(self.root, [str(self.root / "a.py")])[0], 1)
        with self.env(rc="2", out="error: bad config\n"), self.assertRaisesRegex(cr.RuffError, "exit 2"):
            cr.run(self.root)
        # exit 1 with nothing this check can count is not a pass
        with self.env(rc="1", out="something else\n"), self.assertRaisesRegex(cr.RuffError, "no finding"):
            cr.run(self.root)

    def test_inputs_are_checked_before_ruff_runs(self) -> None:
        with self.assertRaisesRegex(cr.RuffSetupError, "no such file: .*nope.py"):
            cr.run(self.root, [str(self.root / "nope.py")])
        with self.assertRaisesRegex(ValueError, "empty file list"):
            cr.run(self.root, [])
        (self.root / "ruff.toml").unlink()
        with self.assertRaisesRegex(cr.RuffSetupError, "no ruff.toml in"):
            cr.run(self.root)

    def test_relative_and_dotted_paths_are_made_absolute(self) -> None:
        log = self.root / "argv.log"
        self.ruff.write_text(FAKE.replace("printf", f'printf "%s\\n" "$@" > {log}; printf'), encoding="utf-8")
        cwd = os.getcwd()
        os.chdir(self.root / "bin")
        try:
            cr.run(Path(".."), ["../bin/../a.py"])
        finally:
            os.chdir(cwd)
        argv = log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(argv[argv.index("--config") + 1], str(self.root / "ruff.toml"))
        self.assertEqual(argv[-1], str(self.root / "a.py"))

    def test_a_symlinked_path_is_the_file_it_names(self) -> None:
        log = self.root / "argv.log"
        self.ruff.write_text(FAKE.replace("printf", f'printf "%s\\n" "$@" > {log}; printf'), encoding="utf-8")
        with tempfile.TemporaryDirectory() as d:
            link = Path(d) / "link"
            link.symlink_to(self.root)
            cr.run(link, [str(link / "a.py")])
        argv = log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(argv[argv.index("--config") + 1], str(self.root / "ruff.toml"))
        self.assertEqual(argv[-1], str(self.root / "a.py"))

    def test_a_file_git_ignores_is_skipped_as_the_whole_repo_run_skips_it(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / ".gitignore").write_text("scratch/\n", encoding="utf-8")
        (self.root / "scratch").mkdir()
        (self.root / "scratch/x.py").write_text("import os\n", encoding="utf-8")
        log = self.root / "argv.log"
        self.ruff.write_text(FAKE.replace("printf", f'printf "%s\\n" "$@" > {log}; printf'), encoding="utf-8")
        self.assertEqual(
            cr.run(self.root, [str(self.root / "scratch/x.py")]), (0, "every file named is ignored by git")
        )
        self.assertFalse(log.exists())  # ruff was not started
        cr.run(self.root, [str(self.root / "scratch/x.py"), str(self.root / "a.py")])
        self.assertEqual(log.read_text(encoding="utf-8").splitlines()[-1], str(self.root / "a.py"))

    def test_a_git_failure_is_reported_not_taken_as_not_ignored(self) -> None:
        (self.root / ".git").write_text("gitdir: /nonexistent\n", encoding="utf-8")  # a broken worktree link
        with self.assertRaisesRegex(cr.RuffSetupError, "git check-ignore in .* answered 128"):
            cr.run(self.root, [str(self.root / "a.py")])

    def test_main_exit_codes(self) -> None:
        with (
            mock.patch.object(cr, "ROOT", self.root),
            mock.patch.object(cr, "format_check", lambda root, files: (0, "")),
        ):
            for rc, out, want in (("0", "", 0), ("1", "a.py:1:1: F821 Undefined name `y`\n", 1), ("2", "boom", 2)):
                with (
                    self.subTest(rc=rc),
                    self.env(rc=rc, out=out),
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()) as err,
                ):
                    self.assertEqual(cr.main([]), want)
                    if want == 2:
                        self.assertIn("check_ruff: ruff stopped with exit 2", err.getvalue())


class RealRuffTests(unittest.TestCase):
    """The pinned ruff on the real ruff.toml, where it is installed."""

    def setUp(self) -> None:
        try:
            self.ruff = cr.find_ruff(cr.pinned_version(ROOT), cr.candidates(ROOT))
        except cr.RuffSetupError as err:
            self.skipTest(str(err))

    def test_a_finding_in_a_new_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.py"
            bad.write_text("import os\nprint(undefined_name)\n", encoding="utf-8")
            count, out = cr.run(ROOT, [str(bad)])
        self.assertEqual(count, 2, out)
        self.assertIn("F401", out)
        self.assertIn("F821", out)

    def test_excluded_and_jython_files_pass(self) -> None:
        # signal_coordinator.py does not parse as Python 3 (latch.await): excluded; panel_status.py uses JMRI's globals
        for rel in ("jmri/scripts/signal_coordinator.py", "jmri/layouts/hart/scripts/panel_status.py"):
            with self.subTest(rel=rel):
                self.assertEqual(cr.run(ROOT, [str(ROOT / rel)])[0], 0)

    def test_the_jython_ignore_is_f821_only(self) -> None:
        # a scratch copy at the same path in a scratch checkout: an unused import in a Jython file is still reported
        with tempfile.TemporaryDirectory() as d:
            root = Path(os.path.realpath(d))
            for rel in ("ruff.toml", "requirements.txt"):
                shutil.copy(ROOT / rel, root / rel)
            jy = root / "jmri/layouts/hart/scripts/panel_status.py"
            jy.parent.mkdir(parents=True)
            jy.write_text("import os\nsensors.getSensor('x')\n", encoding="utf-8")
            with mock.patch.object(cr, "candidates", lambda r: [self.ruff]):
                count, out = cr.run(root, [str(jy)])
        self.assertEqual(count, 1, out)
        self.assertIn("F401", out)

    def scratch(self, files: dict[str, str]) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(os.path.realpath(tmp.name))
        for rel in ("ruff.toml", "requirements.txt"):
            shutil.copy(ROOT / rel, root / rel)
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        patch = mock.patch.object(cr, "candidates", lambda r: [self.ruff])
        patch.start()
        self.addCleanup(patch.stop)
        return root

    def test_a_cleared_folder_is_checked_for_the_bug_candidate_families_and_no_other_folder_is(self) -> None:
        text = "def f(a, b):\n    return list(zip(a, b))\n"
        root = self.scratch({f"{d}/x.py": text for d in (*cr.CLEARED, "tools/other")})
        count, out = cr.run(root, None)
        self.assertEqual(count, len(cr.CLEARED), out)
        self.assertNotIn("tools/other", out)
        for d in cr.CLEARED:
            self.assertIn(f"{d}/x.py:2:17: B905", out)
        named = [str(root / d / "x.py") for d in ("factory/status", "tools/other")]
        self.assertEqual(cr.run(root, named)[0], 1)

    def test_a_folder_that_holds_a_cleared_folder_gets_the_bug_candidate_families_there(self) -> None:
        text = "def f(a, b):\n    return list(zip(a, b))\n"
        root = self.scratch({"factory/status/x.py": text, "tools/other/x.py": text})
        for named in ([str(root / "factory")], [str(root)], [str(root / "factory"), str(root / "factory/status/x.py")]):
            with self.subTest(named=named):
                count, out = cr.run(root, named)
                self.assertEqual(count, 1, out)
                self.assertIn("factory/status/x.py:2:17: B905", out)
                self.assertNotIn("tools/other", out)

    def test_an_f_finding_in_a_cleared_folder_counts_once(self) -> None:
        root = self.scratch({"factory/ci/x.py": "import os\n"})
        for files in (None, [str(root / "factory/ci/x.py")]):
            with self.subTest(files=files):
                self.assertEqual(cr.run(root, files)[0], 1)


class FormatTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            ruff = cr.find_ruff(cr.pinned_version(ROOT), cr.candidates(ROOT))
        except cr.RuffSetupError as err:
            self.skipTest(str(err))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        for rel in ("ruff.toml", "mypy.ini", "requirements.txt"):
            shutil.copy(ROOT / rel, self.root / rel)
        patch = mock.patch.object(cr, "candidates", lambda r: [ruff])
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, rel: str, text: str) -> str:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_the_format_check_skips_a_file_git_ignores_as_the_lint_does(self) -> None:
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write(".gitignore", "scratch/\n")
        ignored = self.write("scratch/a.py", "x = [1, 2,]\n")
        self.assertEqual(cr.format_check(self.root, [ignored]), (0, ""))
        self.assertEqual(cr.format_files(self.root, [ignored]), [])

    def test_the_format_check_counts_cpython_files_and_leaves_jython_out(self) -> None:
        files = [
            self.write("tools/a.py", "x = [1, 2,]\n"),
            self.write("tools/b.py", "x = 1\n"),
            self.write("tools/jy.py", "import jmri\nx = [1, 2,]\n"),
            self.write("jmri/scripts/sml_x.py", "x = [1, 2,]\n"),
        ]
        self.assertEqual(cr.format_check(self.root, files), (1, "tools/a.py"))
        self.assertEqual(cr.format_files(self.root, files), ["tools/a.py"])
        self.assertEqual((self.root / "tools/a.py").read_text(encoding="utf-8"), "x = [\n    1,\n    2,\n]\n")
        self.assertEqual(cr.format_check(self.root, files), (0, "2 files already formatted"))

    def test_fix_applies_safe_fixes_and_drops_unused_noqa_then_formats(self) -> None:
        path = self.write(
            "tools/a.py", "from typing import List\n\n\nclass A(object):\n    y: List[int] = []  # noqa: E731\n"
        )
        jython = self.write("tools/jy.py", "import jmri\n\n\nclass A(object):\n    pass\n")
        self.assertEqual(cr.fix(self.root, [path, jython]), ["tools/a.py"])
        self.assertEqual(Path(path).read_text(encoding="utf-8"), "class A:\n    y: list[int] = []\n")
        self.assertIn("class A(object):", Path(jython).read_text(encoding="utf-8"))

    def test_fix_keeps_a_reexported_import_whose_noqa_sits_on_a_name_line(self) -> None:
        text = "from os.path import (join, split,  # noqa: F401  re-exported\n                     exists)\n"
        path = self.write("tools/a.py", text)
        cr.fix(self.root, [path])
        self.assertEqual(
            Path(path).read_text(encoding="utf-8"),
            "from os.path import (  # noqa: F401  re-exported\n    join,\n    split,\n    exists,\n)\n",
        )
        self.assertEqual(cr.run(self.root, [path])[0], 0)

    def test_noqa_hold_leaves_a_star_import_and_any_statement_it_cannot_rewrite_alike(self) -> None:
        star = "from os.path import *  # noqa: F403\n"
        self.assertEqual(cr.noqa_hold.hold(star, 10), star)
        held = cr.noqa_hold.hold("from os.path import (join,  # noqa: F401\n  split)\n", 120)
        self.assertEqual(held, "from os.path import (  # noqa: F401\n    join,\n    split,\n)\n")

    def test_fix_keeps_setattr_with_a_constant_name_that_mypy_relies_on(self) -> None:
        text = 'import shutil\n\nsetattr(shutil, "which", len)\n'
        self.assertEqual(cr.fixed_text(self.root, "tools/a.py", text), text)

    def test_fix_keeps_a_word_list_written_as_split(self) -> None:
        text = 'WORDS = "one two three".split()\n'
        self.assertEqual(cr.fixed_text(self.root, "tools/a.py", text), text)

    def test_fixed_text_keeps_text_that_does_not_parse(self) -> None:
        self.assertEqual(cr.fixed_text(self.root, "tools/a.py", "x = [1, 2,]\n"), "x = [\n    1,\n    2,\n]\n")
        self.assertEqual(cr.fixed_text(self.root, "tools/a.py", "print 'py2'\n"), "print 'py2'\n")

    def test_main_reports_unformatted_files(self) -> None:
        self.write("tools/a.py", "x = [1, 2,]\n")
        with mock.patch.object(cr, "ROOT", self.root), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cr.main([str(self.root / "tools/a.py")]), 1)
        self.assertIn("tools/a.py\ncheck_ruff: 1 file(s) not as ruff format writes them", out.getvalue())


class TargetVersionTests(unittest.TestCase):
    def test_cpython_the_windows_apply_runs_targets_its_python_312_or_older(self) -> None:
        import re
        import tomllib

        targets = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))["per-file-target-version"]
        script = (ROOT / "tools/hosts/windows/apply_hart_package_local.ps1").read_text(encoding="utf-8")
        names = set(re.findall(r"([A-Za-z_]\w*\.py)\b", script))
        live = [
            line.strip()
            for line in (ROOT / "tools/hosts/live_paths.txt").read_text(encoding="utf-8").splitlines()
            if line.strip().endswith(".py")
        ]
        shipped = [p for p in cr.python_scope.cpython_files(ROOT, live) if Path(p).name in names]
        self.assertTrue(shipped)
        for path in shipped:
            with self.subTest(path=path):
                self.assertIn(targets.get(path), ("py39", "py310", "py311", "py312"))
        self.assertEqual(targets["tools/hartlib/**"], "py39")

    def test_what_the_hooks_run_or_load_targets_python_39_and_imports_nothing_newer_at_load(self) -> None:
        import ast
        import fnmatch
        import tomllib

        targets = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))["per-file-target-version"]
        hooks = sorted(str(p.relative_to(ROOT)) for p in (ROOT / ".claude/hooks").glob("*.py"))
        hook_text = "".join((ROOT / h).read_text(encoding="utf-8") for h in hooks)
        run = ["factory/agent/worktree_mirrors.py", "factory/repo/orient.py"]
        run += ["ops/hart-ops/card_pipeline/private_name.py"]
        for path in run:
            self.assertIn(Path(path).stem, hook_text)
        search = [
            "factory/audit",
            "tools/hartlib/src",
            "factory/agent",
            "tools/ops",
            "factory",
            "factory/pipeline",
            ".claude/hooks",
        ]
        seen: set[str] = set()
        todo = hooks + run
        while todo:
            rel = todo.pop()
            if rel in seen:
                continue
            seen.add(rel)
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.Import | ast.ImportFrom):
                    names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                    with self.subTest(path=rel):
                        self.assertFalse({"tomllib"} & {n.split(".")[0] for n in names})
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
                elif isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                else:
                    continue
                for name in names:
                    for folder in [str(Path(rel).parent), *search]:
                        for cand in (
                            f"{folder}/{name.replace('.', '/')}.py",
                            f"{folder}/{name.replace('.', '/')}/__init__.py",
                        ):
                            if (ROOT / cand).is_file():
                                todo.append(cand)
        self.assertIn("factory/agent/worktree_list.py", seen)
        for rel in sorted(seen):
            with self.subTest(path=rel):
                self.assertTrue(any(fnmatch.fnmatch(rel, g) and v == "py39" for g, v in targets.items()))

    def test_no_factory_file_for_python_39_works_out_a_type_union_at_run_time(self) -> None:
        import ast
        import tomllib

        targets = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))["per-file-target-version"]
        globs = [g for g, v in targets.items() if v == "py39" and g.startswith("factory/")]
        types = {"None", "bool", "bytes", "dict", "float", "int", "list", "set", "str", "tuple"}
        for path in sorted({p for g in globs for p in ROOT.glob(g)}):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            nodes = list(ast.walk(tree))
            notes = [n for node in nodes for n in (getattr(node, "annotation", None), getattr(node, "returns", None))]
            lazy = {id(n) for note in notes if note for n in ast.walk(note)}
            unions = [
                n for n in nodes if isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) and id(n) not in lazy
            ]
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual([], [n.lineno for n in unions if {ast.unparse(n.left), ast.unparse(n.right)} & types])


if __name__ == "__main__":
    unittest.main()
