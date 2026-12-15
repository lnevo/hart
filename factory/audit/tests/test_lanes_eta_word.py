"""Tests for factory/agent/lanes.py lane_word's ETA; the design is in wiki/projects/process-reset.md (P-L28)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import lanes  # noqa: E402
from work_state import Lane  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class LaneWord(unittest.TestCase):
    def test_a_merged_lane_with_an_eta_prints_none(self) -> None:
        ln = Lane("p", "E", "merged", [2625], "2026-12-14T14:50:00Z", "14:46")
        self.assertEqual(lanes.lane_word(ln), "E merged #2625")

    def test_an_open_lane_still_prints_its_eta(self) -> None:
        for state in ("running", "blocked", "open", "in review"):
            with self.subTest(state=state):
                ln = Lane("p", "F", state, [2630], "", "15:10")
                self.assertEqual(lanes.lane_word(ln), f"F {state} #2630 (ETA 15:10)")

    def test_an_open_lane_with_no_eta_prints_none(self) -> None:
        self.assertEqual(lanes.lane_word(Lane("p", "G", "running")), "G running")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PortalLaneTable(unittest.TestCase):
    def table(self, *rows: tuple[str, str, str]) -> str:
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        lanes_ = [{"id": i, "status": s, "eta": e, "prs": [], "blocker": "", "updated": ""} for i, s, e in rows]
        script = (
            "global.window={};global.Portal={esc:s=>String(s).replace(/</g,'&lt;'),short:String,hm:String,"
            "ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";console.log(JSON.stringify(window.Work.lanesTable({json.dumps({'id': 'p', 'lanes': lanes_})})))"
        )
        run = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        return str(json.loads(run.stdout))

    def test_a_merged_lane_shows_no_eta_and_an_open_lane_shows_its_own(self) -> None:
        html = self.table(("E", "merged", "14:46"), ("F", "running", "15:10"), ("G", "closed", "16:00"))
        self.assertNotIn("14:46", html)
        self.assertNotIn("16:00", html)
        self.assertIn('<td class="mono">15:10</td>', html)


if __name__ == "__main__":
    unittest.main()
