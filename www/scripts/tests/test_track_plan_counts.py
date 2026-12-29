"""The switch-part counts the track plan article states match the turnouts drawn in its own figures."""

import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

PAGE = hartlib.root.REPO_ROOT / "www" / "build" / "track-plan.html"


class TrackPlanCounts(unittest.TestCase):
    def test_stated_counts_match_drawing(self):
        html = PAGE.read_text(encoding="utf-8")
        table = re.search(r"<thead><tr><th>Level</th>.*?</tbody>", html, re.S).group(0)
        rows = re.findall(r'<tr><td>(\w+)</td><td class="n">[^<]*</td><td class="n">(\d+)</td>', table)
        stated = {name: int(count) for name, count in rows}
        anchors = {"Lower": "staging", "Main": "main"}
        self.assertEqual(sorted(stated), sorted(anchors))
        for level, count in stated.items():
            sec = re.search(r'<section id="%s">(.*?)</section>' % anchors[level], html, re.S).group(1)
            drawn = len(re.findall(r'<text class="tl"', sec))  # one label per switch part
            self.assertEqual(count, drawn, level + " table count vs drawn switch parts")
            self.assertIn("%d switch parts" % drawn, sec)


if __name__ == "__main__":
    unittest.main()
