# why: JOB 32 step 6 and Relief's finding on #3006: the golden gate checks an isolated page on its own and reuses the base's
# why: copy of the rest of the site, so a page that llms.txt lists or the search index records would pass the gate while a
# why: full build fails on a title or description edit. Every page named in golden.toml's site step must be in neither.
import sys
import tomllib
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import portal_search_index  # noqa: E402
import provenance  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def isolated_pages() -> list[str]:
    contract = tomllib.loads((ROOT / "factory/pipeline/golden.toml").read_text(encoding="utf-8"))
    site = next(step for step in contract["step"] if step["name"] == "site")
    return [p for p in site["isolated"] if p.startswith("www/") and not p.endswith("**")]


class IsolatedPagesAreNotListed(unittest.TestCase):
    def test_no_isolated_page_is_in_llms_txt_or_has_a_search_record(self) -> None:
        pages = isolated_pages()
        self.assertGreaterEqual(len(pages), 24)
        for name in pages:
            with self.subTest(page=name):
                rel = Path(name).relative_to("www")
                text = (ROOT / name).read_text(encoding="utf-8", errors="replace")
                listed = rel.as_posix() not in portal_search_index.INDEX_SKIP_PAGES and not provenance.skipped(text)
                self.assertFalse(listed, "llms.txt and the sitemap list it: a title edit moves them")
                self.assertIsNone(portal_search_index._index_record(rel, text), "the search index holds a record of it")

    def test_the_check_names_a_listed_page(self) -> None:
        text = (ROOT / "www/library/repository-guide.html").read_text(encoding="utf-8")
        rel = Path("library/repository-guide.html")
        self.assertFalse(provenance.skipped(text))
        self.assertIsNotNone(portal_search_index._index_record(rel, text))


if __name__ == "__main__":
    unittest.main()
