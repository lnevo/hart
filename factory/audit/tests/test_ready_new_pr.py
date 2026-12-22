from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import BRANCH, R, ReadyCase, sh  # noqa: E402

SECOND = "agent/claude/second"


class NewPrCase(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        self.gh.made = True  # why: PR #7 is open for the worktree's branch
        self.first = self.commit(push=BRANCH)
        sh("git", "fetch", "-q", "origin", cwd=self.wt)
        self.change("b.txt", "second\n")

    def second(self, topic: str = "second", new_pr: bool = True, files: tuple[str, ...] = ("b.txt",)) -> Any:
        req = R.Request(files, "fix: b", "", "Second.", topic=topic, new_pr=new_pr)
        return R.shipping_branch(self.wt, self.tools(), req, BRANCH)

    def base(self) -> str:
        return str(R.pr_base(self.wt, SECOND, lambda _text: None))

    def merge_first_into_main(self) -> None:
        sh("git", "push", "-q", "origin", f"{self.first}:refs/heads/main", cwd=self.wt)
        sh("git", "fetch", "-q", "origin", cwd=self.wt)


class Refuses(NewPrCase):
    def test_a_second_topic_needs_new_pr_its_own_name_and_a_clean_tree(self) -> None:
        sh("git", "push", "-q", "origin", "HEAD:refs/heads/agent/claude/taken", cwd=self.wt)
        for want, over in (
            (r"already has PR #7; to open another PR add NEW_PR=1 \(stacked on #7\)", {"new_pr": False}),
            ("NEW_PR=1 needs a different TOPIC", {"topic": "topic"}),
            ("agent/claude/taken already exists", {"topic": "taken"}),
            ("clean tree but for FILES; also changed: b.txt", {"files": ("c.txt",)}),
        ):
            with self.subTest(over=over), self.assertRaisesRegex(R.ReadyError, want):
                self.second(**over)
        with self.assertRaisesRegex(R.ReadyError, "NEW_PR=1 needs TOPIC="):
            R.start_branch(self.wt, self.tools(), R.Request((), "m", new_pr=True))
        self.assertEqual(BRANCH, sh("git", "branch", "--show-current", cwd=self.wt))
        self.assertEqual(BRANCH, self.second(topic="topic", new_pr=False), "the open PR's own topic adds to it")

    def test_a_pr_head_this_worktree_lacks_is_not_stacked_on(self) -> None:
        sh("git", "reset", "-q", "--hard", "origin/main", cwd=self.wt)
        self.change("b.txt", "second\n")
        with self.assertRaisesRegex(R.ReadyError, "holds commits HEAD lacks"):
            self.second()


class Stacks(NewPrCase):
    def test_a_new_branch_stacks_on_the_open_pr_until_that_pr_merges(self) -> None:
        self.assertEqual(SECOND, self.second())
        self.assertEqual(SECOND, sh("git", "branch", "--show-current", cwd=self.wt))
        self.assertEqual((self.first, self.first), (self.head(BRANCH), self.on_origin()), "PR #7 is left as it was")
        self.assertEqual(BRANCH, self.base())
        self.merge_first_into_main()
        self.assertEqual(("main", "main"), (self.base(), R.kept_base(self.wt, SECOND)))

    def test_a_kept_base_gone_from_origin_gives_a_pr_on_main(self) -> None:
        self.second()
        sh("git", "push", "-q", "origin", "--delete", BRANCH, cwd=self.main)
        self.assertEqual("main", self.base())

    def test_a_first_pr_in_main_or_none_open_gives_a_pr_on_main(self) -> None:
        self.merge_first_into_main()
        self.second()
        self.assertEqual("main", R.kept_base(self.wt, SECOND))
        sh("git", "switch", "-q", BRANCH, cwd=self.wt)
        self.gh.made = False
        self.second("third")
        self.assertEqual("main", R.kept_base(self.wt, "agent/claude/third"))


if __name__ == "__main__":
    unittest.main()
