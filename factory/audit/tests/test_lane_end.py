"""make lane-end (lane F4 of wiki/projects/process-followups.md): a lane with no PR ends, and its ETA with it."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest import mock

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

    def end(self, project: str, lane: str, note: str = "", prs: list[dict[str, Any]] | None = None) -> str:
        return lane_end.end_lane(project, lane, note, lane_end.Sources(self.root, self.folder, prs or []))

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

    def test_unowned_plain_id_as_orient_prints_it(self) -> None:
        self.note_eta("unowned", "T4")
        self.assertIn("t4", lanes.open_etas(self.logged(), events.now())["unowned"].lanes)
        self.assertIn("ended unowned T4", self.end("unowned", "t4"))
        self.assertNotIn("unowned", lanes.open_etas(self.logged(), events.now()))

    def test_unowned_unknown_folder_refused(self) -> None:
        with self.assertRaises(lane_end.LaneEndError) as err:
            self.end("unowned", "U-gone")
        self.assertIn("U-agent-abc", str(err.exception))

    def test_lane_with_open_pr_refused(self) -> None:
        pr = {"number": 7, "state": "OPEN", "isDraft": True, "body": "Lane T0a of demo\n", "title": "t"}
        with self.assertRaises(lane_end.LaneEndError) as err:
            self.end("demo", "T0a", prs=[pr])
        self.assertIn("#7", str(err.exception))
        self.assertEqual(self.logged(), [])

    def test_lane_with_merged_pr_ends(self) -> None:
        pr = {"number": 8, "state": "MERGED", "body": "Lane T0a of demo\n", "title": "t", "mergedAt": "2026-12-01"}
        self.assertIn("ended demo T0a", self.end("demo", "T0a", prs=[pr]))

    def test_gh_failure_writes_nothing(self) -> None:
        failed = mock.Mock(returncode=1, stdout="", stderr="gh: not logged in")
        with mock.patch.object(lane_end.subprocess, "run", return_value=failed):
            with self.assertRaises(lane_end.LaneEndError) as err:
                lane_end.end_lane("demo", "T0a", "", lane_end.Sources(self.root, self.folder))
        self.assertIn("not logged in", str(err.exception))
        self.assertEqual(self.logged(), [])

    def test_events_off_refused(self) -> None:
        with mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}):
            with self.assertRaises(lane_end.LaneEndError) as err:
                lane_end.end_lane("demo", "T0a", "", lane_end.Sources(self.root, None, []))
        self.assertIn("nothing written", str(err.exception))

    def test_unreadable_page_is_one_line(self) -> None:
        (self.root / "wiki/projects/demo.md").write_bytes(b"\xff\xfe bad")
        with (
            mock.patch.object(lane_end.lanes, "ROOT", self.root),
            mock.patch("sys.stderr") as err,
        ):
            self.assertEqual(lane_end.main(["demo", "T0a"]), 1)
        self.assertIn("nothing written", "".join(c.args[0] for c in err.write.call_args_list))


if __name__ == "__main__":
    unittest.main()
