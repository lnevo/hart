"""Lanes F6 and F12 of wiki/projects/process-followups.md: make ready files a new PR's body under its project's lane."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import agent_outcomes as ao  # noqa: E402
import lanes  # noqa: E402
import ready_lane as RL  # noqa: E402
import ready_text as RT  # noqa: E402

ATTR = RT.Attribution(commit=(), pr=("attribution line",))
PAGE = "wiki/projects/process-followups.md"
TAKEOVER = "agent/claude/takeover-process-followups-20261211-084536"
ACTIVE = ("process-followups", "repo-trim", "pipeline-clarity", "platform-cleanup", "multi-lead")


def write_pages(root: Path, active: tuple[str, ...] = ACTIVE, done: tuple[str, ...] = ("ux-content",)) -> None:
    folder = root / "wiki/projects"
    folder.mkdir(parents=True, exist_ok=True)
    for slug in active:
        (folder / f"{slug}.md").write_text(f"# {slug}\n\nStatus: active\n")
    for slug in done:
        (folder / f"{slug}.md").write_text(f"# {slug}\n\nStatus: done (2026-12-11)\n")


class LaneCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        write_pages(self.root)

    def line(self, touched: list[str], branch: str = "agent/claude/topic", evs: list | None = None) -> str:
        return RL.project_lane_line(touched, branch, self.root, evs or [])

    def body_of(self, body: str, touched: list[str], branch: str = "agent/claude/pf-f6", before: str = "") -> str:
        req = RT.Request(("x",), "msg", body=body, lane_line=self.line(touched, branch))
        return RT.pr_body(req, "full", ATTR, before=before)


def wt_event(branch: str, project: str, lane: str = "", topic: str = "") -> dict[str, str]:
    return {
        "kind": "worktree",
        "branch": branch,
        "topic": topic or branch.rsplit("/", 1)[-1],
        "project": project,
        "lane": lane,
    }


class WorktreeEvent(LaneCase):
    def test_a_worktree_made_with_a_lane_gets_that_lane(self) -> None:
        evs = [wt_event("agent/claude/fix-x", "repo-trim", "R4")]
        self.assertEqual(self.line(["a.py"], "agent/claude/fix-x", evs), "Lane R4 of wiki/projects/repo-trim.md")

    def test_a_worktree_made_with_a_project_only_gets_p0(self) -> None:
        evs = [wt_event("agent/claude/fix-x", "repo-trim")]
        self.assertEqual(self.line(["a.py"], "agent/claude/fix-x", evs), "Lane P0 of wiki/projects/repo-trim.md")

    def test_the_event_wins_over_a_page_and_a_prefix(self) -> None:
        evs = [wt_event("agent/claude/pf-x", "repo-trim", "R4")]
        self.assertEqual(self.line([PAGE], "agent/claude/pf-x", evs), "Lane R4 of wiki/projects/repo-trim.md")

    def test_another_branchs_event_and_one_with_no_page_are_skipped(self) -> None:
        evs = [wt_event("agent/claude/other", "repo-trim", "R4"), wt_event("agent/claude/fix-x", "unowned", "U-9")]
        self.assertEqual(self.line(["a.py"], "agent/claude/fix-x", evs), "")


class TouchedPage(LaneCase):
    def test_a_page_only_pr_gets_the_p0_line(self) -> None:
        got = self.body_of("Record F6 as done.", [PAGE], "agent/claude/topic")
        self.assertTrue(got.startswith(f"Lane P0 of {PAGE}\n\nRecord F6 as done."), got)

    def test_a_page_with_code_files_gets_that_page(self) -> None:
        self.assertEqual(self.line([PAGE, "factory/agent/ready.py"]), f"Lane P0 of {PAGE}")

    def test_a_done_page_counts_as_a_close_project_pr(self) -> None:
        got = self.line(["wiki/projects/ux-content.md", "wiki/home.md"])
        self.assertEqual(got, "Lane P0 of wiki/projects/ux-content.md")

    def test_several_pages_take_the_branch_prefix_or_the_first(self) -> None:
        both = ["wiki/projects/repo-trim.md", PAGE]
        self.assertEqual(self.line(both, "agent/claude/rt-x"), "Lane P0 of wiki/projects/repo-trim.md")
        self.assertEqual(self.line(both, "agent/claude/ml-x"), f"Lane P0 of {PAGE}")
        self.assertEqual(self.line(both, "agent/claude/repo-trim-r5"), "Lane P0 of wiki/projects/repo-trim.md")
        self.assertEqual(self.line(both, "agent/claude/pc-x"), f"Lane P0 of {PAGE}")

    def test_the_p0_line_names_a_lane_and_page_lanes_py_reads(self) -> None:
        self.assertTrue(re.fullmatch(lanes.ID, RT.PAGE_LANE))
        self.assertEqual(lanes.pr_lane({"body": self.body_of("x", [PAGE])}), ("process-followups", "P0"))


class BranchPrefix(LaneCase):
    def test_a_slug_prefix(self) -> None:
        self.assertEqual(self.line(["a.py"], "agent/claude/repo-trim-r5"), "Lane P0 of wiki/projects/repo-trim.md")

    def test_an_initials_prefix(self) -> None:
        self.assertEqual(self.line(["a.py"], "agent/claude/pf-f12"), f"Lane P0 of {PAGE}")
        self.assertEqual(self.line(["a.py"], "agent/claude/ml-x"), "Lane P0 of wiki/projects/multi-lead.md")

    def test_initials_two_pages_share_are_skipped(self) -> None:
        self.assertEqual(RL.prefixes(["pipeline-clarity", "platform-cleanup"]).get("pc"), None)
        self.assertEqual(self.line(["a.py"], "agent/claude/pc-ax-lanes"), "")

    def test_a_done_page_gives_no_prefix(self) -> None:
        self.assertEqual(self.line(["a.py"], "agent/claude/uc-x"), "")

    def test_a_word_that_only_starts_like_a_prefix_is_no_match(self) -> None:
        self.assertEqual(self.line(["a.py"], "agent/claude/pfx-1"), "")
        self.assertEqual(self.line(["a.py"], "worktree-agent-pf-1"), "")

    def test_a_takeover_branch_gets_its_page(self) -> None:
        got = self.body_of("Takeover of the lead.", ["other.txt"], TAKEOVER)
        self.assertTrue(got.startswith(f"Lane P0 of {PAGE}\n\n"), got)


class ReusedTopic(LaneCase):
    def test_a_newer_event_without_a_project_clears_an_older_one(self) -> None:
        old = wt_event("agent/claude/fix-x", "repo-trim", "R4")
        new = wt_event("agent/claude/fix-x", "")
        self.assertEqual(self.line([], "agent/claude/fix-x", [old, new]), "")
        self.assertEqual(self.line([], "agent/claude/fix-x", [new, old]), "Lane R4 of wiki/projects/repo-trim.md")


class Unowned(LaneCase):
    def test_no_rule_adds_nothing_and_says_one_line(self) -> None:
        line = self.line(["factory/agent/ready.py"], "agent/claude/topic")
        self.assertEqual(line, "")
        self.assertTrue(
            self.body_of("Plain body.", ["factory/agent/ready.py"], "agent/claude/topic").startswith("Plain")
        )
        self.assertEqual(RL.unowned_note("Plain body.", line), RL.UNOWNED_NOTE)
        self.assertEqual(
            RL.UNOWNED_NOTE,
            "filed under Unowned; for project work, start the worktree with make wt PROJECT=<slug>, "
            "or begin the body with 'Lane <id> of wiki/projects/<slug>.md'",
        )

    def test_no_note_with_a_line_or_a_body_lane_line(self) -> None:
        self.assertEqual(RL.unowned_note("body", f"Lane P0 of {PAGE}"), "")
        self.assertEqual(RL.unowned_note("Lane F6 of wiki/projects/x.md\n\nbody", ""), "")


class KeptLines(LaneCase):
    def test_a_body_that_starts_with_a_lane_line_is_kept(self) -> None:
        for first in ("Lane F6 of wiki/projects/process-followups.md", "Lane: U-2078 of unowned"):
            with self.subTest(first=first):
                self.assertTrue(self.body_of(f"{first}\n\nbody", [PAGE]).startswith(first + "\n"))

    def test_a_takeover_body_keeps_its_own_line(self) -> None:
        own = f"Lane Takeover-20261211084536 of {PAGE}: a takes over as lead."
        self.assertTrue(self.body_of(own, [PAGE], TAKEOVER).startswith(own))

    def test_prose_that_starts_with_lane_still_gets_the_line(self) -> None:
        self.assertTrue(self.body_of("Lane-based rows move.", [PAGE]).startswith("Lane P0 of "))

    def test_an_update_to_an_open_pr_keeps_its_first_line(self) -> None:
        got = self.body_of("New text.", [PAGE], before="Old first line\n\n## Update x\n\n")
        self.assertTrue(got.startswith("Old first line\n"))
        self.assertNotIn("Lane P0", got)


def pr(number: int, body: str, merged: str) -> dict[str, object]:
    return {"number": number, "body": body, "mergedAt": merged, "closedAt": merged, "state": "MERGED"}


class PageLaneOutcomes(unittest.TestCase):
    def test_two_projects_p0_prs_are_not_a_reland(self) -> None:
        prs = [
            pr(1, "Lane P0 of wiki/projects/repo-trim.md", "2026-12-03T10:00:00Z"),
            {**pr(2, "Lane P0 of wiki/projects/ux-content.md", ""), "closedAt": "2026-12-04T10:00:00Z"},
            pr(3, "Lane P0 of wiki/projects/multi-lead.md", "2026-12-05T10:00:00Z"),
        ]
        lines = ao.timeline([(ao.lane_key_of(p["body"]), p) for p in prs], ao.Reverts({}, set()))
        self.assertEqual(len(lines), 3)
        self.assertEqual(ao.relanded_prs(lines), [])

    def test_one_projects_p0_prs_still_are(self) -> None:
        prs = [
            {**pr(1, "Lane P0 of wiki/projects/repo-trim.md", ""), "closedAt": "2026-12-03T10:00:00Z"},
            pr(2, "Lane P0 of wiki/projects/repo-trim.md", "2026-12-04T10:00:00Z"),
        ]
        lines = ao.timeline([(ao.lane_key_of(p["body"]), p) for p in prs], ao.Reverts({}, set()))
        self.assertEqual(list(lines), [("repo-trim", "p0")])
        self.assertEqual(ao.relanded_prs(lines), [2])


if __name__ == "__main__":
    unittest.main()
