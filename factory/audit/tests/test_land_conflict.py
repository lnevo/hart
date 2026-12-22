from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import BRANCH, ReadyCase, sh  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


CONFLICT = load(ROOT / "factory/agent/land_conflict.py", "hart_land_conflict_test")
BASE = load(ROOT / "factory/audit/tests/land_case.py", "hart_land_conflict_base")
LAND = BASE.LAND


def setUpModule() -> None:
    BASE.setUpModule()


def tearDownModule() -> None:
    BASE.tearDownModule()


class Explain(ReadyCase):
    def explain(self, head: str) -> str:
        return CONFLICT.explain(BRANCH, head, 12, CONFLICT.git_in(self.main))

    def test_a_clean_local_merge_then_a_conflict_names_the_file_and_where_to_fix_it(self) -> None:
        head = self.commit("a.txt", "branch\n", push=BRANCH)
        self.main_commit("b.txt", "main\n")
        self.assertIn("is clean, so GitHub's answer is stale or main moved", self.explain(head))
        self.main_commit("a.txt", "main\n")
        got = self.explain(head)
        self.assertIn("; 1 file(s) conflict with origin/main at ", got)
        self.assertIn(f"a.txt. in {self.wt}: make sync-main", got)
        sh("git", "worktree", "remove", "--force", str(self.wt), cwd=self.main)
        sh("git", "push", "-q", "origin", "--delete", BRANCH, cwd=self.main)
        got = self.explain(head)
        self.assertIn(f"1 file(s) conflict with origin/main at {self.main_head()[:12]}: a.txt", got)
        self.assertIn(f"in a worktree on {BRANCH} (make wt", got)

    def main_head(self) -> str:
        return sh("git", "rev-parse", "HEAD", cwd=self.main)

    def test_an_unknown_head_or_a_main_fetch_that_fails_gives_no_text(self) -> None:
        head = self.commit("a.txt", "branch\n", push=BRANCH)
        self.assertEqual(self.explain("f" * 40), "")
        sh("git", "remote", "set-url", "origin", str(self.tmp / "gone.git"), cwd=self.main)
        self.assertEqual(self.explain(head), "")

    def test_a_git_that_cannot_run_gives_no_text(self) -> None:
        def broken(_args: Any) -> Any:
            raise OSError("no git")

        self.assertEqual(CONFLICT.explain(BRANCH, "a" * 40, 12, broken), "")


class LanderStop(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.asked: list[tuple[str, str, int]] = []

    def diagnose(self, branch: str, head: str, number: int) -> str:
        self.asked.append((branch, head, number))
        return "; 1 file(s) conflict with origin/main at cccccccccccc: wiki/rulings.toml"

    def run_job(self, gh: Any) -> tuple[int, str, list[dict[str, Any]]]:
        lnd = BASE.lander(gh, events=True, events_folder=self.tmp / "events", diagnose=self.diagnose)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LAND.run_job(lnd, 12, log_dir=self.tmp / "land")
        got = [json.loads(x) for f in (self.tmp / "events").glob("*.jsonl") for x in f.read_text().splitlines()]
        return code, buf.getvalue(), got

    def test_the_stop_names_the_conflicted_files_and_the_event_keeps_the_head(self) -> None:
        gh = BASE.FakeGitHub()
        gh.pr["mergeable"] = "CONFLICTING"
        code, out, got = self.run_job(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(self.asked, [("agent/x", BASE.HEAD, 12)])
        self.assertIn(
            "gh pr update-branch 12 once nothing conflicts); 1 file(s) conflict with origin/main at cccccccccccc: "
            "wiki/rulings.toml. Nothing was merged.",
            out,
        )
        self.assertEqual([(e["kind"], e["pr"], e.get("head")) for e in got], [("land", 12, BASE.HEAD)])

    def test_an_update_branch_conflict_is_explained_for_the_polled_head(self) -> None:
        gh = BASE.FakeGitHub(
            polls=[{"mergeStateStatus": "BEHIND", "headRefOid": BASE.NEW_HEAD}],
            updates=[{"error": "gh pr update-branch failed (exit 1): merge conflict between base and head"}],
        )
        code, out, got = self.run_job(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(self.asked[-1][1], BASE.NEW_HEAD)
        self.assertEqual(got[-1].get("head"), BASE.NEW_HEAD)

    def test_a_stop_that_is_no_conflict_writes_no_head(self) -> None:
        gh = BASE.FakeGitHub()
        gh.pr["state"] = "CLOSED"
        _, _, got = self.run_job(gh)
        self.assertEqual(self.asked, [])
        self.assertNotIn("head", got[-1])


if __name__ == "__main__":
    unittest.main()
