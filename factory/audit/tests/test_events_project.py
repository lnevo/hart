"""Event project ids are page slugs (wiki/projects/process-reset.md, the stray portal project of 2026-12-05)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import events  # noqa: E402


class ProjectSlug(unittest.TestCase):
    def test_a_page_path_or_file_name_is_its_slug(self) -> None:
        for given in (
            "process-reset",
            "process-reset.md",
            "wiki/projects/process-reset.md",
            " wiki/projects/process-reset ",
        ):
            with self.subTest(given=given):
                self.assertEqual("process-reset", events.project_slug(given))
        self.assertEqual("", events.project_slug(""))

    def test_append_and_read_store_and_give_the_slug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            events.append("worktree", "w", folder=folder, branch="b", project="wiki/projects/process-reset.md")
            written = json.loads(next(folder.glob("*.jsonl")).read_text())
            self.assertEqual("process-reset", written["project"])
            old = folder / "2026-12-05.jsonl"
            old.write_text(
                json.dumps({"at": "2026-12-05T20:48:41-05:00", "kind": "worktree", "project": "x/y.md"}) + "\n"
            )
            got = [e["project"] for e in events.read(date(2026, 12, 5), folder)]
            self.assertIn("y", got)
            self.assertNotIn("x/y.md", got)


class RetiredKind(unittest.TestCase):
    def test_an_old_land_row_is_read_and_a_new_one_is_refused(self) -> None:
        row = {"at": "2026-12-05T09:00:00-05:00", "kind": "land", "text": "STOP: check failed", "pr": 1, "exit": 1}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "2026-12-05.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
            self.assertEqual([row], list(events.read(date(2026, 12, 5), folder)))
            with self.assertRaises(ValueError):
                events.append("land", "STOP", folder=folder, pr=1)


class LaneId(unittest.TestCase):
    def test_a_lane_note_or_worktree_event_refuses_a_lane_that_is_not_one_word(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for kind in ("lane", "note", "worktree"):
                for lane in ("S1b 2", " S1b", "S1b\n", "S1b;x", "-S1"):
                    with self.subTest(kind=kind, lane=lane), self.assertRaises(ValueError):
                        events.append(kind, "t", folder=folder, project="code-sweep", lane=lane)
            self.assertEqual([], list(folder.glob("*.jsonl")))
            for lane in ("S1b", "P-L3b-docs", "G7", "Takeover-20261208"):
                events.append("note", "t", folder=folder, project="code-sweep", lane=lane)
            events.append("notice", "t", folder=folder, lane="S1b 2")  # why: owner_notify copies a lane it read
            self.assertEqual(5, len(next(folder.glob("*.jsonl")).read_text().splitlines()))

    def test_the_shell_command_exits_2_on_such_a_lane(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.dict(os.environ, {"HART_EVENTS_DIR": tmp}):
            with self.assertRaises(SystemExit) as end, contextlib.redirect_stderr(io.StringIO()) as err:
                events.main(["lane", "x", "project=code-sweep", "lane=S1b 2", "status=running"])
            self.assertEqual(2, end.exception.code)
            self.assertIn("plain id", err.getvalue())
            self.assertEqual([], list(Path(tmp).glob("*.jsonl")))


if __name__ == "__main__":
    unittest.main()
