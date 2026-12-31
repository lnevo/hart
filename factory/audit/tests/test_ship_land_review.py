# why: when a PR on a risky path has its high review (factory/ship_merge.py)

from __future__ import annotations

import unittest

from repo_template import git_in as git
from ship_land_case import HOOK, HOOK_TEXT, MERGE, PULL, SHA, LandCase, raw


class LandReview(LandCase):
    def test_risky_path_without_a_high_review_line_is_refused(self) -> None:
        head = self.elsewhere(PULL, HOOK, "new\n")
        moved = (raw("factory/x_guard.py", old=HOOK), "www/a.html")
        self.refused(*moved, text=f"risky path(s) {HOOK} and its description has no review line")
        for body in (
            f"Reviewed: low review in the lane workflow at {head}, 0 finding(s)", f"Reviewed: high {head}",
            f"Reviewed: high {head}, no findings", f"Reviewed: 3 findings, high {head}",
            f"Not Reviewed: high {head}, 3 findings", f"Reviewed: high {head}\n3 findings",
        ):  # fmt: skip
            with self.subTest(body=body):
                self.refused(*moved, body=body, headRefOid=head, text=MERGE.REVIEWED_EXAMPLE.format(head[:12]))

    def test_risky_path_with_a_high_review_line_lands(self) -> None:
        head = self.elsewhere(PULL, HOOK, "new\n")
        lane = f"Reviewed: high review in the lane workflow at {head}, 0 finding(s): 0 confirmed"
        for line in (MERGE.REVIEWED_EXAMPLE.format(head[:12]), lane):
            with self.subTest(line=line):
                self.lands(HOOK, headRefOid=head, body=f"Lane: W1c of rerail\r\n\r\n{line}\r\n")

    def test_a_risky_change_after_the_reviewed_commit_is_refused_until_the_line_names_it(self) -> None:
        first = self.elsewhere(PULL, HOOK, "if a:\n    b()\nc()\n")
        old, late = MERGE.REVIEWED_EXAMPLE.format(first), f"changed after the reviewed commit {first}"
        self.lands(HOOK, "a.txt", body=old, headRefOid=self.elsewhere(PULL, "a.txt", "not risky\n"))
        head = self.elsewhere(PULL, HOOK, "if a:\n    b()\n    c()\n")
        self.refused(HOOK, body=old, headRefOid=head, text=f"{HOOK} {late}")
        self.lands(HOOK, body=f"{old}\n\n{MERGE.REVIEWED_EXAMPLE.format(head)}", headRefOid=head)
        added = self.elsewhere(PULL, ".claude/hooks/new.py", "new\n")
        text = f".claude/hooks/new.py changed after the reviewed commit {head}"
        self.refused(HOOK, body=MERGE.REVIEWED_EXAMPLE.format(head), headRefOid=added, text=text)

    def test_a_merge_of_main_alone_keeps_the_review_and_a_conflict_settled_by_hand_does_not(self) -> None:
        reviewed = self.elsewhere(PULL, HOOK, HOOK_TEXT.replace("line 0\n", "ours\n"))
        body = MERGE.REVIEWED_EXAMPLE.format(reviewed)
        self.elsewhere("refs/heads/main", HOOK, HOOK_TEXT.replace("line 19\n", "main's\n"))
        self.elsewhere("refs/heads/main", ".claude/hooks/other.py", "main's\n")
        head = self.elsewhere(PULL, "", "", merge="refs/heads/main")
        self.assertIn("main's", git(self.root / "other", "show", f"{head}:{HOOK}"))
        self.lands(HOOK, body=body, headRefOid=head)
        self.elsewhere("refs/heads/main", HOOK, HOOK_TEXT.replace("line 0\n", "theirs\n"))
        head = self.elsewhere(PULL, HOOK, HOOK_TEXT.replace("line 0\n", "both\n"), merge="refs/heads/main")
        self.refused(HOOK, body=body, headRefOid=head, text=f"changed after the reviewed commit {reviewed}")

    def test_a_hook_deleted_on_main_and_kept_by_hand_is_refused(self) -> None:
        kept = HOOK_TEXT.replace("line 0\n", "ours\n")
        body = MERGE.REVIEWED_EXAMPLE.format(self.elsewhere(PULL, HOOK, kept))
        self.elsewhere("refs/heads/main", HOOK, None)
        head = self.elsewhere(PULL, HOOK, kept, merge="refs/heads/main")
        self.refused(HOOK, body=body, headRefOid=head, text=f"{HOOK} changed after the reviewed commit")

    def test_a_conflict_on_a_path_that_is_not_risky_keeps_the_review(self) -> None:
        self.elsewhere(PULL, HOOK, "new\n")
        body = MERGE.REVIEWED_EXAMPLE.format(self.elsewhere(PULL, "a.txt", "ours\n"))
        self.elsewhere("refs/heads/main", "a.txt", None)
        head = self.elsewhere(PULL, "a.txt", "ours\n", merge="refs/heads/main")
        self.lands(HOOK, "a.txt", body=body, headRefOid=head)

    def test_a_review_line_that_names_no_single_commit_is_refused(self) -> None:
        head = self.elsewhere(PULL, HOOK, "new\n")
        for named, text in (("no commit", "names 0 commits"), (f"{SHA}, {head}", "names 2 commits"), (SHA, "not a commit")):  # fmt: skip
            with self.subTest(named=named):
                self.refused(HOOK, body=MERGE.REVIEWED_EXAMPLE.format(named), headRefOid=head, text=text)

    def test_a_review_line_in_a_comment_a_code_block_or_a_quote_does_not_count(self) -> None:
        head = self.elsewhere(PULL, HOOK, "new\n")
        line = MERGE.REVIEWED_EXAMPLE.format(head)
        for body in (
            f"<!--\n{line}\n-->", f"<!-- open\n{line}", f"```\n{line}\n```", f"~~~~ text\n~~~\n{line}\n~~~~",
            f"````\n```\n{line}\n````", f"```\n{line}", f"- ```\n  {line}\n  ```", f"    {line}", f"\t{line}",
            f"<pre>\n{line}\n</pre>", f"> {line}", f"> said\n{line}",
        ):  # fmt: skip
            with self.subTest(body=body):
                self.refused(HOOK, body=body, headRefOid=head, text="its description has no review line")
        around = f"<!-- a -->\n```\ncode\n```\n> said\n\n{line}\n<!-- b -->"
        self.lands(HOOK, body=around, headRefOid=head)


if __name__ == "__main__":
    unittest.main()
