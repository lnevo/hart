from __future__ import annotations


import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import lanes  # noqa: E402
from job_record import Lead, leads
from test_lanes import NOW, Repo  # noqa: E402

NEW = Lead("process-reset", "hart-a7", NOW.isoformat())


class Takeover(Repo):
    def test_a_page_that_is_not_active_is_refused_and_nothing_changes(self) -> None:
        (self.root / "wiki/projects/slim-down.md").write_text("# Slim\n\nStatus: done\n", encoding="utf-8")
        with self.assertRaises(lanes.LaneError):
            lanes.takeover(NEW._replace(project="slim-down"), self.root, [])
        self.assertEqual(
            (self.root / "wiki/projects/slim-down.md").read_text(encoding="utf-8"), "# Slim\n\nStatus: done\n"
        )
        self.assertEqual(leads(), [])
