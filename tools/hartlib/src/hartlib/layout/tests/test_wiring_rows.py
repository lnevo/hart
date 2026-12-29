from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout.railroad_facts import FactsError  # noqa: E402
from hartlib.layout.wiring import COLUMNS, named_by_switches, own_id, read  # noqa: E402
from hartlib.layout.wiring_rows import BadRow, Claims, Names, Reading, Row, read_rows  # noqa: E402

NODES = {"node:north-lower-a": 2, "node:helix-upper-b": 31}
NAMES = {("1", "switch:1"): "Switch 1", ("1", "mast:5:B:west:single"): "Head 6LB", ("1", "mast:5:B:west"): "Mast 6LB"}


def cells(**given: str) -> dict[str, str]:
    row = dict.fromkeys(COLUMNS, "")
    row.update(level="1", kind="turnout", node="node:north-lower-a", status="wired")
    row.update(given)
    return row


def reading(levels=None) -> Reading:
    return Reading(Names(Path("wiring.csv"), NAMES, None, levels), NODES)


TURNOUT = cells(id="switch:1", index="0", board="OU1", ports="1,2")
HEAD = cells(kind="head", id="mast:5:B:west:single", index="0", board="OU2", ports="7,OU3-8,OU3-7")


class OwnId(unittest.TestCase):
    def test_a_device_row_keeps_its_id_and_an_own_id_names_no_device(self):
        for row, index, want in (
            (TURNOUT, 0, "switch:1"),
            (cells(kind="detector", id="det:block:7A-13C"), 1, "det:block:7A-13C"),
            (cells(kind="button", id="button:35"), None, ""),
            (cells(kind="calibration", id="calibration:north-lower-a"), None, ""),
            (cells(kind="detector", id="det:spare:north-lower-a-2"), 2, ""),
            (
                cells(level="3", kind="detector", id="det:track:227-241#2", switch_a="227", switch_b="241", half="2"),
                4,
                "",
            ),
        ):
            with self.subTest(row["id"]):
                self.assertEqual(own_id(row, row["node"], index, "line 2"), want)

    def test_an_id_not_in_its_form_stops_naming_the_line(self):
        keyed = dict(switch_a="227", switch_b="241")
        for row, index, msg in (
            (cells(id=""), 0, "line 2: every row has an id"),
            (cells(kind="relay", id="relay:Two Words"), None, "a relay's id is relay:<lower-case words joined by ->"),
            (cells(kind="calibration", id="calibration:other"), None, "id is calibration:north-lower-a, not"),
            (
                cells(kind="detector", id="det:track:227-241", **keyed),
                1,
                "a lower level detector is named by its block",
            ),
            (cells(level="3", kind="detector", id="det:block:x", **keyed), 1, r"not both \(its id is then det:track:"),
            (cells(level="3", kind="detector", id="det:track:1-2", **keyed), 1, "has the id det:track:227-241, not"),
            (cells(level="3", kind="detector", id="det:track:227-241"), 1, "give its switch_a and switch_b"),
            (cells(kind="detector", id="det:spare:north-lower-a-3"), 2, "with the id det:spare:north-lower-a-2"),
            (cells(level="2", kind="detector", id="det:spare:north-lower-a-2"), 2, "a spare input is a lower level"),
            (cells(kind="detector", id="det:spare:x-1"), None, "the id det:spare:<node slug>-<index>, not"),
        ):
            with self.subTest(row["id"]), self.assertRaisesRegex(ValueError, msg):
                own_id(row, row["node"], index, "line 2")

    def test_the_track_key_cells_say_whether_switches_name_the_row(self):
        self.assertFalse(named_by_switches(TURNOUT))
        for column in ("switch_a", "switch_b", "parallel", "half"):
            self.assertTrue(named_by_switches(cells(**{column: "1"})), column)


