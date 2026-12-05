"""wiki/decisions/ADR-042-strict-off-main-push-run-watched.md"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


T = load(Path(__file__).with_name("test_ready.py"), "hart_test_ready_base_own")
R, sh = T.R, T.sh
ReadyCase: Any = T.ReadyCase
BRANCH = "agent/claude/topic"


class OwnRemote(ReadyCase):
    def update_branch(self, name: str, text: str) -> str:
        self.main_commit(name, text)
        other = self.tmp / "updater"
        sh("git", "clone", "-q", "-b", BRANCH, str(self.tmp / "origin.git"), str(other), cwd=self.tmp)
        self.configure(other)
        sh("git", "merge", "-q", "--no-edit", "origin/main", cwd=other)
        sh("git", "push", "-q", "origin", BRANCH, cwd=other)
        return sh("git", "rev-parse", "HEAD", cwd=other)

    def origin_tip(self) -> str:
        return sh("git", "ls-remote", "origin", f"refs/heads/{BRANCH}", cwd=self.wt).split()[0]

    def test_a_later_ready_takes_the_updated_tip_and_pushes_without_force(self) -> None:
        self.change()
        self.ship()
        updated = self.update_branch("b.txt", "b2\n")
        self.change(text="again\n")
        shipped = self.ship(msg="fix: a again")
        self.assertEqual(shipped.head, self.origin_tip())
        self.assertEqual(
            0,
            R.subprocess.run(["git", "merge-base", "--is-ancestor", updated, "HEAD"], cwd=self.wt).returncode,
            "the update-branch merge is kept",
        )
        self.assertEqual("b2", (self.wt / "b.txt").read_text().strip())

    def test_no_local_commits_is_a_fast_forward(self) -> None:
        self.change()
        self.ship()
        updated = self.update_branch("b.txt", "b2\n")
        said: list[str] = []
        R.catch_up_own_branch(self.wt, BRANCH, said.append)
        self.assertEqual(updated, sh("git", "rev-parse", "HEAD", cwd=self.wt))
        self.assertIn("merging them first", said[0])

    def test_a_tip_object_not_yet_fetched_is_fetched_then_merged(self) -> None:
        self.change()
        self.ship()
        updated = self.update_branch("b.txt", "b2\n")
        absent = R.subprocess.run(["git", "cat-file", "-e", updated], cwd=self.wt, capture_output=True)
        self.assertNotEqual(0, absent.returncode, "the updated tip is only on origin")
        R.catch_up_own_branch(self.wt, BRANCH, lambda text: None)
        self.assertEqual(updated, sh("git", "rev-parse", "HEAD", cwd=self.wt))

    def test_origin_moving_before_the_push_says_run_make_ready_again(self) -> None:
        self.change()
        self.ship()
        self.update_branch("b.txt", "b2\n")
        before = self.origin_tip()
        with self.assertRaisesRegex(
            R.ReadyError, rf"origin/{BRANCH} moved \(make land updated it\?\): run make ready again"
        ):
            R.push(self.wt, BRANCH)
        self.assertEqual(before, self.origin_tip(), "nothing pushed")

    def test_a_branch_not_on_origin_or_already_in_head_is_left_alone(self) -> None:
        said: list[str] = []
        R.catch_up_own_branch(self.wt, BRANCH, said.append)
        self.change()
        self.ship()
        R.catch_up_own_branch(self.wt, BRANCH, said.append)
        self.assertEqual([], said)

    def test_a_conflict_with_the_remote_tip_aborts_and_stops(self) -> None:
        self.change()
        self.ship()
        self.update_branch("b.txt", "b2\n")
        self.change("b.txt", "mine\n")
        with self.assertRaisesRegex(
            R.ReadyError, f"merging origin/{BRANCH} failed and was aborted; conflicts in: b.txt"
        ):
            self.ship(files=("b.txt",), msg="fix: b")
        self.assertFalse((Path(sh("git", "rev-parse", "--git-dir", cwd=self.wt)) / "MERGE_HEAD").exists())


if __name__ == "__main__":
    unittest.main()
