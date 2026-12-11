from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import land  # noqa: E402
import land_wait  # noqa: E402

SHA = "d" * 40


class MergedOid(unittest.TestCase):
    def test_merged_with_full_sha(self) -> None:
        self.assertEqual(land_wait.merged_oid({"state": "MERGED", "mergeCommit": {"oid": SHA}}), SHA)

    def test_open_or_short_sha_is_empty(self) -> None:
        self.assertEqual(land_wait.merged_oid({"state": "OPEN", "mergeCommit": {"oid": SHA}}), "")
        self.assertEqual(land_wait.merged_oid({"state": "MERGED", "mergeCommit": {"oid": "abc"}}), "")
        self.assertEqual(land_wait.merged_oid(None), "")


class CheckState(unittest.TestCase):
    def test_newest_check_run_wins(self) -> None:
        pr = {
            "statusCheckRollup": [
                {"name": "check", "status": "completed", "conclusion": "failure", "completedAt": "2026-01-01"},
                {"name": "check", "status": "in_progress", "startedAt": "2026-01-02"},
                {"name": "other", "status": "completed", "conclusion": "success", "completedAt": "2026-01-03"},
            ]
        }
        self.assertEqual(land_wait.check_state(pr), ("IN_PROGRESS", ""))

    def test_no_check_run(self) -> None:
        self.assertEqual(land_wait.check_state({}), ("", ""))


class LandUsesTheseNames(unittest.TestCase):
    def test_land_raises_and_exits_with_land_wait_names(self) -> None:
        self.assertIs(land.LandError, land_wait.LandError)
        self.assertIs(land.Refused, land_wait.Refused)
        self.assertTrue(issubclass(land.Lander, land_wait.Waits))
        self.assertEqual((land.MAIN_RED_EXIT, land.UNWATCHED_EXIT), (4, 5))


if __name__ == "__main__":
    unittest.main()
