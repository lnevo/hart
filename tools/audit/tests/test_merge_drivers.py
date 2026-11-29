"""tools/ops/merge_drivers.py --install, the places that run it (make wt, the session-start hook), and the repo's
.gitattributes."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
PAGES = ("docs/pipeline-map/index.html", "www/library/pipeline-map.html")  # built, not committed (ADR-036)
MAP_JSON = "docs/pipeline-map/pipeline_map.json"  # derived at run time, not committed (ADR-037 amendment)


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


MD = load(ROOT / "tools/ops/merge_drivers.py", "merge_drivers")


def sh(*args: str, cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(args), cwd=cwd, capture_output=True, text=True, check=check)


def install(repo: Path) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = MD.main(["--install", "--repo", str(repo)])
    return rc, out.getvalue(), err.getvalue()


class InstallTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        sh("git", "init", "-q", cwd=self.repo)

    def test_sets_the_hand_tables_driver_then_is_quiet(self) -> None:
        rc, out, err = install(self.repo)
        self.assertEqual(rc, 0, err)
        self.assertIn("set git config merge.hand-tables.driver", out)
        got = sh("git", "config", "--get", "merge.hand-tables.driver", cwd=self.repo).stdout.strip()
        self.assertIn("exec python3 tools/ops/merge_hand_tables.py %O %A %B %P", got)
        self.assertIn("git merge-file --union", got)
        self.assertEqual(install(self.repo)[:2], (0, ""))

    def test_the_pipeline_map_driver_is_left_alone(self) -> None:
        """Branches from before the map left git still name it; their own copy of the old script runs it."""
        sh("git", "config", "merge.pipeline-map.driver", "exec old %O %A %B %P", cwd=self.repo)
        self.assertEqual(install(self.repo)[0], 0)
        got = sh("git", "config", "--get", "merge.pipeline-map.driver", cwd=self.repo).stdout.strip()
        self.assertEqual(got, "exec old %O %A %B %P")

    def test_a_left_over_page_driver_is_removed_once(self) -> None:
        sh("git", "config", "merge.pipeline-map-page.driver", "exec old --page %O %A %B %P", cwd=self.repo)
        rc, out, err = install(self.repo)
        self.assertEqual(rc, 0, err)
        self.assertIn("removed git config merge.pipeline-map-page (a retired driver)", out)
        left = sh("git", "config", "--get-regexp", "^merge\\.pipeline-map-page\\.", cwd=self.repo, check=False)
        self.assertEqual(left.returncode, 1, left.stdout)
        self.assertNotIn("removed", install(self.repo)[1])

    def test_a_failed_write_is_a_clear_error(self) -> None:
        real = MD.git_config

        def failing(repo: Path, *args: str) -> subprocess.CompletedProcess:
            if "--get" not in args and "--get-regexp" not in args:
                return subprocess.CompletedProcess(args, 3, "", "could not lock config file")
            return real(repo, *args)

        with unittest.mock.patch.object(MD, "git_config", side_effect=failing):
            rc, _, err = install(self.repo)
        self.assertEqual(rc, 2)
        self.assertIn("could not lock config file", err)
        self.assertNotIn("Traceback", err)

    def test_outside_a_checkout_is_a_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc, _, err = install(Path(tmp))
        self.assertEqual(rc, 2)
        self.assertIn("is not a git checkout", err)


class SetupSpotsTest(unittest.TestCase):
    """make wt (tools/agent/worktrees.py) and the session-start hook set the drivers, and say so when they cannot."""

    WT = load(ROOT / "tools/agent/worktrees.py", "worktrees_for_driver_test")
    HOOK = load(ROOT / ".claude/hooks/worktree_sweep.py", "worktree_sweep_for_driver_test")

    def scratch(self, repo: bool) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        if repo:
            sh("git", "init", "-q", cwd=path)
        (path / "tools").symlink_to(ROOT / "tools")
        return path

    def test_make_wt_sets_them_once(self) -> None:
        path = self.scratch(repo=True)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(self.WT.install_merge_drivers(path))
        self.assertIn("set git config merge.hand-tables.driver", err.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(self.WT.install_merge_drivers(path))
        self.assertEqual(err.getvalue(), "")

    def test_make_wt_warns_when_it_cannot(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertFalse(self.WT.install_merge_drivers(self.scratch(repo=False)))
        self.assertIn("warning: could not set the git merge drivers", err.getvalue())

    def test_hook_reports_changes_then_nothing(self) -> None:
        path = self.scratch(repo=True)
        first = self.HOOK.merge_drivers(str(path))
        self.assertEqual(first[0], "Merge drivers:")
        self.assertIn("set git config merge.hand-tables.driver", first)
        self.assertEqual(self.HOOK.merge_drivers(str(path)), [])

    def test_hook_reports_a_failure(self) -> None:
        lines = self.HOOK.merge_drivers(str(self.scratch(repo=False)))
        self.assertEqual(len(lines), 1)
        self.assertIn("Merge drivers not set", lines[0])

    def test_checkout_without_the_script_has_nothing_to_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.HOOK.merge_drivers(tmp), [])
            self.assertTrue(self.WT.install_merge_drivers(Path(tmp)))


class RepoTest(unittest.TestCase):
    def attr(self, path: str) -> str:
        return sh("git", "check-attr", "merge", "--", path, cwd=ROOT).stdout.strip()

    def test_gitattributes_name_the_hand_tables_driver_and_no_map_driver(self) -> None:
        self.assertEqual(self.attr("tools/audit/hand_tables.csv"), "tools/audit/hand_tables.csv: merge: hand-tables")
        for path in (MAP_JSON, *PAGES):
            self.assertEqual(self.attr(path), f"{path}: merge: unspecified")
        self.assertEqual(set(MD.DRIVERS), {"hand-tables"})
        self.assertTrue((ROOT / MD.HAND_TABLES_SCRIPT).is_file())

    def test_the_map_and_its_pages_are_not_tracked(self) -> None:
        for path in (MAP_JSON, *PAGES):
            tracked = sh("git", "ls-files", "--error-unmatch", "--", path, cwd=ROOT, check=False)
            self.assertNotEqual(tracked.returncode, 0, f"{path} is tracked; it is built, not committed")
        for page in PAGES:
            ignored = sh("git", "check-ignore", "-q", "--no-index", "--", page, cwd=ROOT, check=False)
            self.assertEqual(ignored.returncode, 0, f"{page} is not in .gitignore")


if __name__ == "__main__":
    unittest.main()
