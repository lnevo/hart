"""make land's mixing rule: wiki/projects/process-reset.md, P-L35."""

from __future__ import annotations

import json
import sys
import unittest
from collections.abc import Callable, Collection
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

import importlib.util  # noqa: E402

# why: land_case.py swaps the shared pr_mix module's run_git for an offline one; this copy keeps the real one
_SPEC = importlib.util.spec_from_file_location("pr_mix_under_test", hartlib.root.REPO_ROOT / "factory/agent/pr_mix.py")
assert _SPEC and _SPEC.loader
pr_mix = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pr_mix)

A, B, C = "a" * 40, "b" * 40, "c" * 40


def pr(number: int, *commits: tuple[str, str], login: str = "someone") -> dict:
    return {
        "number": number,
        "author": {"login": login},
        "commits": [{"oid": o, "messageHeadline": m} for o, m in commits],
    }


class Commits(unittest.TestCase):
    def test_merges_from_main_are_left_out(self) -> None:
        got = pr_mix.commits(
            pr(1, (A, "fix a"), (B, "Merge branch 'main' into x"), (C, "Merge remote-tracking branch 'origin/main'"))
        )
        self.assertEqual(got, {A: "fix a"})

    def test_a_commit_that_is_not_an_object_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "PR #7: a commit gh listed is not an object"):
            pr_mix.commits({"number": 7, "commits": ["x"]})


class FakeGit:
    def __init__(self, main: frozenset[str] = frozenset(), fetch: int = 0, ancestry: int | None = None) -> None:
        self.main, self.fetch, self.ancestry = main, fetch, ancestry
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> int:
        self.calls.append(args)
        if args[0] == "fetch":
            return self.fetch
        if args[0] == "cat-file":
            return 0 if args[2].removesuffix("^{commit}") in self.main | {D} else 128
        if self.ancestry is not None:
            return self.ancestry
        return 0 if args[2] in self.main else 1


D = "d" * 40


def mixed(
    number: int, listing: str, bots: Collection[str] = (), git: Callable[[list[str]], int] | None = None
) -> tuple[list[str], list[str]]:
    said: list[str] = []
    return pr_mix.mixed(number, listing, bots, git or FakeGit(), said.append), said


class Mixed(unittest.TestCase):
    def test_a_commit_on_another_open_pr_is_named(self) -> None:
        listing = json.dumps([pr(1, (A, "one"), (B, "two")), pr(2, (B, "two")), pr(3, (C, "three"))])
        self.assertEqual(mixed(1, listing), ([f"{B[:12]} two (also on PR #2)"], []))

    def test_a_bot_pr_and_a_merge_from_main_do_not_count(self) -> None:
        listing = json.dumps(
            [
                pr(1, (A, "one"), (B, "Merge origin/main")),
                pr(2, (A, "one"), login="dependabot[bot]"),
                pr(3, (B, "Merge origin/main")),
            ]
        )
        git = FakeGit()
        self.assertEqual(mixed(1, listing, {"dependabot[bot]"}, git), ([], []))
        self.assertEqual(git.calls, [], "nothing shared: no fetch")

    def test_a_pr_not_listed_or_a_bad_listing_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "does not list PR #9"):
            mixed(9, json.dumps([pr(1)]))
        with self.assertRaisesRegex(ValueError, "gh pr list gave no PR list"):
            mixed(1, "not json")


class StaleBase(unittest.TestCase):
    LISTING = json.dumps([pr(2151, (A, "pmr-l3"), (B, "pr 2150 fix")), pr(2153, (C, "pmr-l2"), (B, "pr 2150 fix"))])

    def test_two_prs_that_merged_the_same_main_are_not_mixed(self) -> None:
        git = FakeGit(main=frozenset({B}))
        self.assertEqual(mixed(2151, self.LISTING, git=git), ([], []))
        self.assertEqual(git.calls[0], ["fetch", "--quiet", "origin", "main"])
        self.assertIn(["merge-base", "--is-ancestor", B, "origin/main"], git.calls)

    def test_a_shared_commit_not_on_main_is_still_mixed(self) -> None:
        listing = json.dumps([pr(1, (A, "one"), (B, "main"), (D, "shared")), pr(2, (B, "main"), (D, "shared"))])
        got, said = mixed(1, listing, git=FakeGit(main=frozenset({B})))
        self.assertEqual((got, said), ([f"{D[:12]} shared (also on PR #2)"], []))

    def test_a_commit_this_clone_lacks_is_counted_without_asking_ancestry(self) -> None:
        listing = json.dumps([pr(1, (C, "unfetched")), pr(2, (C, "unfetched"))])
        git = FakeGit()
        self.assertEqual(mixed(1, listing, git=git), ([f"{C[:12]} unfetched (also on PR #2)"], []))
        self.assertFalse([a for a in git.calls if a[0] == "merge-base"])

    def test_a_failed_fetch_says_so_and_counts_every_shared_commit(self) -> None:
        got, said = mixed(2151, self.LISTING, git=FakeGit(main=frozenset({B}), fetch=1))
        self.assertEqual(got, [f"{B[:12]} pr 2150 fix (also on PR #2153)"])
        self.assertEqual(len(said), 1)
        self.assertIn("git fetch origin main failed", said[0])

    def test_a_failed_ancestry_check_says_so_and_counts_the_commit(self) -> None:
        got, said = mixed(2151, self.LISTING, git=FakeGit(main=frozenset({B}), ancestry=128))
        self.assertEqual(got, [f"{B[:12]} pr 2150 fix (also on PR #2153)"])
        self.assertEqual(len(said), 1)
        self.assertIn(f"could not tell whether {B[:12]} is on main (exit 128)", said[0])

    def test_git_that_cannot_run_is_a_failed_fetch(self) -> None:
        with mock.patch.object(pr_mix.subprocess, "run", side_effect=OSError("no git")):
            self.assertEqual(pr_mix.run_git(["fetch"]), -1)
        got, said = mixed(2151, self.LISTING, git=lambda args: -1)
        self.assertEqual(len(got), 1)
        self.assertIn("git fetch origin main failed", said[0])


if __name__ == "__main__":
    unittest.main()
