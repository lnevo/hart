from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import land  # noqa: E402
import land_wait  # noqa: E402
import pr_watch  # noqa: E402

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


def view(state: str = "OPEN", merge: str = "", rollup: list[dict[str, str]] | None = None) -> str:
    commit = {"oid": merge} if merge else None
    return json.dumps({"state": state, "isDraft": True, "mergeCommit": commit, "statusCheckRollup": rollup or []})


class WatchWithoutAJob(unittest.TestCase):
    def run_watch(self, views: list[str]) -> tuple[int, list[str], list[float]]:
        calls, naps, lines = list(views), list[float](), list[str]()

        def gh(args: list[str]) -> str:
            self.assertEqual(args[:2], ["pr", "view"])
            return calls.pop(0)

        code = pr_watch.watch(7, gh, sleep=naps.append, poll=1, say=lines.append)
        return code, lines, naps

    def test_merged(self) -> None:
        code, lines, naps = self.run_watch([view(), view(), view("MERGED", SHA)])
        self.assertEqual((code, lines[-1]), (0, f"#7 merged {SHA}"))
        self.assertEqual(len(lines), 2, "one progress line, not one per read")
        self.assertTrue(all(n >= 30 for n in naps), "never reads faster than 30 s")

    def test_closed_unmerged(self) -> None:
        code, lines, _ = self.run_watch([view(), view("CLOSED")])
        self.assertEqual((code, lines[-1]), (1, "#7 closed unmerged"))

    def test_checks_failed_on_a_draft(self) -> None:
        bad = [{"name": "check", "status": "COMPLETED", "conclusion": "FAILURE", "completedAt": "2"}]
        old = [{"name": "check", "status": "COMPLETED", "conclusion": "FAILURE", "completedAt": "1"}]
        good = [{"name": "check", "status": "COMPLETED", "conclusion": "SUCCESS", "completedAt": "3"}]
        code, lines, _ = self.run_watch([view(rollup=bad)])
        self.assertEqual((code, lines[-1]), (3, "#7 checks failed: check"))
        code, _, _ = self.run_watch([view(rollup=old + good), view("MERGED", SHA)])
        self.assertEqual(code, 0, "a later passing run replaces the failed one")

    def test_unreadable_github_gives_up(self) -> None:
        def gh(args: list[str]) -> str:
            raise RuntimeError("no network")

        lines: list[str] = []
        self.assertEqual(pr_watch.watch(7, gh, sleep=lambda s: None, say=lines.append), 5)
        self.assertIn("unwatched", lines[-1])

    def test_land_wait_falls_back_to_it_with_no_job(self) -> None:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(land.pr_watch, "watch", return_value=0) as w:
            self.assertEqual(land.wait(7, Path(d), sleep=lambda s: None), 0)
        w.assert_called_once()


class LandUsesTheseNames(unittest.TestCase):
    def test_land_raises_and_exits_with_land_wait_names(self) -> None:
        self.assertIs(land.LandError, land_wait.LandError)
        self.assertIs(land.Refused, land_wait.Refused)
        self.assertTrue(issubclass(land.Lander, land_wait.Waits))
        self.assertEqual((land.MAIN_RED_EXIT, land.UNWATCHED_EXIT), (4, 5))


if __name__ == "__main__":
    unittest.main()
