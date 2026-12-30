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


class BeanCommentFormatTest(unittest.TestCase):
    def test_head_user_names(self) -> None:
        self.assertEqual(BF.jmri_head_user_name("Mast 6LB", "T"), "Head 6LB Top")
        self.assertEqual(BF.jmri_head_user_name("Mast 6LB", "b"), "Head 6LB Bottom")
        self.assertEqual(BF.jmri_head_user_name("Mast 2R", ""), "Head 2R")

    def test_port_comments(self) -> None:
        got = BF.comment_from_port_ids(["C4-OU2-1", "C4-OU2-2", "C4-OU3-1", "bad"], label="Signal", index=0)
        self.assertEqual(got, "Node: 4 Signal: 0 | OU: 2 Ports: 1,2 | OU: 3 Ports: 1")
        self.assertEqual(BF.comment_from_port_ids(["bad"]), "")


if __name__ == "__main__":
    unittest.main()
