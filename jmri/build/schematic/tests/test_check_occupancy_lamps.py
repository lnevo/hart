"""check_occupancy_lamps on a fixture tree (R48): wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import check_occupancy_lamps as C  # noqa: E402

LEVER = '<sensoricon sensor="IS1:LEVER" forcecontroloff="false" />'


def lamp(sensor: str, force: str | None, image: str = "x/lamp.gif") -> str:
    attr = f' forcecontroloff="{force}"' if force is not None else ""
    return f'<sensoricon sensor="{sensor}"{attr}><active url="{image}" /></sensoricon>'


def tables(icons: str = "") -> str:
    return (
        "<layout-config><sensors><sensor><systemName>MS1.2</systemName><userName>Track K-1 Occ</userName></sensor>"
        "</sensors><blocks><block><systemName>IB1</systemName><occupancysensor>Track K-1 Occ</occupancysensor></block>"
        f'</blocks><LayoutEditor name="HART Railroad">{LEVER}{icons}</LayoutEditor></layout-config>'
    )


class OccupancyLamps(unittest.TestCase):
    def tree(self, **override: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        files = {rel: tables() for rel in C.PANEL_XML} | {rel: json.dumps({"items": []}) for rel in C.PANEL_JSON}
        for rel, text in (files | {k.replace("__", "/"): v for k, v in override.items()}).items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        return root

    def run_on(self, root: Path) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = C.main([str(root)])
        return code, err.getvalue()

    def key(self, rel: str) -> str:
        return rel.replace("/", "__")

    def test_display_only_lamps_and_a_clickable_lever_pass(self):
        icons = lamp("BS Switch 15", "true") + lamp("Track K-1 Occ", "true") + lamp("MS1.2", "true")
        self.assertEqual(self.run_on(self.tree(**{self.key(C.PANEL_XML[0]): tables(icons)})), (0, ""))

    def test_a_clickable_block_sensor_lamp_fails(self):
        code, err = self.run_on(self.tree(**{self.key(C.PANEL_XML[1]): tables(lamp("BS Switch 15", "false"))}))
        self.assertEqual(code, 1)
        self.assertIn("'BS Switch 15' has forcecontroloff='false'", err)

    def test_a_lamp_without_the_attribute_fails(self):
        code, err = self.run_on(self.tree(**{self.key(C.PANEL_XML[0]): tables(lamp("Track K-1 Occ", None))}))
        self.assertEqual(code, 1)
        self.assertIn("forcecontroloff=None", err)

    def test_a_block_occupancy_sensor_by_system_name_is_a_lamp(self):
        code, err = self.run_on(self.tree(**{self.key(C.PANEL_XML[0]): tables(lamp("MS1.2", "false"))}))
        self.assertEqual(code, 1)
        self.assertIn("'MS1.2'", err)

    def test_a_circuit_image_lamp_is_a_lamp(self):
        icons = lamp("MoveInProgressTrack_K-1", "false", "x/circuit-occupied.gif")
        self.assertEqual(self.run_on(self.tree(**{self.key(C.PANEL_XML[1]): tables(icons)}))[0], 1)

    def test_a_clickable_lamp_in_a_panel_items_file_fails(self):
        items = {"items": [{"id": "a", "members": [{"xml": lamp("BS EH-1", "false")}]}]}
        code, err = self.run_on(self.tree(**{self.key(C.PANEL_JSON[0]): json.dumps(items)}))
        self.assertEqual(code, 1)
        self.assertIn(C.PANEL_JSON[0], err)

    def test_a_display_only_lamp_in_a_panel_items_file_passes(self):
        items = {"items": [{"id": "a", "xml": lamp("BS EH-1", "true")}]}
        self.assertEqual(self.run_on(self.tree(**{self.key(C.PANEL_JSON[0]): json.dumps(items)}))[0], 0)

    def test_no_lamp_on_any_panel_fails(self):
        code, err = self.run_on(self.tree())
        self.assertEqual(code, 1)
        self.assertIn("is_lamp matched no icon", err)

    def test_tables_with_no_block_occupancy_sensor_fail(self):
        bare = tables(lamp("BS Switch 15", "true")).replace("<occupancysensor>Track K-1 Occ</occupancysensor>", "")
        code, err = self.run_on(self.tree(**{self.key(C.PANEL_XML[0]): bare}))
        self.assertEqual(code, 1)
        self.assertIn("no block names an occupancy sensor", err)

    def test_a_missing_panel_file_fails(self):
        root = self.tree()
        (root / C.PANEL_XML[1]).unlink()
        code, err = self.run_on(root)
        self.assertEqual(code, 1)
        self.assertIn("cannot read it", err)

    def test_a_broken_panel_items_file_fails(self):
        self.assertEqual(self.run_on(self.tree(**{self.key(C.PANEL_JSON[0]): "{"}))[0], 1)


if __name__ == "__main__":
    unittest.main()
