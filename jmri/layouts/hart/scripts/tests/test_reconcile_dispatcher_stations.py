from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/reconcile_dispatcher_stations.py"
from hartlib import tables  # noqa: E402
SPEC = importlib.util.spec_from_file_location("reconcile_dispatcher_stations", SCRIPT)
assert SPEC and SPEC.loader
reconciler = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = reconciler
SPEC.loader.exec_module(reconciler)


def add_sensor(manager: ET.Element, system_name: str, user_name: str) -> None:
    sensor = ET.SubElement(manager, "sensor", {"inverted": "false"})
    ET.SubElement(sensor, "systemName").text = system_name
    ET.SubElement(sensor, "userName").text = user_name


def fixture_tree() -> ET.ElementTree:
    root = ET.Element("layout-config")
    internal = ET.SubElement(
        root, "sensors", {"class": reconciler.INTERNAL_SENSOR_CLASS}
    )
    existing = (
        ("Track K-1", 1),
        ("Track K-2", 2),
        ("Track W-1", 3),
    )
    for station, number in existing:
        move_to, progress = reconciler.sensor_names(station)
        add_sensor(internal, f"IS:DSMT:{number}", move_to)
        add_sensor(internal, f"IS:DSMP:{number}", progress)

    blocks = ET.SubElement(
        root, "blocks", {"class": "jmri.configurexml.BlockManagerXml"}
    )
    ET.SubElement(blocks, "defaultspeed").text = "Normal"
    for number, station in enumerate(reconciler.STATIONS, start=1):
        summary = ET.SubElement(blocks, "block", {"systemName": f"IB:{number}"})
        ET.SubElement(summary, "systemName").text = f"IB:{number}"
        ET.SubElement(summary, "userName").text = station

    for number, station in enumerate(reconciler.STATIONS, start=1):
        full = ET.SubElement(
            blocks,
            "block",
            {"systemName": f"IB:{number}", "length": "100.0", "curve": "0"},
        )
        ET.SubElement(full, "systemName").text = f"IB:{number}"
        ET.SubElement(full, "userName").text = station
        if station == "Track K-2":
            ET.SubElement(full, "comment").text = "existing note; stop"
        ET.SubElement(full, "permissive").text = "no"

    other = ET.SubElement(
        blocks,
        "block",
        {"systemName": "IB:99", "length": "100.0", "curve": "0"},
    )
    ET.SubElement(other, "systemName").text = "IB:99"
    ET.SubElement(other, "userName").text = "Not A Station"
    ET.SubElement(other, "comment").text = "keep this; stop"

    transits = ET.SubElement(
        root, "transits", {"class": "jmri.configurexml.TransitManagerXml"}
    )
    ET.SubElement(
        transits, "transit", {"systemName": "IZ:KEEP", "userName": "Keep Me"}
    )

    editor = ET.SubElement(root, "LayoutEditor", {"name": "HART Railroad"})
    editor.append(tables.generated_marker_label())
    for number, station in enumerate(reconciler.STATIONS):
        x, y = 100 + number * 150, 100 + (number % 2) * 100
        for _duplicate in range(2):
            ET.SubElement(
                editor,
                "BlockContentsIcon",
                {"blockcontents": station, "x": str(x), "y": str(y)},
            )

    # Force East Lead away from its first candidate without affecting others.
    ET.SubElement(editor, "sensoricon", {"sensor": "Obstacle", "x": "100", "y": "120"})

    # The build places every station's MoveTo button; three stations have their progress lamp too
    for station in reconciler.STATIONS:
        anchor = next(
            icon
            for icon in editor.findall("BlockContentsIcon")
            if icon.get("blockcontents") == station
        )
        x, y = int(anchor.get("x", "0")), int(anchor.get("y", "0"))
        move_to, progress = reconciler.sensor_names(station)
        editor.append(reconciler.icon_element(move_to, station, x + 12, y + 20, "move_to"))
        if station in ("Track K-1", "Track K-2", "Track W-1"):
            editor.append(reconciler.icon_element(progress, station, x + 2, y + 20, "progress"))

    ET.SubElement(root, "LayoutEditor", {"name": "Dispatcher System"})
    return ET.ElementTree(root)


