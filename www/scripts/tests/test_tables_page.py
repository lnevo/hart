"""The tables file page and its browser data follow tables.xml, and the check catches drift."""

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "www/scripts"
hartlib.root.use("www/scripts")
import build_tables_browser as btb  # noqa: E402
import prepare_github_pages  # noqa: E402
import tables_facts  # noqa: E402
import tables_page  # noqa: E402


class Copy(unittest.TestCase):
    """A temp copy of the committed tables file page and of tables.xml, to change freely (the browser data is not
    committed, ADR-036: it is built from tables.xml)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.www = self.tmp / "www"
        (self.www / btb.PAGE_REL).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(btb.WWW / btb.PAGE_REL, self.www / btb.PAGE_REL)
        self.src = self.tmp / "tables.xml"
        shutil.copy(btb.SRC, self.src)
        self.xml = self.src.read_text(encoding="utf-8")

    def edit(self, old, new):
        self.assertIn(old, self.xml)
        self.xml = self.xml.replace(old, new, 1)
        self.src.write_text(self.xml, encoding="utf-8")

    def page(self):
        return (self.www / btb.PAGE_REL).read_text(encoding="utf-8")

    def region(self, key, text=None):
        m = re.search(r"<!--tf:%s-->(.*?)<!--/tf-->" % re.escape(key), text or self.page(), re.S)
        self.assertIsNotNone(m, key)
        return m.group(1)


class Facts(unittest.TestCase):
    def setUp(self):
        raw, root = btb.load()
        self.f = tables_facts.facts(raw, root)

    def test_version_comes_from_the_file(self):
        raw, root = btb.load()
        jv = root.find("jmriversion")
        self.assertTrue(self.f["version"].startswith(f"{jv.findtext('major')}.{jv.findtext('minor')}"))

    def test_test_release_and_modifier_are_kept(self):
        raw, root = btb.load()
        jv = root.find("jmriversion")
        jv.find("test").text, jv.find("modifier").text = "3", "ish"
        self.assertEqual(
            tables_facts.facts(raw, root)["version"], f"{jv.findtext('major')}.{jv.findtext('minor')}.3ish"
        )

    def test_detector_named_by_system_name_counts_once(self):
        raw, root = btb.load()
        sensors = {
            e.findtext("userName"): e.findtext("systemName")
            for m in root.findall("sensors")
            for e in m
            if e.tag == "sensor"
        }
        lb = next(
            lb
            for m in root.findall("layoutblocks")
            for lb in m
            if lb.tag == "layoutblock" and lb.get("occupancysensor") == "BS K-1"
        )
        lb.set("occupancysensor", sensors["BS K-1"])
        f = tables_facts.facts(raw, root)
        self.assertEqual((f["detectors"], f["sharedCount"]), (self.f["detectors"], self.f["sharedCount"]))

    def test_size_and_lines_match_the_file(self):
        raw = btb.SRC.read_bytes()
        self.assertEqual(self.f["bytes"], len(raw))
        self.assertEqual(self.f["lines"], len(raw.splitlines()))

    def test_section_shares_add_up(self):
        self.assertAlmostEqual(sum(r["share"] for r in self.f["rows"]), 1.0, places=6)
        self.assertAlmostEqual(sum(self.f["share"].values()), 1.0, places=6)

    def test_every_top_level_section_is_counted(self):
        raw, root = btb.load()
        self.assertEqual(self.f["top"], len(list(root)))

    def test_only_an_os_block_and_its_parts_share_a_detector(self):
        # the yard throats went; since step 5 part 2 a part on every level is a block of its own on
        # the occupancy sensor of the OS block it is part of (devices.csv part_of), so each such OS block's sensor is
        # shared, and no other
        from hartlib.layout import devices

        parts = [r for r in devices.load(devices.master_path(btb.SRC.parents[1] / "data")) if r.role == "part"]
        self.assertEqual(self.f["sharedCount"], len({r.part_of for r in parts}))
        self.assertEqual(self.f["sharedExamples"], [])


class OtherPages(unittest.TestCase):
    """Counts other pages state by hand; update them when tables.xml changes."""

    def test_control_page_counts_match_the_file(self):
        meta = btb.build(btb.load()[1])["meta"]
        text = (btb.WWW / "ai/control.html").read_text(encoding="utf-8")
        m = re.search(r"(\d+) signal masts and (\d+) Signal Mast Logic pairs", text)
        self.assertIsNotNone(m, "ai/control.html no longer states the counts; drop this test")
        self.assertEqual(
            (int(m.group(1)), int(m.group(2))),
            (meta["masts"], meta["smlDestinations"]),
            "update the counts in www/ai/control.html",
        )
        # sections and transits are parked (hartlib.layout.parked): the page keeps their last counts and says so
        if "dispatcher" in tables_facts.parked.PARKED:
            self.assertIn("197 sections and 187 transits", text)
            self.assertIn("parked", text)


class Words(unittest.TestCase):
    def test_counts_agree_in_number(self):
        self.assertEqual(tables_page.count(1, "panel", "panels"), "one panel")
        self.assertEqual(tables_page.count(3, "panel", "panels"), "three panels")
        self.assertEqual(tables_page.count(40, "item", "items"), "40 items")

    def test_bar_never_runs_past_its_width(self):
        for obj, pan in ((0.7256, 0.2733), (0.5, 0.5), (0.999, 0.0005), (0.0, 1.0)):
            rects = [
                (int(x), int(w))
                for x, w in re.findall(r'<rect[^>]* x="(\d+)"[^>]* width="(\d+)"', tables_page.bar(obj, pan))
            ]
            self.assertLessEqual(rects[-1][0] + rects[-1][1], tables_page.BAR_X + tables_page.BAR_W, (obj, pan))


class CommittedPage(unittest.TestCase):
    def test_committed_page_is_current_and_the_data_builds(self):
        self.assertEqual(btb.stale(), [], "run python3 www/scripts/build_tables_browser.py")

    def test_fill_is_idempotent(self):
        raw, root = btb.load()
        f = tables_facts.facts(raw, root)
        once = tables_page.fill(btb.outputs()[btb.PAGE_REL], f)
        self.assertEqual(tables_page.fill(once, f), once)

    def test_no_region_left_as_a_placeholder(self):
        page = (btb.WWW / btb.PAGE_REL).read_text(encoding="utf-8")
        for key, body in tables_page.REGION.findall(page):
            self.assertTrue(body.strip(), key)


class Drift(Copy):
    def test_copy_starts_current(self):
        self.assertEqual(btb.stale(self.www, self.src), [])

    def test_new_layout_block_makes_the_page_stale(self):
        self.edit(
            "</layoutblocks>",
            '  <layoutblock systemName="ILB999" occupancysensor="BS K-1">'
            "<systemName>ILB999</systemName><userName>Test block</userName></layoutblock>\n  </layoutblocks>",
        )
        self.assertIn(btb.PAGE_REL, btb.stale(self.www, self.src))
        before = int(self.region("layout-blocks"))
        btb.write(self.www, self.src)
        self.assertEqual(btb.stale(self.www, self.src), [])
        self.assertEqual(int(self.region("layout-blocks")), before + 1)

    def test_new_jmri_version_reaches_the_page(self):
        self.edit("<minor>16</minor>", "<minor>18</minor>")
        btb.write(self.www, self.src)
        self.assertEqual(self.region("version"), "5.18")

    def test_unknown_section_stops_the_build(self):
        self.edit("</layout-config>", "  <newthing />\n</layout-config>")
        with self.assertRaisesRegex(btb.BrowserDataError, "newthing"):
            btb.outputs(self.www, self.src)

    def test_renamed_example_stops_the_build(self):
        self.edit("<userName>Switch 35</userName>", "<userName>Switch 35X</userName>")
        with self.assertRaisesRegex(btb.BrowserDataError, "Switch 35"):
            btb.outputs(self.www, self.src)

    def test_example_with_one_feedback_sensor_stops_the_build(self):
        # The DCC twin carries the same sensors and comes first; change the turnout itself.
        self.xml = re.sub(r'feedback="TWOSENSOR"([^>]*>\s*<systemName>M2T108<)', r'feedback="ONESENSOR"\1', self.xml)
        self.src.write_text(self.xml, encoding="utf-8")
        with self.assertRaisesRegex(btb.BrowserDataError, "two sensors"):
            btb.outputs(self.www, self.src)

    def test_missing_conditionalng_action_gives_a_message(self):
        self.edit(
            "<systemName>IQDA:AUTO:0001</systemName>\n      </Socket>",
            "<systemName>IQDA:GONE</systemName>\n      </Socket>",
        )
        self.src.write_text(self.xml, encoding="utf-8")
        with self.assertRaisesRegex(btb.BrowserDataError, "no connected action"):
            btb.outputs(self.www, self.src)

    def test_unknown_region_stops_the_build(self):
        page = self.page().replace("<!--tf:top-->", "<!--tf:nonsense-->x<!--/tf--><!--tf:top-->", 1)
        (self.www / btb.PAGE_REL).write_text(page, encoding="utf-8")
        with self.assertRaisesRegex(btb.BrowserDataError, "tf:nonsense"):
            btb.outputs(self.www, self.src)

    def test_a_page_error_is_a_browser_data_error_not_an_exit(self):
        """tables_page raises a plain PageError; page_text gives it as a BrowserDataError, chained."""
        self.assertFalse(issubclass(tables_facts.PageError, SystemExit))
        self.edit("</layout-config>", "  <newthing />\n</layout-config>")
        with self.assertRaises(btb.BrowserDataError) as raised:
            btb.outputs(self.www, self.src)
        self.assertIsInstance(raised.exception.__cause__, tables_facts.PageError)

    def test_main_turns_a_page_error_into_exit_1(self):
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(tables_page, "fill", side_effect=tables_facts.PageError("the page disagrees")),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            self.assertEqual(1, btb.main(["--check"]))
        self.assertEqual("the page disagrees\n", err.getvalue())

    def test_removed_region_stops_the_build(self):
        page = re.sub(r"<!--tf:ctc-columns-->(.*?)<!--/tf-->", r"\1", self.page(), count=1)
        (self.www / btb.PAGE_REL).write_text(page, encoding="utf-8")
        with self.assertRaisesRegex(btb.BrowserDataError, "tf:ctc-columns"):
            btb.outputs(self.www, self.src)


class SiteBuild(Copy):
    def test_site_build_refreshes_a_stale_page_and_leaves_the_data_to_the_built_pages(self):
        (self.www / btb.PAGE_REL).write_text(
            re.sub(r"(<!--tf:lines-->)(.*?)(<!--/tf-->)", r"\g<1>1\3", self.page()), encoding="utf-8"
        )
        prepare_github_pages._refresh_tables_page(self.www)
        self.assertEqual(btb.stale(self.www), [])
        self.assertFalse((self.www / btb.OUT_REL).exists(), "the data is a built page (_build_pages), written once")


class BrowserData(Copy):
    """The data is not committed (ADR-036): data_text() builds it and its checks stop a broken build."""

    def test_the_view_is_the_data_the_page_reads(self):
        data = json.loads(btb.view(self.src))
        self.assertEqual(btb.problems(data), [])
        self.assertGreater(data["meta"]["masts"], 50)

    def test_a_tables_file_with_no_masts_fails_its_checks(self):
        self.xml = re.sub(r"<signalmasts\b.*?</signalmasts>", "", self.xml, flags=re.S)
        self.src.write_text(self.xml, encoding="utf-8")
        with self.assertRaisesRegex(btb.BrowserDataError, "table 'masts' has no rows"):
            btb.view(self.src)

    def test_rows_or_counts_that_do_not_add_up_fail(self):
        data = btb.build(btb.load(self.src)[1])
        data["meta"]["sensors"] += 1
        next(t for t in data["tables"] if t["id"] == "turnouts")["rows"][0].append("extra")
        bad = "\n".join(btb.problems(data))
        self.assertIn("meta.sensors is", bad)
        self.assertIn("table 'turnouts': 1 rows are not", bad)

    def test_a_missing_or_broken_tables_file_is_a_clear_error(self):
        with self.assertRaisesRegex(btb.BrowserDataError, "cannot read the tables file"):
            btb.view(self.tmp / "absent.xml")
        self.src.write_text("<layout-config>", encoding="utf-8")
        with self.assertRaisesRegex(btb.BrowserDataError, "is not XML"):
            btb.view(self.src)

    def test_check_does_not_need_a_data_file(self):
        self.assertFalse((self.www / btb.OUT_REL).exists())
        self.assertEqual(btb.stale(self.www, self.src), [])

    def test_site_build_skips_a_tree_without_the_page(self):
        (self.www / btb.PAGE_REL).unlink()
        prepare_github_pages._refresh_tables_page(self.www)
        self.assertFalse((self.www / btb.PAGE_REL).exists())


if __name__ == "__main__":
    unittest.main()
