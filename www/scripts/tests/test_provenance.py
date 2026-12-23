"""Every public page says whether it is real history, fiction or layout documentation."""

import json
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import provenance  # noqa: E402

PORTAL = hartlib.root.REPO_ROOT / "www"
SITE = "https://example.invalid/"
DATA = {
    "site": {"name": "Test", "summary": "S.", "notes": ["N."], "setting": {"@type": "Place", "name": "Neville Island"}},
    "classes": {c: c.title() for c in provenance.CLASSES},
    "rules": {
        "history/": {"class": "prototype", "citation": ["A source", "/library/a.html"]},
        "crew/": {"class": "fiction"},
        "crew/maps/": {"class": "hobby"},
        "crew/maps/odd.html": {"class": "fiction", "note": "In-world map."},
        "library/mix.html": {
            "class": "mixed",
            "parts": [{"section": "Plant", "class": "prototype"}, {"section": "HART", "class": "fiction"}],
        },
    },
}


def ld(rel, data=DATA):
    tag = provenance.json_ld(Path(rel), "T", SITE, "D", data)
    body = tag.split(">", 1)[1].rsplit("</script>", 1)[0]
    return json.loads(body)["mainEntity"]


class Rules(unittest.TestCase):
    def test_exact_path_beats_folder_and_longer_folder_beats_shorter(self):
        self.assertEqual(provenance.rule_for(Path("crew/maps/odd.html"), DATA)["class"], "fiction")
        self.assertEqual(provenance.rule_for(Path("crew/maps/x.html"), DATA)["class"], "hobby")
        self.assertEqual(provenance.rule_for(Path("crew/ck1/index.html"), DATA)["class"], "fiction")


class JsonLd(unittest.TestCase):
    def test_fiction_is_a_creative_work_based_on_the_real_place(self):
        work = ld("crew/ck1/index.html")
        self.assertEqual((work["@type"], work["genre"]), ("CreativeWork", "Fiction"))
        self.assertEqual(work["isBasedOn"]["name"], "Neville Island")
        self.assertEqual(work["additionalProperty"]["value"], "fiction")

    def test_script_close_in_text_cannot_end_the_tag(self):
        tag = provenance.json_ld(Path("crew/a.html"), "</script><b>", SITE, "D", DATA)
        self.assertIn(f'"isPartOf": {{"@type": "WebSite", "name": "Test", "url": "{SITE}"}}', tag)
        self.assertEqual(tag.count("</script>"), 1)


class Sources(unittest.TestCase):
    def test_reads_the_list_under_a_sources_heading_only(self):
        page = (
            "<h2>Intro</h2><ul><li>not a source</li></ul>"
            "<h2>Sources</h2><ul><li><a href='x'>Post-Gazette</a>, 1990</li><li>EPA <em>report</em></li></ul>"
            "<h2>More</h2><ul><li>after</li></ul>"
        )
        self.assertEqual(provenance.sources(page), ["Post-Gazette, 1990", "EPA report"])


class RootFiles(unittest.TestCase):
    def test_llms_txt_groups_pages_by_class(self):
        pages = {Path("crew/ck1/index.html"): ("CK1", "Crew sheet"), Path("history/index.html"): ("History", "")}
        text = provenance.llms_txt(pages, DATA, SITE)
        self.assertTrue(text.startswith("# Test\n\n> S."))
        self.assertLess(text.index("## Prototype"), text.index("## Fiction"))
        self.assertIn(f"- [CK1]({SITE}crew/ck1/): Crew sheet", text)


class BuildPass(unittest.TestCase):
    """_add_provenance on a small built tree: where the tag goes, what is left out, the root files."""

    def test_tags_pages_and_writes_root_files(self):
        hartlib.root.use("www/scripts")
        import prepare_site as pgp

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "crew").mkdir()
            (root / "crew/index.html").write_text("<html><head><title>Crew — HART</title></head><body></body></html>")
            (root / "crew/sheet.html").write_text("<!doctype html><meta charset=utf-8><title>Sheet</title><p>x</p>")
            (root / "crew/old.html").write_text(
                '<meta http-equiv="refresh" content="0; url=index.html"><title>Moved</title>'
            )
            (root / "404.html").write_text("<head><title>Lost</title></head>")
            self.assertEqual(pgp._add_provenance(root), [])
            head = (root / "crew/index.html").read_text()
            self.assertLess(head.index("application/ld+json"), head.index("</head>"))
            implied = (root / "crew/sheet.html").read_text()
            self.assertLess(implied.index("</title>"), implied.index("application/ld+json"), implied.index("<p>"))
            self.assertNotIn("ld+json", (root / "crew/old.html").read_text())
            self.assertNotIn("ld+json", (root / "404.html").read_text())
            sitemap = (root / "sitemap.xml").read_text()
            self.assertIn(f"{pgp.portal_common.SITE_URL}crew/</loc>", sitemap)
            self.assertNotIn("old.html", sitemap)
            self.assertIn("- [Crew](", (root / "llms.txt").read_text())
            self.assertTrue((root / "robots.txt").is_file())


class RealMap(unittest.TestCase):
    # Tracked pages minus the build's skip lists: a superset of what is published (data-local-only
    # pages are stripped later), so a page passing here is classified in the build too.
    def test_every_published_page_is_classified(self):
        data = provenance.load()
        out = subprocess.run(
            ["git", "-C", str(PORTAL), "ls-files", "*.html"], capture_output=True, text=True, check=True
        )
        hartlib.root.use("www/scripts")
        import prepare_site as pgp

        pages = {}
        for name in out.stdout.split():
            rel = Path(name)
            if rel in pgp.SKIP_FILES or any(d in rel.parents for d in pgp.SKIP_DIRS) or not (PORTAL / rel).is_file():
                continue
            if rel.as_posix() in pgp.INDEX_SKIP_PAGES:  # the build's provenance step leaves these out too
                continue
            pages[rel] = (PORTAL / rel).read_text(encoding="utf-8")
        self.assertEqual(provenance.unclassified(pages, data), [])


if __name__ == "__main__":
    unittest.main()
