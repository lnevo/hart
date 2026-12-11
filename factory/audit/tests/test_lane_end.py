"""make lane-end (lane F4 of wiki/projects/process-followups.md): a lane with no PR ends, and its ETA with it."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import sys

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import events  # noqa: E402
import lane_end  # noqa: E402
import lanes  # noqa: E402

PAGE = (
    "# Demo\n\nStatus: active\n\n## Lanes\n\n| Lane | What |\n|---|---|\n| T0a | measure only |\n| S1b | decision |\n"
)


class LaneEndTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root, self.folder = base / "repo", base / "events"
        (self.root / "wiki/projects").mkdir(parents=True)
        (self.root / "wiki/projects/demo.md").write_text(PAGE, encoding="utf-8")
        (self.root / ".claude/worktrees/agent-abc").mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.folder)})
        env.start()
        self.addCleanup(env.stop)

    def end(self, project: str, lane: str, note: str = "") -> str:
        return lane_end.end_lane(project, lane, note, root=self.root, folder=self.folder)

    def logged(self) -> list[dict[str, Any]]:
        return list(events.read(events.now().date() - timedelta(days=1), self.folder))

    def note_eta(self, project: str, lane: str) -> None:
        events.append("note", "ETA +30m", project=project, lane=lane, eta="23:59", folder=self.folder)

    def test_ended_lane_eta_leaves_orient(self) -> None:
        self.note_eta("demo", "T0a")
        now = events.now()
        self.assertIn("t0a", lanes.open_etas(self.logged(), now)["demo"].lanes)
        self.assertIn("ended demo T0a", self.end("demo", "t0a", "measured"))
        self.assertNotIn("demo", lanes.open_etas(self.logged(), now))
        last = self.logged()[-1]
        self.assertEqual((last["kind"], last["status"], last["lane"]), ("lane", "done", "T0a"))
        self.assertIn("measured", last["text"])

    def test_ended_lane_leaves_lane_states(self) -> None:
        events.append("note", "ETA", project="demo", lane="T0a", eta="23:59", worktree="wt", folder=self.folder)
        self.assertIn("demo", lanes.lane_states([], self.logged()))
        self.end("demo", "T0a")
        self.assertNotIn("demo", lanes.lane_states([], self.logged()))

    def test_unknown_lane_names_known_lanes(self) -> None:
        with self.assertRaises(lane_end.LaneEndError) as err:
            self.end("demo", "Z9")
        self.assertIn("S1b, T0a", str(err.exception))
        self.assertEqual(self.logged(), [])

    def test_unknown_project_refused(self) -> None:
        with self.assertRaises(lane_end.LaneEndError) as err:
            self.end("nosuch", "T0a")
        self.assertIn("demo", str(err.exception))

    def test_not_a_lane_id_refused(self) -> None:
        with self.assertRaises(lane_end.LaneEndError):
            self.end("demo", "T0a T0b")

    def test_second_end_is_a_noop(self) -> None:
        self.end("demo", "T0a")
        self.assertIn("already ended", self.end("demo", "T0a"))
        self.assertEqual(len(self.logged()), 1)

    def test_new_eta_after_end_reopens(self) -> None:
        self.end("demo", "T0a")
        self.note_eta("demo", "T0a")
        self.assertIn("ended demo T0a", self.end("demo", "T0a"))

    def test_unowned_worktree_lane(self) -> None:
        self.note_eta("unowned", "U-agent-abc")
        self.assertIn("ended unowned U-agent-abc", self.end("unowned", "U-agent-abc"))
        self.assertNotIn("unowned", lanes.open_etas(self.logged(), events.now()))

    def test_unowned_unknown_folder_refused(self) -> None:
        with self.assertRaises(lane_end.LaneEndError) as err:
            self.end("unowned", "U-gone")
        self.assertIn("U-agent-abc", str(err.exception))

    def test_main_checkout_of_a_worktree(self) -> None:
        main = Path("/x/hart")
        self.assertEqual(lane_end.main_checkout(main / ".claude/worktrees/agent-abc"), main)
        self.assertEqual(lane_end.main_checkout(main), main)


if __name__ == "__main__":
    unittest.main()
