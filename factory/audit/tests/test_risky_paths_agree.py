from __future__ import annotations

import csv
import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class SharedList(unittest.TestCase):
    def test_lane_workflow_risky_list_is_the_same_set(self) -> None:
        text = (ROOT / ".claude/workflows/lane.js").read_text(encoding="utf-8")
        found = re.search(r"const RISKY = \[(.*?)\]", text, re.S)
        assert found, "lane.js has no RISKY list"
        lane = set(re.findall(r"['\"]([^'\"]+)['\"]", found.group(1)))
        with (ROOT / "factory/ci/risky_paths.csv").open(encoding="utf-8", newline="") as f:
            csv_paths = {r["prefix"].strip() for r in csv.DictReader(f) if (r.get("prefix") or "").strip()}
        self.assertEqual(lane, csv_paths, "lane.js's RISKY and risky_paths.csv differ")


if __name__ == "__main__":
    unittest.main()
