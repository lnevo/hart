"""Event project ids are page slugs (wiki/projects/process-reset.md, the stray portal project of 2026-12-05)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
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


if __name__ == "__main__":
    unittest.main()
