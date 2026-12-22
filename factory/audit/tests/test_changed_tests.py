"""factory/ci/changed_tests.py: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("hart_changed_tests_test", ROOT / "factory/ci/changed_tests.py")
assert spec is not None and spec.loader is not None
CT: Any = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = CT  # why: dataclasses look the module up by name
spec.loader.exec_module(CT)

FILES = {
    "tools/lib/rails.py": "X = 1\n",
    "tools/lib/yard.py": "from . import rails\n",
    "tools/lib/__init__.py": "",
    "tools/lib/tests/test_rails.py": "from tools.lib import rails\n",
    "tools/lib/tests/test_yard.py": "from tools.lib import yard\n",
    "tools/lib/tests/test_loaded.py": "SCRIPT = ROOT / 'tools/lib/rails.py'\n",
    "tools/lib/tests/test_shell.py": "run(['bash', 'tools/lib/deploy.sh'])\n",
    "tools/lib/tests/test_other.py": "import json\nrailsx = 1\n",
    "tools/lib/deploy.sh": "true\n",
}
TESTS = sorted(p for p in FILES if "/tests/" in p)


class Selection(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        for rel, text in FILES.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text)

    def test_a_module_brings_the_tests_that_import_it_directly_or_through_another_or_name_it(self) -> None:
        self.assertEqual(
            CT.tests_for_code(["tools/lib/rails.py"], TESTS, self.root),
            ["tools/lib/tests/test_loaded.py", "tools/lib/tests/test_rails.py", "tools/lib/tests/test_yard.py"],
        )

    def test_a_shell_script_brings_the_tests_that_name_it(self) -> None:
        self.assertEqual(
            CT.tests_for_code(["tools/lib/deploy.sh"], TESTS, self.root), ["tools/lib/tests/test_shell.py"]
        )

    def test_a_changed_test_file_runs_itself(self) -> None:
        self.assertEqual(
            CT.tests_for_code(["tools/lib/tests/test_other.py"], TESTS, self.root), ["tools/lib/tests/test_other.py"]
        )

    def test_a_bare_import_by_stem_counts_as_naming_it(self) -> None:
        self.assertTrue(CT.names("factory/agent/capacity.py").search("sys.path.insert(0, d)\nimport capacity\n"))
        self.assertFalse(CT.names("factory/agent/capacity.py").search("free capacity left"))

    def test_select_reads_the_tracked_tests_and_keeps_deleted_paths(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        got = CT.select(
            ["tools/lib/yard.py", "tools/lib/gone.py"], self.root, graph=lambda root: {"nodes": [], "edges": []}
        )
        self.assertEqual(
            (got.tests, got.changed), (["tools/lib/tests/test_yard.py"], ["tools/lib/yard.py", "tools/lib/gone.py"])
        )

    def test_a_deleted_module_still_selects_the_tests_that_name_or_import_it(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        (self.root / "tools/lib/rails.py").unlink()
        got = CT.select(["tools/lib/rails.py"], self.root, graph=lambda root: {"nodes": [], "edges": []})
        self.assertEqual(got.changed, ["tools/lib/rails.py"])
        self.assertEqual(got.tests, ["tools/lib/tests/test_loaded.py", "tools/lib/tests/test_rails.py"])

    def test_a_generic_or_shared_name_matches_only_its_module_path(self) -> None:
        for path, shared in (("tools/lib/utils.py", ()), ("tools/lib/rails.py", {"rails.py"})):
            stem = Path(path).stem
            pattern = CT.names(path, shared)
            self.assertIsNone(pattern.search(f"import {stem}\nrun('{stem}.py')\n"), path)
            self.assertTrue(pattern.search(f"from tools.lib import {stem}\n"), path)
            self.assertTrue(pattern.search(f"import tools.lib.{stem}\n"), path)
            self.assertTrue(pattern.search(f"ROOT / '{path}'\n"), path)
        # why: tools/ is an import root (changed_kind.IMPORT_ROOTS), so "import lib" imports tools/lib
        self.assertTrue(CT.names("tools/lib/__init__.py").search("import lib\n"))
        self.assertIsNone(CT.names("tools/lib/__init__.py").search("lib = 1\nimport libx\n"))
        self.assertTrue(CT.names("tools/lib/__init__.py").search("import tools.lib\n"))

    def test_the_import_cache_sees_an_edited_file(self) -> None:
        test = self.root / "tools/lib/tests/test_other.py"
        self.assertNotIn(
            "tools/lib/rails.py", CT.changed_kind.import_closure("tools/lib/tests/test_other.py", self.root)
        )
        test.write_text("from tools.lib import rails\n")
        os.utime(test, ns=(test.stat().st_atime_ns, test.stat().st_mtime_ns + 10**9))
        self.assertIn("tools/lib/rails.py", CT.changed_kind.import_closure("tools/lib/tests/test_other.py", self.root))

    def test_a_new_untracked_test_file_runs_too(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "tools/lib/tests/test_new.py").write_text("x = 1\n")
        got = CT.select(["tools/lib/tests/test_new.py"], self.root, graph=lambda root: {"nodes": [], "edges": []})
        self.assertEqual(got.tests, ["tools/lib/tests/test_new.py"])


NO_MAP = {"nodes": [], "edges": []}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.invalid")
        git(self.root, "config", "user.name", "t")

    def write(self, files: dict[str, str]) -> None:
        for rel, text in files.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text)
        git(self.root, "add", "-A")

    def commit(self) -> str:
        git(self.root, "commit", "-q", "-m", "c", "--allow-empty")
        return git(self.root, "rev-parse", "HEAD")

    def picked(self, paths: list[str]) -> list[str]:
        return CT.select(paths, self.root, graph=lambda root: NO_MAP).tests


class Everything(unittest.TestCase):
    def test_the_paths_every_test_reads_run_everything(self) -> None:
        for path in (
            ".github/workflows/check.yml",
            "factory/check.sh",
            "factory/ci/shards.py",
            "requirements.txt",
            "ops/hart-ops/requirements-dev.txt",
            ".python-version",
            "tools/hosts/tests/conftest.py",
        ):
            self.assertTrue(CT.everything_reason(path), path)

    def test_the_makefile_and_shard_weights_do_not(self) -> None:
        for path in ("Makefile", "factory/mk/checks.mk", "factory/ci/shard_weights.tsv"):
            self.assertEqual(CT.everything_reason(path), "", path)

    def test_tests_of_the_ci_folder_and_the_shared_library_do_not(self) -> None:
        # why: hartlib reaches tests by import, which import_closure follows (lead's order F); its root.py selects 816
        for path in ("factory/ci/tests/test_x.py", "tools/hartlib/src/hartlib/root.py", "factory/mk/README.md"):
            self.assertEqual(CT.everything_reason(path), "", path)

    def test_select_returns_everything_with_the_reason(self) -> None:
        got = CT.select(["factory/check.sh", "wiki/a.md"], Path(tempfile.mkdtemp()), graph=lambda root: NO_MAP)
        self.assertEqual((got.everything, got.tests), ("factory/check.sh", []))


class Solo(Repo):
    def test_the_repo_scan_tests_run_on_every_change(self) -> None:
        self.write({t: "x = 1\n" for t in (*CT.SOLO, *CT.SCANS)} | {"wiki/a.md": "a\n"})
        self.assertEqual(self.picked(["wiki/a.md"]), sorted((*CT.SOLO, *CT.SCANS)))


class ShellAndJs(Repo):
    def test_a_script_no_test_names_brings_the_nearest_folder_of_tests(self) -> None:
        self.write(
            {
                "tools/hosts/pi/launch.sh": "true\n",
                "tools/hosts/tests/test_a.py": "x = 1\n",
                "tools/hosts/tests/test_b.py": "x = 2\n",
                "tools/other/tests/test_c.py": "x = 3\n",
            }
        )
        self.assertEqual(
            self.picked(["tools/hosts/pi/launch.sh"]), ["tools/hosts/tests/test_a.py", "tools/hosts/tests/test_b.py"]
        )

    def test_a_named_script_brings_only_its_tests(self) -> None:
        self.write(
            {
                "tools/hosts/pi/launch.sh": "true\n",
                "tools/hosts/tests/test_a.py": "run(['bash', 'tools/hosts/pi/launch.sh'])\n",
                "tools/hosts/tests/test_b.py": "x = 2\n",
            }
        )
        self.assertEqual(self.picked(["tools/hosts/pi/launch.sh"]), ["tools/hosts/tests/test_a.py"])

    def test_a_script_with_no_test_folder_above_it_runs_everything(self) -> None:
        self.write({"tool.sh": "true\n", "tools/tests/test_a.py": "x = 1\n"})
        got = CT.select(["tool.sh"], self.root, graph=lambda root: NO_MAP)
        self.assertIn("tool.sh", got.everything)

    def test_a_sourced_library_brings_the_tests_of_the_scripts_that_source_it(self) -> None:
        self.write(
            {
                "tools/d/lib.sh": "f() { :; }\n",
                "tools/d/deploy.sh": '. "$(dirname "$0")/lib.sh"\nf\n',
                "tools/tests/test_deploy.py": "run(['bash', 'tools/d/deploy.sh'])\n",
                "tools/tests/test_other.py": "x = 1\n",
            }
        )
        self.assertEqual(self.picked(["tools/d/lib.sh"]), ["tools/tests/test_deploy.py"])

    def test_a_test_that_globs_the_folder_counts_as_naming_the_file(self) -> None:
        self.write(
            {
                "www/js/a.js": "1;\n",
                "www/scripts/tests/test_syntax.py": "for f in (ROOT / 'www/js').glob('*.js'): check(f)\n",
                "www/scripts/tests/test_page.py": "x = 1\n",
            }
        )
        self.assertEqual(self.picked(["www/js/a.js"]), ["www/scripts/tests/test_syntax.py"])


class Callers(Repo):
    def test_the_scripts_that_name_a_changed_file_bring_their_tests_and_stop_there(self) -> None:
        self.write(
            {
                "tools/h/flag.sh": "true\n",
                "tools/h/deploy/gate.sh": '"$ROOT/tools/h/flag.sh" guard || exit 1\n',
                "tools/h/sync.sh": "./tools/h/deploy/gate.sh\n",
                "tools/h/tests/test_gate.py": "GATE = ROOT / 'tools/h/deploy/gate.sh'\n",
                "tools/h/tests/test_sync.py": "SYNC = ROOT / 'tools/h/sync.sh'\n",
            }
        )
        self.assertEqual(self.picked(["tools/h/flag.sh"]), ["tools/h/tests/test_gate.py"])

    def test_a_sourced_file_passes_on_to_the_scripts_that_source_its_sourcers(self) -> None:
        self.write(
            {
                "tools/h/lib.sh": "f() { :; }\n",
                "tools/h/common.sh": '. "$DIR/lib.sh"\n',
                "tools/h/deploy.sh": 'source "$DIR/common.sh"\n',
                "tools/h/tests/test_deploy.py": "run(['bash', 'tools/h/deploy.sh'])\n",
                "tools/h/tests/test_other.py": "x = 1\n",
            }
        )
        self.assertEqual(self.picked(["tools/h/lib.sh"]), ["tools/h/tests/test_deploy.py"])

    def test_a_data_file_brings_the_tests_of_the_script_that_names_it(self) -> None:
        self.write(
            {
                "wiki/rulings.toml": "x = 1\n",
                "factory/a/rules_scope.py": "REG = 'wiki/rulings.toml'\n",
                "factory/a/tests/test_rules_scope.py": "import rules_scope\n",
                "factory/a/tests/test_other.py": "x = 1\n",
            }
        )
        self.assertEqual(self.picked(["wiki/rulings.toml"]), ["factory/a/tests/test_rules_scope.py"])

    def test_markdown_brings_no_callers(self) -> None:
        self.write(
            {
                "tools/AGENTS.md": "rules\n",
                "tools/a/size.py": "print('see tools/AGENTS.md')\n",
                "tools/a/tests/test_size.py": "import size\n",
            }
        )
        self.assertEqual(self.picked(["tools/AGENTS.md"]), [])

    def test_a_test_that_imports_a_selected_test_runs_too(self) -> None:
        self.write(
            {
                "tools/h/sync.sh": "true\n",
                "tools/h/tests/test_pre.py": "SYNC = ROOT / 'tools/h/sync.sh'\n",
                "tools/h/tests/test_ship.py": "from test_pre import SYNC\n",
                "tools/h/tests/test_other.py": "x = 1\n",
            }
        )
        self.assertEqual(self.picked(["tools/h/sync.sh"]), ["tools/h/tests/test_pre.py", "tools/h/tests/test_ship.py"])


class Packages(unittest.TestCase):
    def test_an_init_with_a_docstring_and_the_same_all_is_inert(self) -> None:
        self.assertTrue(CT.inert("p/__init__.py", "", '"""Doc."""\n'))
        self.assertTrue(CT.inert("p/__init__.py", '"""A."""\n__all__ = ["x"]\n', '"""B."""\n__all__ = ["x"]\n'))

    def test_an_init_with_code_or_a_changed_all_or_no_base_is_not(self) -> None:
        self.assertFalse(CT.inert("p/__init__.py", "", "from .a import x\n"))
        self.assertFalse(CT.inert("p/__init__.py", "from .a import x\n", ""))
        self.assertFalse(CT.inert("p/__init__.py", '__all__ = ["x"]\n', '__all__ = ["y"]\n'))
        self.assertFalse(CT.inert("p/__init__.py", None, ""))
        self.assertFalse(CT.inert("p/mod.py", "", ""))

    def test_an_init_is_named_by_its_package_import_only(self) -> None:
        pattern = CT.names("tools/hartlib/src/hartlib/core/__init__.py")
        for text in ("import hartlib.core\n", "from hartlib.core import paths\n", "from hartlib import core\n"):
            self.assertTrue(pattern.search(text), text)
        for text in ('"""See hartlib.core.paths.main_checkout."""\n', "import hartlib.core.paths\n"):
            self.assertIsNone(pattern.search(text), text)

    def test_the_top_level_package_is_named_by_its_own_name(self) -> None:
        pattern = CT.names("tools/hartlib/src/hartlib/__init__.py")
        for text in ("from hartlib import root\n", "import hartlib\n"):
            self.assertTrue(pattern.search(text), text)
        self.assertIsNone(pattern.search("import src.hartlib\n"))
        self.assertEqual(CT.packages(Path("tools/hartlib/src/hartlib"))[0], "hartlib")

    def test_only_a_changed_statement_fans_out(self) -> None:
        body = '"""Doc."""\n__all__ = ["root"]\nfrom . import root\n'
        self.assertFalse(CT.fans_out("p/__init__.py", body, body.replace("Doc", "Docs")))
        self.assertFalse(CT.fans_out("p/__init__.py", body, body + '__all__ += ["x"]\n'))
        self.assertTrue(CT.fans_out("p/__init__.py", body, body + "X = 1\n"))
        self.assertTrue(CT.fans_out("p/__init__.py", body, "def (:\n"))
        self.assertTrue(CT.fans_out("p/__init__.py", None, body))


class PackageEdits(Repo):
    INIT = "tools/hartlib/src/hartlib/core/__init__.py"
    FILES = {
        "tools/hartlib/src/hartlib/__init__.py": '"""Doc."""\nX = 1\n',
        INIT: '"""Doc."""\n__all__ = ["paths"]\nX = 1\n',
        "tools/hartlib/src/hartlib/core/paths.py": "ROOT = 1\n",
        "factory/a/tests/test_mod.py": "import hartlib.core.paths\n",
        "factory/a/tests/test_from.py": "from hartlib.core.paths import ROOT\n",
        "factory/a/tests/test_pkg.py": "from hartlib.core import X\n",
        "factory/a/tests/test_other.py": "x = 1\n",
    }

    def edit(self, rel: str, text: str) -> CT.Needs:
        self.write(self.FILES)
        base = self.commit()
        self.write({rel: text})
        tree = self.commit()
        return CT.needs(tree, base, self.root, graph=lambda root: NO_MAP)

    def test_a_docstring_or_all_edit_brings_only_the_direct_importers(self) -> None:
        for text in ('"""Docs."""\n__all__ = ["paths"]\nX = 1\n', '"""Doc."""\n__all__ = ["paths", "y"]\nX = 1\n'):
            self.assertEqual(self.edit(self.INIT, text).tests, ["factory/a/tests/test_pkg.py"], text)

    def test_an_added_statement_brings_every_submodule_importer(self) -> None:
        self.assertEqual(
            self.edit(self.INIT, '"""Doc."""\n__all__ = ["paths"]\nX = 1\nY = 2\n').tests,
            ["factory/a/tests/test_from.py", "factory/a/tests/test_mod.py", "factory/a/tests/test_pkg.py"],
        )

    def test_a_statement_in_hartlibs_own_init_runs_everything_and_its_docstring_does_not(self) -> None:
        top = "tools/hartlib/src/hartlib/__init__.py"
        self.assertIn(top, self.edit(top, '"""Doc."""\nX = 2\n').everything)
        self.assertEqual(self.edit(top, '"""Docs."""\nX = 1\n').everything, "")


class Make(Repo):
    def test_a_makefile_change_brings_the_tests_that_run_make(self) -> None:
        self.write(
            {
                "Makefile": "include factory/mk/a.mk\n",
                "factory/mk/a.mk": "x:\n\ttrue\n",
                "factory/a/tests/test_list.py": 'run(["make", "-n", "x"])\n',
                "factory/a/tests/test_line.py": "sh('make -n x')\n",
                "factory/a/tests/test_prose.py": "# make ready opens the PR\n",
            }
        )
        want = ["factory/a/tests/test_line.py", "factory/a/tests/test_list.py"]
        self.assertEqual(self.picked(["factory/mk/a.mk"]), want)
        self.assertEqual(self.picked(["Makefile"]), want)


class Untracked(Repo):
    def test_an_untracked_file_never_runs_everything_and_brings_what_names_it(self) -> None:
        self.write({"a.py": "1\n", "factory/a/tests/test_t.py": "run('tool.sh')\n"})
        base = self.commit()
        for rel in ("tool.sh", "factory/ci/new.py", ".github/x.yml", "loose.js"):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text("1\n")
        got = CT.needs(None, base, self.root, graph=lambda root: NO_MAP)
        self.assertEqual((got.everything, got.tests), ("", ["factory/a/tests/test_t.py"]))


class NeedsDiff(Repo):
    def test_needs_diffs_base_to_tree_and_skips_an_inert_init(self) -> None:
        self.write({"pkg/__init__.py": "", "pkg/a.py": "X = 1\n", "pkg/tests/test_a.py": "from pkg import a\n"})
        base = self.commit()
        self.write({"pkg/__init__.py": '"""The package."""\n', "pkg/a.py": "X = 2\n"})
        tree = self.commit()
        got = CT.needs(tree, base, self.root, graph=lambda root: NO_MAP)
        self.assertEqual((got.changed, got.tests), (["pkg/__init__.py", "pkg/a.py"], ["pkg/tests/test_a.py"]))
        self.assertEqual(CT.needs(tree, tree, self.root, graph=lambda root: NO_MAP).changed, [])

    def test_a_tree_this_folder_does_not_hold_is_refused(self) -> None:
        self.write({"a.py": "1\n"})
        base = self.commit()
        self.write({"a.py": "2\n"})
        self.commit()
        git(self.root, "checkout", "-q", base)
        with self.assertRaises(CT.NeedsError):
            CT.needs("main" if "main" in git(self.root, "branch", "-a") else "master", base, self.root)

    def test_the_working_tree_counts_uncommitted_and_untracked_files(self) -> None:
        self.write({"a.py": "1\n"})
        base = self.commit()
        (self.root / "a.py").write_text("2\n")
        (self.root / "b.py").write_text("3\n")
        got = CT.needs(None, base, self.root, graph=lambda root: NO_MAP)
        self.assertEqual(got.changed, ["a.py", "b.py"])


class Replay(unittest.TestCase):
    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location("hart_needs_replay_test", ROOT / "factory/ci/needs_replay.py")
        assert spec is not None and spec.loader is not None
        self.R: Any = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = self.R
        spec.loader.exec_module(self.R)

    def test_a_miss_is_by_path_so_two_files_of_one_name_differ(self) -> None:
        case = self.R.Case("#1", "b", "h", failing=["a/tests/test_x.py", "flake:c/tests/test_y.py", "static:mypy"])
        got = CT.Needs(["a.py"], ["b/tests/test_x.py"])
        self.assertEqual(self.R.missed(case, got, ["a/tests/test_x.py", "b/tests/test_x.py"]), ["a/tests/test_x.py"])

    def test_replay_checks_out_each_case_and_reports_one_git_cannot_rebuild(self) -> None:
        repo = Repo("setUp")
        repo.setUp()
        repo.write(FILES)
        base = repo.commit()
        repo.write({"tools/lib/rails.py": "X = 2\n"})
        head = repo.commit()
        cases = [self.R.Case("#1", base, head), self.R.Case("#2", "", "0" * 40)]
        with mock.patch.object(self.R.data_tests, "load_graph", return_value=NO_MAP), redirect_stderr(io.StringIO()):
            rows = self.R.replay(cases, {"tools/lib/tests/test_rails.py": 2.0}, repo.root)
        want = CT.needs(head, base, repo.root, graph=lambda root: NO_MAP)
        self.assertEqual(
            rows[0],
            {
                "label": "#1",
                "changed": 1,
                "everything": "",
                "tests": len(want.tests),
                "seconds": 2.0,
                "beyond_solo": True,
                "missed": [],
            },
        )
        self.assertEqual((rows[1]["label"], sorted(rows[1])), ("#2", ["label", "skipped"]))
        self.assertNotIn("replay", git(repo.root, "worktree", "list"))

    def test_the_summary_reports_skipped_cases_and_counts_only_replayed_ones(self) -> None:
        rows = [
            {"label": "#1", "skipped": "merge-tree: conflict"},
            {"label": "#2", "everything": "", "seconds": 5.0, "beyond_solo": False, "missed": []},
        ]
        got = self.R.summary(rows)
        self.assertEqual(
            (got["cases"], got["skipped"], got["no_test_beyond_solo"]), (1, [("#1", "merge-tree: conflict")], 1)
        )


class Run(unittest.TestCase):
    def main(self, tests: list[str], *argv: str, ok: bool = True) -> tuple[int, str, list[str]]:
        ran: list[str] = []

        def run(rel: str, root: Path, main: Path | None = None) -> tuple[bool, str]:
            ran.append(rel)
            return ok, "boom"

        out = io.StringIO()
        with mock.patch.object(CT, "select", return_value=CT.Needs(["a.py"], tests)), redirect_stdout(out):
            code = CT.main(["a.py", *argv], run=run)
        return code, out.getvalue(), ran

    def test_matching_tests_run_and_pass(self) -> None:
        code, out, ran = self.main(["t/tests/test_a.py", "t/tests/test_b.py"])
        self.assertEqual((code, sorted(ran)), (0, ["t/tests/test_a.py", "t/tests/test_b.py"]))
        self.assertIn("changed tests: 2 passed", out)

    def test_the_count_of_tests_run_goes_to_the_file_make_ready_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "ran"
            with (
                mock.patch.dict(os.environ, {"HART_TESTS_RAN_FILE": str(file)}),
                mock.patch.object(
                    CT, "select", return_value=CT.Needs(["a.py"], ["t/tests/test_a.py", "t/tests/test_b.py"])
                ),
            ):
                run = lambda rel, root, main=None: (True, "..\nRan 7 tests in 0.1s\n\nOK")  # noqa: E731
                with redirect_stdout(io.StringIO()):
                    CT.main(["a.py"], run=run)
            self.assertEqual(file.read_text(encoding="utf-8"), "14")

    def test_a_failure_names_the_file_and_exits_one(self) -> None:
        code, out, _ = self.main(["t/tests/test_a.py"], ok=False)
        self.assertEqual(code, 1)
        self.assertIn("FAILED t/tests/test_a.py", out)

    def test_no_file_count_stops_the_run(self) -> None:
        many = [f"t/tests/test_{i}.py" for i in range(60)]
        code, out, ran = self.main(many)
        self.assertEqual((code, sorted(ran)), (0, sorted(many)))
        self.assertIn("changed tests: 60 passed", out)

    def test_everything_runs_none_here_passes_and_says_ci_runs_them(self) -> None:
        out = io.StringIO()
        with (
            mock.patch.object(CT, "select", return_value=CT.Needs(["Makefile"], everything="Makefile")),
            redirect_stdout(out),
        ):
            self.assertEqual(CT.main(["Makefile"], run=lambda *a, **k: self.fail("ran a test")), 0)
            self.assertEqual(CT.main(["Makefile", "--list"]), 0)
        self.assertIn("CI runs them all", out.getvalue())
        self.assertIn('make remote CMD="./factory/check.sh"', out.getvalue())
        self.assertIn("EVERYTHING: Makefile", out.getvalue())

    def test_json_prints_the_needs(self) -> None:
        out = io.StringIO()
        with (
            mock.patch.object(CT, "select", return_value=CT.Needs(["a.py"], ["t/tests/test_a.py"])),
            redirect_stdout(out),
        ):
            self.assertEqual(CT.main(["a.py", "--json"]), 0)
        self.assertEqual(
            json.loads(out.getvalue()), {"changed": ["a.py"], "tests": ["t/tests/test_a.py"], "everything": ""}
        )

    def test_quiet_prints_the_failures_and_the_last_line_only(self) -> None:
        code, out, _ = self.main(["t/tests/test_a.py", "t/tests/test_b.py"], "--quiet")
        self.assertEqual((code, out.strip()), (0, "changed tests: 2 passed"))
        code, out, _ = self.main(["t/tests/test_a.py"], "--quiet", ok=False)
        self.assertEqual(code, 1)
        self.assertIn("FAILED t/tests/test_a.py", out)

    def test_no_matching_test_is_a_pass_that_says_so(self) -> None:
        code, out, ran = self.main([])
        self.assertEqual((code, ran), (0, []))
        self.assertIn("changed tests: none", out)


if __name__ == "__main__":
    unittest.main()
