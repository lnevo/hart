"""search-index.json page records carry the page's id, which the sitemap page groups by menu section."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import prepare_github_pages as build  # noqa: E402

INTRO = "Everything on the clipboard, readable on a phone, with a page for each job."


def _page(body: str, body_tag: str = "<body>") -> str:
    return f"<!doctype html><html><head><title>Crew sheets — HART</title></head>{body_tag}<main>{body}</main></body></html>"


class PageId(unittest.TestCase):
    def test_body_data_page_mount_chrome_and_section_mount(self):
        root = Path(tempfile.mkdtemp())
        pages = {
            "chrome.html": _page(f'<h1>Crew</h1><p>{INTRO}</p><script>HARTOps.mountChrome("crew");</script>'),
            "body.html": _page(f"<h1>AI</h1><p>{INTRO}</p>", '<body data-page="behind-ai">'),
            "lineage.html": _page(f"<h1>Plants</h1><p>{INTRO}</p><script>HARTLineage.mount('plants', 'x.json');</script>"),
            "none.html": _page(f"<h1>Plain</h1><p>{INTRO}</p>"),
        }
        for name, text in pages.items():
            (root / name).write_text(text, encoding="utf-8")
        found = {r["url"]: r.get("page") for r in build.build_search_index(root)["records"]}
        self.assertEqual(
            found, {"chrome.html": "crew", "body.html": "behind-ai", "lineage.html": "plants", "none.html": None}
        )


if __name__ == "__main__":
    unittest.main()
