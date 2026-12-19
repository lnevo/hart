"""Share image of the static pages exists in the repo (docs/pipeline-map/checks-and-remote.md)."""

import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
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
