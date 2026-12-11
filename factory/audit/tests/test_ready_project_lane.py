"""Lane F12 of wiki/projects/process-followups.md: make ready's new PR carries its project's Lane line end to end."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import events  # noqa: E402
import ready_lane as RL  # noqa: E402
from ready_case import FakeGitHub, ReadyCase  # noqa: E402

PAGE = "wiki/projects/demo-project.md"


class ProjectLaneShip(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        (self.wt / "wiki/projects").mkdir(parents=True)
        (self.wt / PAGE).write_text(
            "# Demo\n\nStatus: active\n"
        )  # why: untracked, so only a PR that names it touches it

    def run_ship(self, files: tuple[str, ...] = ("a.txt",), body: str = "What changed.") -> str:
        self.change()
        self.ship(files, body=body, say=self.said.append)
        return self.gh.bodies[0] if self.gh.bodies else ""

    def test_a_worktree_event_names_the_lane(self) -> None:
        events.append(
            "worktree", "worktree topic", branch="agent/claude/topic", topic="topic", project="demo-project", lane="D3"
        )
        self.assertTrue(self.run_ship().startswith(f"Lane D3 of {PAGE}\n\nWhat changed."))
        self.assertNotIn(RL.UNOWNED_NOTE, self.said)

    def test_the_close_project_pr_carries_its_project(self) -> None:
        # why: make close-project edits the page and wiki/home.md; the worktree ships both with make ready
        (self.wt / PAGE).write_text("# Demo\n\nStatus: done (2026-12-11)\n")
        (self.wt / "wiki/home.md").write_text("Active projects: none\n")
        self.change()
        self.ship(("a.txt", PAGE, "wiki/home.md"), body="Close demo-project.", say=self.said.append)
        self.assertTrue(self.gh.bodies[0].startswith(f"Lane P0 of {PAGE}\n\nClose demo-project."))

    def test_no_project_says_one_line_and_files_it_unowned(self) -> None:
        body = self.run_ship()
        self.assertTrue(body.startswith("What changed."), body)
        self.assertEqual(self.said.count(RL.UNOWNED_NOTE), 1)
        self.assertTrue(self.gh.edits[-1].startswith("Lane: U-7 of unowned"))

    def test_an_update_to_an_open_pr_adds_nothing(self) -> None:
        self.gh = FakeGitHub(open_pr=True)
        self.gh.description = "Old first line"
        self.run_ship()
        self.assertTrue(self.gh.edits[0].startswith("Old first line\n"))
        self.assertNotIn(RL.UNOWNED_NOTE, self.said)


if __name__ == "__main__":
    unittest.main()
