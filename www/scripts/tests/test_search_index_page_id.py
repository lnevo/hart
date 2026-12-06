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
    def _found(self, pages: dict[str, str]) -> dict[str, str | None]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in pages.items():
                (root / name).write_text(text, encoding="utf-8")
            return {r["url"]: r.get("page") for r in build.build_search_index(root)["records"]}

    def test_body_data_page_mount_chrome_and_section_mount(self):
        pages = {
            "chrome.html": _page(f'<h1>Crew</h1><p>{INTRO}</p><script>HARTOps.mountChrome("crew");</script>'),
            "body.html": _page(f"<h1>AI</h1><p>{INTRO}</p>", '<body data-page="behind-ai">'),
            "lineage.html": _page(
                f"<h1>Plants</h1><p>{INTRO}</p><script>HARTLineage.mount('plants', 'x.json');</script>"
            ),
            "none.html": _page(f"<h1>Plain</h1><p>{INTRO}</p>"),
        }
        found = self._found(pages)
        self.assertEqual(
            found, {"chrome.html": "crew", "body.html": "behind-ai", "lineage.html": "plants", "none.html": None}
        )

    def test_quoted_calls_are_not_page_ids(self):
        pages = {
            "code.html": _page(f'<h1>Docs</h1><p>{INTRO}</p><p>Call <code>HARTOps.mountChrome("crew")</code>.</p>'),
            "comment.html": _page(f'<h1>Note</h1><p>{INTRO}</p><!-- HARTOps.mountChrome("crew") -->'),
            "json.html": _page(
                f'<h1>Data</h1><p>{INTRO}</p><script type="application/json">"HARTOps.mountChrome(\'crew\')"</script>'
            ),
        }
        self.assertEqual(self._found(pages), {"code.html": None, "comment.html": None, "json.html": None})


if __name__ == "__main__":
    unittest.main()
