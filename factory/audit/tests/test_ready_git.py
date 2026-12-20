from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ready  # noqa: E402
import ready_git  # noqa: E402

MOVED = (
    "ATTRIBUTION_ENV",
    "ATTRIBUTION_FILE",
    "FORBIDDEN_PREFIX",
    "NO_CHANGE",
    "added_files",
    "branch_files",
    "catch_up_own_branch",
    "commit",
    "conflict_friction",
    "file_problem",
    "load_attribution",
    "main_checkout",
    "merge_main_if_needed",
    "merge_or_stop",
    "read_attribution",
    "stage_and_commit",
)


class Reexports(unittest.TestCase):
    def test_every_name_moved_to_ready_git_is_still_importable_from_ready(self) -> None:
        for name in MOVED:
            with self.subTest(name=name):
                self.assertIs(getattr(ready, name), getattr(ready_git, name))


if __name__ == "__main__":
    unittest.main()
