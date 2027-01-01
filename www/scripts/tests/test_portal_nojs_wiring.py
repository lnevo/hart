import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import portal_nojs_wiring as wiring  # noqa: E402

WWW = hartlib.root.REPO_ROOT / "www"

INV: dict = {
    "levels": ["Lower", "Main", "Upper"],
    "nodes": [
        {
            "id": "C3",
            "location": "West - Lower",
            "turnouts": ["Switch 15", "Switch 17"],
            "signals": [],
            "blockNames": ["OS Switch 13"],
        },
        {
            "id": "C33",
            "location": "West - Main",
            "turnouts": ["Switch 107"],
            "signals": ["108LA", "108LB"],
            "blockNames": [],
        },
        {"id": "C4", "location": "Peninsula - Upper", "turnouts": [], "signals": ["6LB"], "blockNames": ["Track X"]},
        {"id": "C2", "location": "West - Upper & <b>", "turnouts": [], "signals": [], "blockNames": []},
    ],
}


class WiringZonesTest(unittest.TestCase):
    def test_rows_run_by_zone_then_level_then_inventory_order(self) -> None:
        got = [(z, lv, n["id"]) for z, lv, n in wiring.zone_rows(INV)]
        self.assertEqual(
            got,
            [
                ("Peninsula", "Upper", "C4"),
                ("West", "Lower", "C3"),
                ("West", "Main", "C33"),
                ("West", "Upper & <b>", "C2"),
            ],
        )

    def test_table_lists_every_node_with_its_devices_and_escapes_text(self) -> None:
        table = wiring.zones_table(INV)
        self.assertEqual(table.count("<tr>"), 1 + len(INV["nodes"]))
        self.assertIn('<td data-label="Switches">15, 17</td>', table)
        self.assertIn('<td data-label="Signals">108LA, 108LB</td>', table)
        self.assertIn('<td data-label="Blocks">OS Switch 13</td>', table)
        self.assertIn('<span class="muted">none</span>', table)
        self.assertIn("Upper &amp; &lt;b&gt;", table)
        self.assertNotIn("<b>", table)

    def test_page_with_its_marker_is_filled_once_and_a_moved_marker_is_left_alone(self) -> None:
        new = wiring.render(f"<noscript>{wiring.MARKER}</noscript>", INV)
        assert new is not None
        self.assertNotIn(wiring.MARKER, new)
        self.assertIn("<table", new)
        self.assertIsNone(wiring.render(new, INV))
        self.assertIsNone(wiring.render("<noscript></noscript>", INV))

    def test_add_pages_writes_the_built_page_from_its_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            (dest / "behind").mkdir()
            (dest / "data").mkdir()
            (dest / "behind/wiring.html").write_text(f"<noscript>{wiring.MARKER}</noscript>", encoding="utf-8")
            self.assertEqual(wiring.add_pages(dest), [], "no data file: nothing written")
            (dest / "data/wiring-inventory.json").write_text(json.dumps(INV), encoding="utf-8")
            self.assertEqual(wiring.add_pages(dest), ["behind/wiring.html"])
            built = (dest / "behind/wiring.html").read_text(encoding="utf-8")
            self.assertIn('<td data-label="Node">C33</td>', built)

    def test_source_page_keeps_the_marker_inside_its_noscript(self) -> None:
        text = (WWW / "behind/wiring.html").read_text(encoding="utf-8")
        self.assertEqual(text.count(wiring.MARKER), 1)
        self.assertLess(text.index("<noscript>"), text.index(wiring.MARKER))
        self.assertLess(text.index(wiring.MARKER), text.index("</noscript>"))


if __name__ == "__main__":
    unittest.main()
