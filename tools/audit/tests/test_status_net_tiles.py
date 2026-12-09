"""The status portal's network tiles: the home Usage tile names today's download, and the Network page's admin chips
take their URLs from netdata.json's links (no address in the repo; a missing link hides its chip)."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SITE = hartlib.root.REPO_ROOT / "tools/status/site"


class NetTiles(unittest.TestCase):
    def test_the_usage_line_names_the_download_figure(self):
        home = (SITE / "index.html").read_text()
        self.assertIn("`${Portal.mb(n.today_down_mb)} down · ${Portal.mb(n.today_up_mb)} up`", home)

    def test_the_mt3000_chip_comes_from_the_data_and_hides_without_it(self):
        net = (SITE / "net/index.html").read_text()
        self.assertIn("[['Orbi admin',L.orbi],['MT3000 admin',L.mt3000],['JMRI',JMRI]].filter(x=>x[1])", net)


if __name__ == "__main__":
    unittest.main()
