"""Share image of the static pages exists in the repo (docs/pipeline-map/checks-and-remote.md)."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PAGES = ["www/agents/index.html", "www/option/index.html"]
PREFIX = "https://www.hartrailroad.com/"


class ShareImage(unittest.TestCase):
    def test_og_image_is_a_file_in_the_repo(self):
        for page in PAGES:
            html = (ROOT / page).read_text(encoding="utf-8")
            m = re.search(r'property="og:image"\s+content="([^"]+)"', html)
            self.assertTrue(m, page)
            url = m.group(1)
            self.assertTrue(url.startswith(PREFIX), (page, url))
            rel = "www/" + url[len(PREFIX) :]
            self.assertTrue((ROOT / rel).is_file(), (page, rel))


if __name__ == "__main__":
    unittest.main()