class ReconcileDispatcherStationsTest(unittest.TestCase):
    def test_reconcile_is_complete_idempotent_and_preserves_transit(self) -> None:
        tree = fixture_tree()
        root = tree.getroot()
        transit_before = ET.tostring(root.find("transits"))

        changes = reconciler.reconcile(tree)
        self.assertGreater(changes.total, 0)
        reconciler.validate(root)

        full_blocks = [
            block
            for block in root.find("blocks").findall("block")
            if reconciler.is_full_block(block)
        ]
        stopped = {
            reconciler.bean_user_name(block)
            for block in full_blocks
            if reconciler.comment_has_stop(block.findtext("comment") or "")
        }
        self.assertEqual(stopped, set(reconciler.STATIONS))
        summaries = [
            block
            for block in root.find("blocks").findall("block")
            if not reconciler.is_full_block(block)
        ]
        self.assertTrue(all(block.find("comment") is None for block in summaries))
        other = next(
            block
            for block in full_blocks
            if reconciler.bean_user_name(block) == "Not A Station"
        )
        self.assertEqual(other.findtext("comment"), "keep this")

        systems_by_user = {
            reconciler.bean_user_name(sensor): sensor.findtext("systemName")
            for sensor in root.find("sensors").findall("sensor")
        }
        self.assertEqual(
            systems_by_user["MoveToTrack_K-1_stored"], "IS:DSMT:1"
        )
        self.assertEqual(
            systems_by_user["MoveInProgressTrack_W-1"], "IS:DSMP:3"
        )
        self.assertEqual(ET.tostring(root.find("transits")), transit_before)

        editor = tables.layout_editor(root)
        managed = [
            icon
            for icon in editor.findall("sensoricon")
            if (icon.get("sensor") or "").startswith(("MoveTo", "MoveInProgress"))
        ]
        self.assertEqual(len(managed), 2 * len(reconciler.STATIONS))
        self.assertEqual(
            len({reconciler.xy(icon) for icon in managed}),
            2 * len(reconciler.STATIONS),
        )
        self.assertEqual(reconciler.PAIR_DX, 10)
        occupancy = [
            icon
            for icon in editor.findall("sensoricon")
            if (icon.get("sensor") or "") in reconciler.STATION_OCCUPANCY.values()
        ]
        self.assertEqual(len(occupancy), len(reconciler.STATIONS))
        progress = next(
            icon
            for icon in managed
            if icon.get("sensor") == "MoveInProgressTrack_East_Lead"
        )
        move_to = next(
            icon
            for icon in managed
            if icon.get("sensor") == "MoveToTrack_East_Lead_stored"
        )
        self.assertEqual(move_to.get("text"), "East End")
        px, py = reconciler.xy(progress)
        mx, my = reconciler.xy(move_to)
        self.assertEqual((mx - px, my - py), (reconciler.PAIR_DX, 0))
        occ = next(
            icon
            for icon in occupancy
            if icon.get("sensor") == reconciler.STATION_OCCUPANCY["Track East Lead"]
        )
        ox, oy = reconciler.xy(occ)
        self.assertEqual(
            (ox - mx, oy - my),
            reconciler.OCCUPANCY_OFFSET,
        )
        eh_progress, eh_move, eh_occ = reconciler.cluster_positions(
            "Track EH-1", (100, 200)
        )
        self.assertEqual(eh_move[0] - eh_progress[0], reconciler.PAIR_DX)
        self.assertEqual(eh_progress[1], eh_occ[1])
        self.assertEqual(
            eh_occ[0],
            eh_move[0] - reconciler.PAIR_DX - reconciler.CIRCUIT_ICON_SIZE,
        )

        second = reconciler.reconcile(tree)
        self.assertEqual(second.total, 0)
        self.assertEqual(ET.tostring(root.find("transits")), transit_before)

    def test_check_never_writes_then_custom_run_becomes_clean(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            panel = Path(temporary) / "fixture.xml"
            fixture_tree().write(panel, encoding="UTF-8", xml_declaration=True)
            original = panel.read_bytes()

            self.assertEqual(
                reconciler.main(["--panel", str(panel), "--check", "--no-sync"]),
                1,
            )
            self.assertEqual(panel.read_bytes(), original)

            self.assertEqual(
                reconciler.main(["--panel", str(panel), "--no-sync"]),
                0,
            )
            self.assertNotEqual(panel.read_bytes(), original)
            self.assertEqual(
                reconciler.main(["--panel", str(panel), "--check", "--no-sync"]),
                0,
            )

    def test_parked_dispatcher_skips_and_a_bad_panel_stops_after_one_parse(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            panel = Path(temporary) / "fixture.xml"
            tree = fixture_tree()
            root = tree.getroot()
            for tag in ("sections", "transits"):  # the Dispatcher System parked: tables without them
                for el in root.findall(tag):
                    root.remove(el)
            tree.write(panel, encoding="UTF-8", xml_declaration=True)
            original = panel.read_bytes()
            parses = []
            real = reconciler.parse_xml

            def counted(path):
                parses.append(path)
                return real(path)

            reconciler.parse_xml = counted
            override = reconciler.paths.exit_if_overridden
            reconciler.paths.exit_if_overridden = lambda name: None     # the test writes a temp panel, whatever HART_TABLES says
            try:
                with contextlib.redirect_stdout(io.StringIO()) as out:     # a quiet skip (docs/parked/UNPARK.md)
                    self.assertEqual(reconciler.main(["--panel", str(panel), "--no-sync"]), 0)
                self.assertIn("SKIPPED: the Dispatcher System is parked", out.getvalue())
                self.assertIn("docs/parked/UNPARK.md", out.getvalue())
                self.assertEqual(len(parses), 1)
                self.assertEqual(panel.read_bytes(), original)
                panel.write_text("<layout-config>", encoding="utf-8")
                self.assertEqual(reconciler.main(["--panel", str(panel), "--check", "--no-sync"]), 2)
                self.assertEqual(reconciler.main(["--panel", str(panel.with_name("missing.xml")), "--check"]), 2)
            finally:
                reconciler.parse_xml = real
                reconciler.paths.exit_if_overridden = override


class StageOneLampsAndSensorsTest(unittest.TestCase):
    def test_stage1_track_lamp_on_same_sensor_is_left_alone(self) -> None:
        tree = fixture_tree()
        editor = tree.getroot().find("LayoutEditor")
        sensor = reconciler.STATION_OCCUPANCY["Track EH-1"]
        ET.SubElement(
            editor, "sensoricon", {"sensor": sensor, "x": "576", "y": "261", "level": "10"}
        )
        reconciler.reconcile(tree)
        lamps = [
            (icon.get("level"), icon.get("x"), icon.get("y"))
            for icon in editor.findall("sensoricon")
            if icon.get("sensor") == sensor
        ]
        self.assertIn(("10", "576", "261"), lamps)
        self.assertEqual(1, sum(1 for lamp in lamps if lamp[0] == "12"))
        self.assertEqual(0, reconciler.reconcile(tree).total)

    def test_block_bound_to_another_sensor_stops(self) -> None:
        tree = fixture_tree()
        for block in tree.getroot().find("blocks").findall("block"):
            if reconciler.is_full_block(block) and block.findtext("userName") == "Track EH-1":
                ET.SubElement(block, "occupancysensor").text = "Block 13-7"
        with self.assertRaisesRegex(ValueError, "Track EH-1: Block 13-7"):
            reconciler.reconcile(tree)

    def test_block_storing_the_sensor_system_name_is_accepted(self) -> None:
        tree = fixture_tree()
        root = tree.getroot()
        sensors = ET.SubElement(root, "sensors", {"class": "x.MqttSensorManagerXml"})
        add_sensor(sensors, "MS:bs-eh-1", reconciler.STATION_OCCUPANCY["Track EH-1"])
        for block in root.find("blocks").findall("block"):
            if reconciler.is_full_block(block) and block.findtext("userName") == "Track EH-1":
                ET.SubElement(block, "occupancysensor").text = "MS:bs-eh-1"
        reconciler.reconcile(tree)

    def test_retired_station_loses_button_sensors_lamp_and_stop(self) -> None:
        tree = fixture_tree()
        root = tree.getroot()
        retired = "Track S-1"
        blocks = root.find("blocks")
        full = ET.SubElement(blocks, "block", {"systemName": "IB:77", "length": "1.0", "curve": "0"})
        ET.SubElement(full, "systemName").text = "IB:77"
        ET.SubElement(full, "userName").text = retired
        ET.SubElement(full, "comment").text = "South Yard body; stop"
        internal = root.find("sensors")
        move_to, progress = reconciler.sensor_names(retired)
        add_sensor(internal, "IS:DSMT:77", move_to)
        add_sensor(internal, "IS:DSMP:77", progress)
        editor = root.find("LayoutEditor")
        lamp = reconciler.RETIRED_STATION_OCCUPANCY[retired]
        ET.SubElement(editor, "sensoricon", {"sensor": move_to, "level": "12"})
        ET.SubElement(editor, "sensoricon", {"sensor": lamp, "level": "12", "x": "943", "y": "354"})
        ET.SubElement(editor, "sensoricon", {"sensor": lamp, "level": "10", "x": "1010", "y": "376"})
        reconciler.reconcile(tree)
        self.assertEqual("South Yard body", full.findtext("comment"))
        names = [reconciler.bean_user_name(x) for x in internal.findall("sensor")]
        self.assertNotIn(move_to, names)
        self.assertNotIn(progress, names)
        left = [(i.get("sensor"), i.get("level")) for i in editor.findall("sensoricon")
                if i.get("sensor") in (move_to, lamp)]
        self.assertEqual([(lamp, "10")], left)

    def test_current_tables_need_no_reconciliation(self) -> None:
        # the Dispatcher System parked (hartlib.parked): its stations are checked with it put back from the parked file
        tables = reconciler.parked.with_parked_file({"dispatcher"}, SCRIPT.parents[1] / "output" / "tables.xml")
        tree = reconciler.parse_xml(tables)
        # the stations' occupancy lamps were parked with the lamps of the generated panel, not in the parked tables
        # (jmri/layouts/hart/parked/staging_panel_lamps.json, owner 2026-11-17): put back from the tables alone, the
        # reconciler adds exactly those, one per station; the stations' "; stop" marks were parked with the stations
        # topic (owner, 2026-11-22, docs/parked/UNPARK.md), so it puts each of those back too, and nothing else
        details = reconciler.reconcile(tree).details
        self.assertEqual(len(details), 24, details)
        icons = [d for d in details if d.startswith("created icon BS ")]
        stops = sorted(d.removeprefix("added stop token: ") for d in details if d.startswith("added stop token: "))
        self.assertEqual(len(icons), 12, details)
        self.assertEqual(stops, sorted(reconciler.STATIONS), details)


if __name__ == "__main__":
    unittest.main()
