"""The history sources list takes new data as it comes: one record per address, and its own text where no plain
wording is written."""

import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import prototype_sources_data as data  # noqa: E402
import prototype_sources_page as page  # noqa: E402


def article(name: str, body: str, sources: str) -> tuple[list[data.Link], list[data.Citation], data.Article]:
    item = {"id": name, "title": name.title(), "href": f"library/{name}.html"}
    links, citations = data.read_article(item, f'<main>{body}<h2 id="sources">Sources</h2><ul>{sources}</ul></main>')
    return links, citations, data.Article(name, name.title(), item["href"], True)


class HistorySources(unittest.TestCase):
    def setUp(self):
        shared = '<li>A new account <a href="https://new.example.org/a">New account</a></li>'
        first = article("first", "", shared + "<li>A paper in a drawer.</li>")
        second = article("second", '<p>See <a href="http://new.example.org/a">it</a>.</p>', "")
        photo = data.Photo("p1", "A view", "photo", "1951-07", "J. Doe", "likely", "https://new.example.org/b", ())
        self.sources = data.gather([first, second], [photo], [], {})
        self.renderer = page.Renderer(self.sources, page.load_words())
        self.body = json.dumps(self.renderer.render(), ensure_ascii=False)

    def test_one_source_across_articles_is_one_record(self):
        record = next(r for r in self.sources.records if r.key == "//new.example.org/a")
        self.assertEqual([a.id for a in record.articles(self.sources.articles)], ["first", "second"])
        self.assertEqual(self.body.count('"link": {"href": "https://new.example.org/a"'), 1)

    def test_unlinked_source_shows_its_own_text(self):
        self.assertIn('"citation": {"name": "A paper in a drawer."', self.body)

    def test_unknown_host_and_credit_show_as_they_are(self):
        self.assertIn('"title": "new.example.org"', self.body)
        self.assertIn("Likely source · J. Doe", self.body)
        self.assertIn("new.example.org", page.unworded(list(self.renderer.missing)))
        self.assertIn("J. Doe", self.renderer.missing)


if __name__ == "__main__":
    unittest.main()