class Wires(unittest.TestCase):
    def test_a_row_becomes_a_wire_named_from_the_store(self):
        wire = reading().wire(HEAD, 7)
        self.assertEqual((wire.line, wire.level, wire.kind, wire.node, wire.index), (7, 1, "head", 2, 0))
        self.assertEqual(
            (wire.device, wire.mast, wire.id, wire.row_id), ("Head 6LB", "Mast 6LB", HEAD["id"], HEAD["id"])
        )
        self.assertEqual(wire.pins, [("OU2", 7), ("OU3", 8), ("OU3", 7)])

    def test_a_level_not_asked_for_keeps_its_id_and_no_name(self):
        wire = reading(levels=[2]).wire(TURNOUT, 2)
        self.assertEqual((wire.id, wire.device), ("switch:1", ""))

    def test_a_row_not_in_its_shape_stops_naming_the_line(self):
        for row, msg in (
            ({**TURNOUT, None: ["x"]}, "line 5: more fields than columns"),
            ({**TURNOUT, "level": "4"}, "line 5: level is 1, 2 or 3, not '4'"),
            ({**TURNOUT, "kind": "lamp"}, "line 5: kind is one of"),
            ({**TURNOUT, "status": "done"}, "line 5: status is wired or planned"),
            ({**TURNOUT, "node": "node:nope"}, "line 5: .*node:nope"),
            ({**TURNOUT, "index": "x"}, "line 5: index and ports are numbers"),
            ({**TURNOUT, "index": "8"}, "line 5: a turnout's index is 0 to 7, not 8"),
            ({**TURNOUT, "ports": "1,OU2-2"}, "only a head's pins may span two boards"),
            ({**TURNOUT, "ports": "1,x"}, "port 'x' is a pin 1 to 8"),
            ({**TURNOUT, "device": "Switch 1"}, "a turnout is named by its id, not device"),
            ({**TURNOUT, "id": "fb:1:N"}, "a turnout's id starts switch:"),
            ({**TURNOUT, "switch_a": "1"}, "a turnout is named by its id alone"),
            ({**TURNOUT, "board": "IN1"}, "a turnout lands on an OU board"),
            ({**TURNOUT, "ports": "1"}, r"a turnout takes 2 port\(s\) of 1 to 8, not '1'"),
            ({**TURNOUT, "ports": "1,9"}, r"a turnout takes 2 port\(s\)"),
            ({**TURNOUT, "id": "switch:2"}, "line 5: switch:2"),
            ({**HEAD, "ports": "OU3-8,7"}, "the first pin OU3-8 is on the row's board OU2"),
            ({**HEAD, "ports": "7,OU2-8"}, "a pin on the row's own board OU2 is given as a pin alone"),
            ({**HEAD, "ports": "7,OU3-8,OU4-7"}, "a head spans at most two boards, not OU2, OU3, OU4"),
            ({**HEAD, "ports": "7,OU3-8,6"}, "a head's pins on OU2 come first"),
            ({**HEAD, "ports": "1,2,3,4"}, r"a head takes 1 to 3 port\(s\)"),
            ({**HEAD, "id": "mast:5:B:west:side"}, "a head's id is its mast's id and its place"),
            (cells(kind="detector", id="det:block:x", index="1", board="IN1"), "a detector has no board or ports"),
            (cells(kind="button", id="button:1", board="IN1", ports="1"), "give its label in device"),
            (cells(kind="button", id="button:1", device="B", index="1", board="IN1", ports="1"), "so no index"),
        ):
            with self.subTest(msg), self.assertRaisesRegex(BadRow, msg):
                reading().wire(row, 5)

    def test_a_second_row_on_a_name_number_or_pin_is_refused_and_records_nothing(self):
        one = reading()
        one.wire(TURNOUT, 2)
        for row, msg in (
            (TURNOUT, "line 3: turnout switch:1 is line 2's as well"),
            ({**TURNOUT, "id": "switch:3", "ports": "3,4"}, "line 3: node 2 Turnout 0 is line 2's as well"),
            ({**TURNOUT, "id": "switch:3", "index": "1", "ports": "2,3"}, "line 3: node 2 OU1-2 is line 2's"),
            ({**TURNOUT, "id": "switch:3", "index": "1", "ports": "3,3"}, r"line 3: a pin is given twice \(3,3\)"),
        ):
            with self.subTest(msg), self.assertRaisesRegex(BadRow, msg):
                Reading(Names(Path("wiring.csv"), None, None, []), NODES, one.claims).wire(row, 3)
        self.assertEqual(one.claims.pins, {(2, "OU1", 1): 2, (2, "OU1", 2): 2})
        self.assertEqual(one.claims.names, {(1, "turnout", "switch:1"): 2})

    def test_claims_start_empty_for_each_reading(self):
        self.assertIsNot(reading().claims, reading().claims)
        self.assertEqual(Claims().numbers, {})

    def test_a_row_knows_its_place_and_level(self):
        row = Row(cells(level="3"), 12, "turnout", False)
        self.assertEqual((row.at, row.level), ("line 12", 3))


class File(unittest.TestCase):
    def write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "wiring.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_rows_come_back_once_the_header_is_checked(self):
        head = ",".join(COLUMNS) + "\n"
        row = ",".join('"1,2"' if c == "ports" else TURNOUT[c] for c in COLUMNS) + "\n"
        self.assertEqual(read_rows(self.write(head + row)), [TURNOUT])
        with self.assertRaisesRegex(FactsError, r"wiring.csv: columns \['level', 'id'\], not"):
            read_rows(self.write("level,id\n1,x\n"))
        with self.assertRaisesRegex(FactsError, "cannot read wiring.csv"):
            read_rows(Path(tempfile.gettempdir()) / "no such folder" / "wiring.csv")

    def test_read_collects_every_bad_row_of_the_file(self):
        head = ",".join(COLUMNS) + "\n"
        bad = '4,turnout,switch:1,,,,,,node:north-lower-a,0,OU1,"1,2",wired,\n'
        with self.assertRaisesRegex(FactsError, r"wiring.csv: line 2: level is 1, 2 or 3, not '4'; line 3: level"):
            read(self.write(head + bad + bad), NAMES, nodes=NODES)


if __name__ == "__main__":
    unittest.main()
