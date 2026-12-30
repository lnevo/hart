"""device_map_addresses.py: a switch's DCC address is the one on record, else the one it has, else the next free one."""

from __future__ import annotations

import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")

import build_device_map as bdm  # noqa: E402
import device_map_addresses as dma  # noqa: E402
from map_error import MapError  # noqa: E402
from plugin_needed import skip_or_fail  # noqa: E402
from hartlib.layout import devices, permanent_numbers, railroad  # noqa: E402

LOWER = {"1": 100, "3": 101}
LAST = {"101": 102, "103": 103, "201": 104}


class Assign(unittest.TestCase):
    def test_with_nothing_built_they_follow_the_addresses_on_record(self):
        self.assertEqual(dma.assign(["201", "103", "101"], LOWER, {}), LAST)

    def test_a_new_switch_gets_the_next_free_one_and_moves_nobody(self):
        self.assertEqual(dma.assign([*LAST, "102"], LOWER, LAST), {**LAST, "102": 105})

    def test_a_recorded_main_address_is_used_and_moves_nobody(self):
        self.assertEqual(dma.assign(LAST, {**LOWER, "103": 150}, LAST), {**LAST, "103": 150})

    def test_a_new_lower_address_moves_only_the_switch_that_had_it(self):
        self.assertEqual(dma.assign(LAST, {**LOWER, "5": 102}, LAST), {**LAST, "101": 105})


class Build(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.files = devices.pair_copy(Path(tmp.name) / "data")

    def record(self, switch: str, address: str) -> None:
        number = next(n.number for n in permanent_numbers.read().values() if n.id == f"switch:{switch}")
        row = dict.fromkeys(devices.COLUMNS, "")
        row.update(level="2", layer="turnout", role="turnout", number=number, dcc=address)
        rows = [*devices.as_typed(devices.field_rows(self.files), self.files), row]
        self.files.field.write_text(devices.master_text(sorted(rows, key=devices.row_rank)), encoding="utf-8")

    def test_one_address_recorded_for_two_switches_stops(self):
        self.record("103", "101")
        with self.assertRaisesRegex(MapError, "DCC address 101 is recorded for 3 and 103"):
            dma.recorded(self.files)

    def test_the_build_takes_a_main_address_from_the_owners_file(self):
        import build_layout_le as bl

        try:
            drawing = bdm.solve()
        except bl.BuildError as exc:
            skip_or_fail(exc)
        before = {devices.key_of(r): r.cells()["dcc"] for r in devices.load()}
        self.record("103", "150")
        inputs = bdm.MapInputs.of(railroad.Railroad(bdm.sources(), upto="inputs"))
        with unittest.mock.patch.object(bdm, "OUT", self.files.master):
            texts = bdm.master_outputs(drawing, bdm.build(drawing, inputs), self.files, warn=lambda line: None)
            devices.write_all(self.files, texts)
            again = bdm.build(drawing, inputs)
        rows = {devices.key_of(r): r.cells() for r in devices.load(self.files)}
        changed = {k: r["dcc"] for k, r in rows.items() if r["dcc"] != before[k]}
        self.assertEqual(changed, {("2", "switch:103"): "150", ("2", "dcc:103"): "150"})
        self.assertEqual(rows[("2", "dcc:103")]["system_name"], "MTT150")
        self.assertEqual({r["dcc"] for r in again.rows if r["id"] == "switch:103"}, {150})


if __name__ == "__main__":
    unittest.main()
