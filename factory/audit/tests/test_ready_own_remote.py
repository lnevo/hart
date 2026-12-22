from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import BRANCH, R, ReadyCase, sh  # noqa: E402


class OwnRemote(ReadyCase):
    def catch_up(self) -> list[str]:
        said: list[str] = []
        R.catch_up_own_branch(self.wt, BRANCH, said.append)
        return said

    def update_branch(self) -> str:
        # why: gh pr update-branch merges main on GitHub, so the new tip is an object only origin has
        self.main_commit("b.txt", "b2\n")
        other = self.tmp / "updater"
        sh("git", "clone", "-q", "--template=", "-b", BRANCH, str(self.tmp / "origin.git"), str(other), cwd=self.tmp)
        who = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
        sh("git", *who, "merge", "-q", "--no-edit", "origin/main", cwd=other)
        sh("git", "push", "-q", "origin", BRANCH, cwd=other)
        return sh("git", "rev-parse", "HEAD", cwd=other)

    def test_origins_newer_tip_is_merged_then_pushed_without_force(self) -> None:
        self.assertEqual([], self.catch_up(), "not on origin yet")
        self.commit(push=BRANCH)
        self.assertEqual([], self.catch_up(), "already in HEAD")
        updated = self.update_branch()
        self.commit(text="again\n")
        with self.assertRaisesRegex(R.ReadyError, rf"origin/{BRANCH} moved .*: run make ready again"):
            R.push(self.wt, BRANCH)
        self.assertEqual(updated, self.on_origin(), "nothing pushed")
        self.assertEqual(1, len(self.catch_up()))
        self.assertEqual(updated, self.head("HEAD^2"), "the update-branch merge is kept")
        R.push(self.wt, BRANCH)
        self.assertEqual(self.head(), self.on_origin())

    def test_a_conflict_with_origins_tip_aborts_and_stops(self) -> None:
        self.commit(push=BRANCH)
        self.update_branch()
        mine = self.commit("b.txt", "mine\n")
        with self.assertRaisesRegex(R.ReadyError, f"merging origin/{BRANCH} failed .* conflicts in: b.txt"):
            self.catch_up()
        self.assertEqual((mine, ""), (self.head(), sh("git", "status", "--porcelain", cwd=self.wt)))


if __name__ == "__main__":
    unittest.main()
