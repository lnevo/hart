from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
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
BRANCH = "agent/claude/topic"


def setUpModule() -> None:
    BASE.setUpModule()


def tearDownModule() -> None:
    BASE.tearDownModule()


def sh(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Explain(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        origin, self.up, self.repo = self.tmp / "origin.git", self.tmp / "up", self.tmp / "repo"
        sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=self.tmp)
        sh("git", "clone", "-q", str(origin), str(self.up), cwd=self.tmp)
        self.configure(self.up)
        sh("git", "checkout", "-q", "-b", "main", cwd=self.up)
        for i in range(8):
            (self.up / f"f{i}.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
        sh("git", "add", ".", cwd=self.up)
        sh("git", "commit", "-q", "-m", "base", cwd=self.up)
        sh("git", "push", "-q", "-u", "origin", "main", cwd=self.up)
        sh("git", "checkout", "-q", "-b", BRANCH, cwd=self.up)
        sh("git", "clone", "-q", str(origin), str(self.repo), cwd=self.tmp)

    @staticmethod
    def configure(repo: Path) -> None:
        sh("git", "config", "user.email", "t@example.invalid", cwd=repo)
        sh("git", "config", "user.name", "t", cwd=repo)

    def change(self, branch: str, files: range, text: str) -> str:
        sh("git", "checkout", "-q", branch, cwd=self.up)
        for i in files:
            (self.up / f"f{i}.txt").write_text(f"one\n{text}\nthree\n", encoding="utf-8")
        sh("git", "commit", "-q", "-am", f"{branch}: {text}", cwd=self.up)
        sh("git", "push", "-q", "origin", branch, cwd=self.up)
        return sh("git", "rev-parse", "HEAD", cwd=self.up)

    def explain(self, head: str) -> str:
        return CONFLICT.explain(BRANCH, head, 12, CONFLICT.git_in(self.repo))

    def test_a_real_conflict_names_the_files_and_the_worktree_that_fixes_it(self) -> None:
        head = self.change(BRANCH, range(1), "branch")
        self.change("main", range(1), "main")
        wt = self.tmp / "wt"
        sh("git", "fetch", "-q", "origin", cwd=self.repo)
        sh("git", "worktree", "add", "-q", "-b", BRANCH, str(wt), f"origin/{BRANCH}", cwd=self.repo)
        got = self.explain(head)
        main = sh("git", "rev-parse", "origin/main", cwd=self.repo)
        self.assertEqual(
            got,
            f"; 1 file(s) conflict with origin/main at {main[:12]}: f0.txt. in {wt}: make sync-main, "
            "edit those files, make sync-main CONTINUE=1, then make ready",
        )

    def test_a_clean_local_merge_says_githubs_answer_is_stale(self) -> None:
        head = self.change(BRANCH, range(1), "branch")
        self.change("main", range(1, 2), "main")
        got = self.explain(head)
        self.assertIn(f"a local merge of {head[:12]} with origin/main at", got)
        self.assertIn("is clean, so GitHub's answer is stale or main moved: make land PR=12 again", got)

    def test_without_a_worktree_on_the_branch_it_says_how_to_make_one(self) -> None:
        head = self.change(BRANCH, range(1), "branch")
        self.change("main", range(1), "main")
        self.assertIn(
            f"in a worktree on {BRANCH} (make wt TOPIC=<topic>, then git switch {BRANCH})", self.explain(head)
        )

    def test_many_files_are_counted_past_the_first_six(self) -> None:
        head = self.change(BRANCH, range(8), "branch")
        self.change("main", range(8), "main")
        got = self.explain(head)
        self.assertIn("8 file(s) conflict", got)
        self.assertIn("f0.txt, f1.txt, f2.txt, f3.txt, f4.txt, f5.txt and 2 more.", got)

    def test_a_branch_gone_from_origin_still_reads_the_new_main(self) -> None:
        head = self.change(BRANCH, range(1), "branch")
        sh("git", "fetch", "-q", "origin", cwd=self.repo)
        sh("git", "push", "-q", "origin", "--delete", BRANCH, cwd=self.up)
        self.change("main", range(1), "main")
        got = self.explain(head)
        self.assertIn("1 file(s) conflict with origin/main", got)
        self.assertNotIn("is clean", got)

    def test_a_main_fetch_that_fails_gives_no_text(self) -> None:
        head = self.change(BRANCH, range(1), "branch")
        sh("git", "fetch", "-q", "origin", cwd=self.repo)
        sh("git", "remote", "set-url", "origin", str(self.tmp / "gone.git"), cwd=self.repo)
        self.assertEqual(self.explain(head), "")

    def test_a_head_git_does_not_have_gives_no_text(self) -> None:
        self.change(BRANCH, range(1), "branch")
        self.assertEqual(self.explain("f" * 40), "")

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
