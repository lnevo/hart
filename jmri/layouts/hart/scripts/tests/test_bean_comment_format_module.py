from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")
import bean_comment_format as BF  # noqa: E402
import check_bean_comments  # noqa: E402


class BeanCommentFormatTest(unittest.TestCase):
    def test_check_bean_comments_names_the_same_functions(self) -> None:
        for name in ("format_lcos_comment", "comment_from_port_ids", "set_comment", "child_text"):
            self.assertIs(getattr(check_bean_comments, name), getattr(BF, name), name)

    def test_head_user_names(self) -> None:
        self.assertEqual(BF.jmri_head_user_name("Mast 6LB", "T"), "Head 6LB Top")
        self.assertEqual(BF.jmri_head_user_name("Mast 6LB", "b"), "Head 6LB Bottom")
        self.assertEqual(BF.jmri_head_user_name("Mast 2R", ""), "Head 2R")

    def test_block_and_port_comments(self) -> None:
        self.assertEqual(BF.format_lcos_comment("Block 4-06"), "Node: 4 Block: 6")
        self.assertEqual(BF.format_lcos_comment("free text"), "free text")
        got = BF.comment_from_port_ids(["C4-OU2-1", "C4-OU2-2", "C4-OU3-1", "bad"], label="Signal", index=0)
        self.assertEqual(got, "Node: 4 Signal: 0 | OU: 2 Ports: 1,2 | OU: 3 Ports: 1")
        self.assertEqual(BF.comment_from_port_ids(["bad"]), "")

    def test_comment_and_user_name_in_a_bean_body(self) -> None:
        body = "<systemName>IS1</systemName>"
        named = BF.set_user_name(body, "A & B")
        self.assertEqual(BF.child_text(named, "userName"), "A &amp; B")
        self.assertEqual(BF.set_user_name(named, "C"), named)
        self.assertEqual(BF.child_text(BF.set_user_name(named, "C", replace=True), "userName"), "C")
        with_comment = BF.set_comment(named, "x")
        self.assertLess(with_comment.index("</userName>"), with_comment.index("<comment>x</comment>"))
        self.assertEqual(BF.child_text(BF.set_comment(with_comment, "y"), "comment"), "y")


if __name__ == "__main__":
    unittest.main()
