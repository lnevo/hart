"""Station maps and the publications shelf: every generated sheet is published from docs/ops/stations, the crew data
names only published sheets, the schematic is published, the current maps carry the schematic's revision and date, and
the shelf takes the crew sheets' revisions and sources from the crew master."""

from __future__ import annotations

import datetime
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("ops/hart-ops/publications")
import build_crew_json  # noqa: E402

from hartlib.layout import layer_files  # noqa: E402
from hartops import map_revision, title_block  # noqa: E402

PREFS = title_block.page_prefs()  # the main_upper section of preferences.json
PUBLISHED = json.loads((ROOT / "jmri/build/site/published-files.json").read_text())
CREW = json.loads(build_crew_json.build())
MAPS = ROOT / "www/crew/maps"
FOLDER = "crew/maps/generated-sheets/"


def page_prefs(data, section):
    """A preferences.json in `data` whose main_upper section, the page's, is `section`."""
    (data / "preferences.json").write_text(json.dumps({"_sections": True, "lower": {}, "main_upper": section}))
    return layer_files.Section("preferences", title_block.PAGE_SHEET, data)


class StationMapsTest(unittest.TestCase):
    def test_every_station_svg_is_published_from_docs(self):
        svgs = sorted((ROOT / "docs/ops/stations").glob("*.svg"))
        self.assertTrue(svgs)
        for svg in svgs:
            self.assertEqual(PUBLISHED.get(FOLDER + svg.name), f"docs/ops/stations/{svg.name}")

    def test_crew_data_uses_published_sheets(self):
        for m in CREW["maps"]:
            self.assertTrue(m["sheets"], m["id"])
            for sheet in m["sheets"]:
                self.assertIn(sheet, CREW["sheets"])
        for sheet in CREW["sheets"]:
            self.assertIn(FOLDER + sheet + ".svg", PUBLISHED)

    def test_schematic_is_published_with_its_pdf(self):
        sc = CREW["schematic"]
        self.assertEqual(PUBLISHED[sc["svg"]], "docs/ops/schematic-system-draft.svg")
        self.assertEqual(PUBLISHED[sc["pdf"]], "docs/ops/schematic-system-draft.pdf")
        self.assertNotIn(">DRAFT<", (ROOT / PUBLISHED[sc["svg"]]).read_text())

    def test_every_map_has_a_live_and_an_archive_page(self):
        for m in CREW["maps"]:
            self.assertTrue((MAPS / m["id"] / "index.html").is_file(), m["id"])
            self.assertTrue((MAPS / "archive" / m["id"] / "index.html").is_file(), m["id"])


class MapRevisionTest(unittest.TestCase):
    def test_current_maps_carry_the_schematic_revision(self):
        prefs = PREFS.read()
        day = datetime.date.fromisoformat(prefs["date"])
        rev, effective = str(prefs["revision"]), f"{day.day} {day.strftime('%B')} {day.year}"
        self.assertEqual(CREW["schematic"]["revision"], rev)
        self.assertEqual(CREW["schematic"]["effective"], effective)
        files = map_revision.site_files()
        by_page = {i.get("page"): i for i in json.loads(files["data/publications.json"])["items"]}
        self.assertEqual(by_page[CREW["schematic"]["svg"]]["revision"], rev)
        for m in CREW["maps"]:
            page = f"crew/maps/{m['id']}/index.html"
            self.assertEqual(by_page[page]["revision"], rev, m["id"])
            line = f">Publication {m['pub']} · Revision {rev} · Effective {effective}</p>"
            self.assertIn(line, files[page].decode(), m["id"])

    def test_the_shelf_takes_the_crew_sheets_facts_from_the_crew_master(self):
        by_pub = {i.get("pub"): i for i in json.loads(map_revision.site_files()["data/publications.json"])["items"]}
        for sheet in (*CREW["jobs"], CREW["timetable"], CREW["scale"]):
            item = by_pub[sheet["pub"]]
            self.assertEqual((item["revision"], item["source"]), (sheet["revision"], sheet["source"]), sheet["pub"])

    def test_archive_pages_keep_their_own_revision(self):
        self.assertFalse([rel for rel in map_revision.site_files() if "archive" in rel])
        self.assertIn("Revision A", (MAPS / "archive/west-yard/index.html").read_text())

    def test_fields_from_the_title_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs = page_prefs(Path(tmp), {"revision": 12, "date": "2026-12-01"})
            self.assertEqual(title_block.fields(prefs), ("12", "1 December 2026"))
            page_prefs(Path(tmp), {"revision": 12, "date": "1 Dec"})
            with self.assertRaisesRegex(ValueError, r"preferences.json\[main_upper\]: date '1 Dec' is not YYYY-MM-DD"):
                title_block.fields(prefs)
            page_prefs(Path(tmp), {"date": "2026-12-01"})
            with self.assertRaisesRegex(ValueError, "no revision"):
                title_block.fields(prefs)
            (Path(tmp) / "preferences.json").write_text(json.dumps({"_sections": True, "lower": {}}))
            with self.assertRaisesRegex(ValueError, "no section 'main_upper'"):
                title_block.fields(prefs)
            (Path(tmp) / "sheet.preferences.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "move its keys there"):
                title_block.page_prefs(Path(tmp))


class MapRevisionCopy(unittest.TestCase):
    """A temp copy of the files map_revision fills, to change freely."""

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        self.www = tmp / "www"
        for rel in ["data/publications.json", *(f"crew/maps/{m['id']}/index.html" for m in CREW["maps"])]:
            (self.www / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / "www" / rel, self.www / rel)
        self.prefs = page_prefs(tmp, {"revision": 99, "date": "2026-12-01"})  # a revision no sheet has yet

    def change_items(self, change):
        path = self.www / "data/publications.json"
        pubs = json.loads(path.read_text())
        pubs["items"] = change(pubs["items"])
        path.write_text(json.dumps(pubs))

    def test_a_new_title_block_reaches_every_current_map(self):
        files = map_revision.site_files(self.prefs, self.www)
        self.assertEqual(len(files), 1 + len(CREW["maps"]))
        self.assertIn(
            ">Publication SM-02 · Revision 99 · Effective 1 December 2026</p>",
            files["crew/maps/west-yard/index.html"].decode(),
        )
        self.assertEqual(files["data/publications.json"].decode().count('"revision": "99"'), 1 + len(CREW["maps"]))

    def test_missing_publication_entry_stops(self):
        self.change_items(lambda items: [i for i in items if i.get("pub") != "SM-06"])
        with self.assertRaisesRegex(ValueError, "crew/maps/barn/index.html"):
            map_revision.site_files(self.prefs, self.www)

    def test_an_entry_with_no_revision_anywhere_stops(self):
        self.change_items(lambda items: [*items, {"pub": "XX-01", "title": "x"}])
        with self.assertRaisesRegex(ValueError, "XX-01 has no revision"):
            map_revision.site_files(self.prefs, self.www)


if __name__ == "__main__":
    unittest.main()
