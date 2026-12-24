"""The cut list of www/admin/build-times.js (CUTS) cannot fall behind: wiki/projects/timings.md, lane T7."""

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
JS = ROOT / "www/admin/build-times.js"
PAGE = ROOT / "wiki/projects/timings.md"
NO_TIME_MOVED = {3040, 3041, 3043, 3044, 3045, 3046, 3047, 3048, 3050, 3052, 3053, 3055, 3057, 3058, 3061}


def load_cuts() -> dict:
    # why: CUTS and MARKS as the page reads them, through node
    script = (
        "global.window={};global.fetch=()=>Promise.reject(1);require(process.argv[1]);"
        "const B=global.window.HartBuildTimes;console.log(JSON.stringify({cuts:B.CUTS,marks:B.MARKS}));"
    )
    done = subprocess.run(["node", "-e", script, str(JS)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TimingCuts(unittest.TestCase):
    def setUp(self):
        data = load_cuts()
        self.cuts, self.marks = data["cuts"], data["marks"]
        self.prs = {c["pr"] for c in self.cuts}

    def test_rows_are_well_formed(self):
        for c in self.cuts:
            self.assertRegex(c["ts"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", c)
            self.assertTrue(c["why"].strip(), f"#{c['pr']} has no why")
            self.assertIsInstance(c["pr"], int)
        keys = [(c["series"], c["pr"]) for c in self.cuts]
        self.assertEqual(len(keys), len(set(keys)), "a series has two rows for one change")

    def test_every_timings_lane_change_has_a_row(self):
        # why: a merged PR the timings page names in its Lanes table has a row, or is in NO_TIME_MOVED
        lanes = PAGE.read_text(encoding="utf-8").split("## Lanes", 1)[1].split("\n## ", 1)[0]
        missing = {int(n) for n in re.findall(r"#(\d{4,5})\b", lanes)} - self.prs - NO_TIME_MOVED
        self.assertFalse(missing, f"timings lanes name PRs with no row in CUTS (build-times.js): {sorted(missing)}")

    def test_every_mark_has_a_row(self):
        # why: MARKS holds the changes the fixed comparisons cut at; each is also a row, so the list is the one inventory
        missing = {int(pr) for pr in self.marks} - self.prs
        self.assertFalse(missing, f"MARKS changes with no row in CUTS: {sorted(missing)}")


if __name__ == "__main__":
    unittest.main()
