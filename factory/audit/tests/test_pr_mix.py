"""make land's mixing rule: wiki/projects/process-reset.md, P-L35."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import pr_mix  # noqa: E402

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


class Mixed(unittest.TestCase):
    def test_a_commit_on_another_open_pr_is_named(self) -> None:
        listing = json.dumps([pr(1, (A, "one"), (B, "two")), pr(2, (B, "two")), pr(3, (C, "three"))])
        self.assertEqual(pr_mix.mixed(1, listing, ()), [f"{B[:12]} two (also on PR #2)"])

    def test_a_bot_pr_and_a_merge_from_main_do_not_count(self) -> None:
        listing = json.dumps(
            [
                pr(1, (A, "one"), (B, "Merge origin/main")),
                pr(2, (A, "one"), login="dependabot[bot]"),
                pr(3, (B, "Merge origin/main")),
            ]
        )
        self.assertEqual(pr_mix.mixed(1, listing, {"dependabot[bot]"}), [])

    def test_a_pr_not_listed_or_a_bad_listing_is_an_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "does not list PR #9"):
            pr_mix.mixed(9, json.dumps([pr(1)]), ())
        with self.assertRaisesRegex(ValueError, "gh pr list gave no PR list"):
            pr_mix.mixed(1, "not json", ())


if __name__ == "__main__":
    unittest.main()
