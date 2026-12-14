"""work_state.py, the reader orient, lanes and the portal render (wiki/projects/repo-trim.md, seam 1)."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import work_state as WS  # noqa: E402

NOW = datetime(2026, 12, 12, 8, 0).astimezone()
BODY = "Lane F1b of wiki/projects/repo-trim.md\n\nText."


def at(minutes: int) -> str:
    return (NOW - timedelta(minutes=minutes)).isoformat(timespec="seconds")


class PrLists(unittest.TestCase):
    def test_gh_list_is_one_argv_for_orient_and_lanes(self) -> None:
        self.assertEqual(
            WS.gh_list("open", 200, "number,files"),
            ["gh", "pr", "list", "--state", "open", "--limit", "200", "--json", "number,files"],
        )
        self.assertEqual(WS.gh_list("merged", 5)[-1], WS.PR_FIELDS)

    def test_pr_json_says_why_a_list_is_not_prs(self) -> None:
        self.assertEqual(WS.pr_json(""), [])
        self.assertEqual(WS.pr_json('[{"number": 1}]'), [{"number": 1}])
        self.assertEqual(WS.pr_json("{"), "gh pr list printed something that is not JSON")
        self.assertEqual(WS.pr_json('[{"title": "x"}]'), "gh pr list printed an unexpected shape")
        self.assertEqual(WS.read_prs(1, "", "a\nauth needed\n"), "gh pr list failed: auth needed")

    def test_a_closed_pr_names_no_lane(self) -> None:
        self.assertEqual(WS.listed_lane({"state": "OPEN", "body": BODY}), ("repo-trim", "F1b"))
        self.assertEqual(WS.listed_lane({"state": "MERGED", "body": BODY}), ("repo-trim", "F1b"))
        self.assertIsNone(WS.listed_lane({"state": "CLOSED", "body": BODY}))
        self.assertEqual(WS.pr_lane({"body": BODY}), ("repo-trim", "F1b"))


class LaneIds(unittest.TestCase):
    def test_an_id_of_capitals_only_is_a_lane(self) -> None:
        # why: ci-repeat-work's lanes E, SW and D were filed as "U-<pr> of unowned" (#2625)
        for body, want in (
            ("Lane E of wiki/projects/ci-repeat-work.md\n\nBrief: x", ("ci-repeat-work", "E")),
            ("Lane SW of wiki/projects/ci-repeat-work.md", ("ci-repeat-work", "SW")),
            ("Lane D of ci-repeat-work.", ("ci-repeat-work", "D")),
            ("Lane G3 of wiki/projects/ci-repeat-work.md", ("ci-repeat-work", "G3")),
            ("Lane: ci-repeat-work SW\n", ("ci-repeat-work", "SW")),
        ):
            self.assertEqual(WS.pr_lane({"body": body}), want, body)
        for body in (
            "Lane The of wiki/projects/ci-repeat-work.md",
            "Lane Done of wiki/projects/ci-repeat-work.md",
            "Lane ABCDE of wiki/projects/ci-repeat-work.md",
            "Lane e of wiki/projects/ci-repeat-work.md",
            "Lane changes of the plan",
        ):
            self.assertIsNone(WS.pr_lane({"body": body}), body)

    def test_a_page_row_of_capitals_only_is_a_lane_and_a_word_is_not(self) -> None:
        table = "## Lanes\n\n| Lane | What |\n|---|---|\n| E | a |\n| SW | b |\n| D | c |\n| Done | d |\n| x | f |\n"
        self.assertEqual(WS.page_lane_ids(table), {"e", "sw", "d"})


class Times(unittest.TestCase):
    def test_github_and_event_times(self) -> None:
        self.assertEqual(WS.gh_time("2026-12-12T13:00:00Z"), datetime.fromisoformat("2026-12-12T13:00:00+00:00"))
        self.assertIsNone(WS.gh_time("None"))
        self.assertEqual(WS.event_at({"at": NOW.isoformat()}), NOW)
        self.assertIsNone(WS.event_at({}))


class LaneStates(unittest.TestCase):
    def test_a_build_note_starts_a_lane_and_its_merged_pr_ends_it(self) -> None:
        note = {"kind": "note", "at": at(30), "project": "repo-trim", "lane": "F1b", "eta": "09:00", "worktree": "w"}
        got = WS.lane_states([], [note], NOW)
        self.assertEqual([(ln.id, ln.state, ln.eta) for ln in got["repo-trim"]], [("F1b", "running", "09:00")])
        pr = {"number": 7, "state": "MERGED", "body": BODY, "mergedAt": "2026-12-12T12:50:00Z", "headRefName": "b"}
        got = WS.lane_states([pr], [note], NOW)
        self.assertEqual([(ln.state, ln.prs) for ln in got["repo-trim"]], [("merged", [7])])

    def test_an_ended_worktree_event_drops_a_lane_with_no_pr(self) -> None:
        start = {"kind": "worktree", "at": at(20), "project": "repo-trim", "lane": "F1b", "branch": "b"}
        end = {"kind": "worktree", "at": at(10), "branch": "b", "status": "done"}
        self.assertEqual(WS.lane_states([], [start], NOW)["repo-trim"][0].state, "running")
        self.assertEqual(WS.lane_states([], [start, end], NOW), {})


if __name__ == "__main__":
    unittest.main()
