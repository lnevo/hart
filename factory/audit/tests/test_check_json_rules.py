from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo")
import check_json  # noqa: E402
import check_json_rules  # noqa: E402

MOVED = (
    "POINTS",
    "SET_BY_BUILD",
    "_anchor_rule",
    "_file_under",
    "_gallery_albums",
    "_item_rule",
    "_member_rule",
    "_no_build_attributes",
    "_no_window_keys",
    "_repo_path",
    "_site_path",
    "_taskbar_below_height",
    "_twice",
)


class Reexports(unittest.TestCase):
    def test_check_json_still_holds_every_moved_name(self) -> None:
        for name in MOVED:
            with self.subTest(name=name):
                self.assertIs(getattr(check_json, name), getattr(check_json_rules, name))


if __name__ == "__main__":
    unittest.main()
