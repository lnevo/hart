"""speedmatch/build_routes.py and infer_block_lengths.py: each route's blocks get their names from the name store and
their occupancy sensors from tables.xml, and a name, number or sensor that does not resolve stops the script."""

from __future__ import annotations

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts", "jmri/layouts/hart/scripts/speedmatch")
import analyze  # noqa: E402
import build_routes  # noqa: E402


MINI = """<layout-config><blocks>
  <block systemName="IB1"><systemName>IB1</systemName><userName>Track A</userName></block>
  <block systemName="IB1"><systemName>IB1</systemName><userName>Track A</userName>
    <occupancysensor>BS A</occupancysensor></block>
  <block systemName="IB2"><systemName>IB2</systemName><userName>OS Switch 2</userName>
    <occupancysensor>BS Switch 2 / BS A2</occupancysensor></block>
  <block systemName="IB3"><systemName>IB3</systemName><userName>Track No Sensor</userName></block>
  <block systemName="IB4"><systemName>IB4</systemName><userName>B</userName>
    <occupancysensor>BS B</occupancysensor></block>
</blocks></layout-config>"""


# the name store's answer for MINI's blocks ({(level, id): user name}, as hartlib.layout.devices.user_names gives it)
NAMES = {
    ("1", "block:A"): "Track A",
    ("1", "os:2"): "OS Switch 2",
    ("1", "block:NS"): "Track No Sensor",
    ("1", "block:G"): "Track Gone",
}
Block = build_routes.RouteBlock
START = Block("os:2", "start", "pinned")
SWITCHES = {"os:2": mock.Mock(switch=2, closed_id="block:A", thrown_id="block:B")}


class RouteLookupTest(unittest.TestCase):
    def test_sensors_come_from_the_full_block(self):
        root = ET.fromstring(MINI)
        sensors = build_routes.block_sensors(root)
        self.assertEqual({"Track A": "BS A", "OS Switch 2": "BS Switch 2 / BS A2", "B": "BS B"}, sensors)
        data = self.build(root, [START, Block("block:A", "mid"), Block("block:NS")], NAMES | {("1", "block:NS"): "B"})
        self.assertEqual(
            [["BS Switch 2 / BS A2", "OS Switch 2"], ["BS A", "Track A"], ["BS B", "B"]], data["routes"]["r"]
        )
        self.assertEqual({"r": ["os:2", "block:A", "block:NS"]}, data["ids"])
        self.assertEqual({"r": "BS A"}, data["mid"])
        self.assertEqual(
            [{"switch": 2, "leave": "straight", "set": "closed", "sensor": "BS Switch 2 / BS A2", "fit": "pinned"}],
            data["steps"]["r"],
        )

    def build(self, root, blocks, names=NAMES):
        return build_routes.build(root, {"r": blocks}, names, SWITCHES)

    def test_a_block_without_a_sensor_stops_with_its_name(self):
        with self.assertRaises(build_routes.BuildError) as cm:
            self.build(ET.fromstring(MINI), [START, Block("block:NS"), Block("block:G")])
        self.assertIn("Track Gone, Track No Sensor", str(cm.exception))

    def test_an_id_the_device_master_lacks_stops_with_the_id(self):
        with self.assertRaises(build_routes.BuildError) as cm:
            self.build(ET.fromstring(MINI), [START, Block("block:X")])
        self.assertIn("block:X", str(cm.exception))
        with self.assertRaises(build_routes.BuildError) as cm:  # a main level block with that id is no lower level one
            self.build(ET.fromstring(MINI), [Block("block:A")], {("2", "block:A"): "A"})
        self.assertIn("block:A", str(cm.exception))

    def test_a_route_that_cannot_run_stops(self):
        sensors = {b: f"BS {b}" for b in ("os:2", "block:A", "block:B", "block:C")}
        track, other = Block("block:A", "mid"), Block("block:C")
        for blocks, message in (
            ([START, other, Block("block:D")], "are not one leg and the points of Switch 2"),
            ([START, track, Block("block:B")], "are not one leg and the points of Switch 2"),
            ([START, track, other._replace(fit="pinned")], "block:C has fit 'pinned'"),
            ([START._replace(fit=""), track, other], "its start switch is pinned"),
            ([START._replace(mark=""), track, other], "r has 0 blocks marked start"),
        ):
            with self.subTest(message), self.assertRaisesRegex(build_routes.BuildError, message):
                build_routes.route_steps("r", blocks, SWITCHES, sensors)

    def test_main_stops_with_the_build_error_as_its_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            bare = Path(tmp) / "route_blocks.csv"
            bare.write_text("route,block\n", encoding="utf-8")
            with mock.patch.object(build_routes.read_routes, "__defaults__", (bare,)):
                with self.assertRaises(SystemExit) as cm:
                    build_routes.main(["--check"])
        self.assertRegex(str(cm.exception), r"route_blocks\.csv: no column mark, fit")

    def test_a_log_with_a_sensor_off_the_route_stops_and_names_it(self):
        good = analyze.LOOP[0][0]
        lines = [
            "1.0 RUN loco=CSX 1 direction=forward",
            "1.1 CFG route=loop1",
            "2.0 STEP 24",
            f"3.0 SENS {good} ACTIVE",
            "4.0 SENS BS Renamed Block ACTIVE",
        ]
        with self.assertRaises(analyze.LogError) as cm:
            analyze.parse_log(lines, source="old.log")
        self.assertIn("old.log logs sensor(s) not on route loop1: BS Renamed Block", str(cm.exception))
        self.assertEqual(1, len(analyze.parse_log(lines[:-1], source="ok.log")))


if __name__ == "__main__":
    unittest.main()
