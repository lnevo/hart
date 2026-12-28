"""device_map_staging.py and staging's switch rows: the bean numbering of staging's parts, the helix ends, the switch
rows (device_map_plant.as_built_switch_rows) over fake wiring rows, and the one-row-per-device check
(device_map_rows.check_unique). None needs the schematic plugin."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_device_map as bdm  # noqa: E402
import device_map_as_built as as_built  # noqa: E402
import device_map_inputs as inputs  # noqa: E402
import device_map_level_keys as level_keys  # noqa: E402
import device_map_plant as plant  # noqa: E402
import device_map_rows as rows_of  # noqa: E402
import device_map_staging as staging  # noqa: E402
import device_map_staging_beans as beans  # noqa: E402
from hartlib.layout import devices  # noqa: E402
from map_error import MapError  # noqa: E402


def wire(address: str, node: int = 4, text: str = "Node: 4 Turnout: 0") -> SimpleNamespace:
    """A wiring.csv row as the switch rows read it: its address, node, LCOS index and wiring text."""
    return SimpleNamespace(address=address, node=node, index=0, wiring_text=text)


def field(**cells: str) -> dict[str, str]:
    return dict(dict.fromkeys(devices.COLUMNS, ""), **cells)


class BeanNumbers(unittest.TestCase):
    """part_bean_names: the names a row has stand, a new part takes the next number free everywhere."""

    def test_a_named_part_keeps_its_names_and_a_new_one_takes_the_next_free_number(self):
        got = beans.part_bean_names(["P2", "P1"], {"P1": ("IB:AUTO:0052", "ILB52")}, {"IB:AUTO:0053", "ILB54"})
        self.assertEqual(got, {"P1": ("IB:AUTO:0052", "ILB52"), "P2": ("IB:AUTO:0055", "ILB55")})
        self.assertIsInstance(got["P2"], staging.Beans)
        self.assertEqual(got["P2"].layout_block, "ILB55")

    def test_numbers_are_given_in_name_order(self):
        got = beans.part_bean_names(["P10", "P9"], {}, set())
        self.assertEqual([got["P9"].jmri_name, got["P10"].jmri_name], ["IB:AUTO:0052", "IB:AUTO:0053"])

    def test_a_row_with_one_name_or_a_taken_name_stops(self):
        with self.assertRaisesRegex(MapError, "P1: its row has a jmri_name or a layout_block, not both"):
            beans.part_bean_names(["P1"], {"P1": ("IB:AUTO:0052", "")}, set())
        with self.assertRaisesRegex(MapError, "P1: its row has layout_block ILB52, which another bean has"):
            beans.part_bean_names(["P1"], {"P1": ("IB:AUTO:0052", "ILB52")}, {"ILB52"})

    def test_a_part_with_no_number_row_or_a_number_row_with_no_part_stops(self):
        rows = [
            field(layer="block", id="block:a", assignment="virtual", layout_block="ILB52", part_of="OS Switch 9"),
            field(layer="block", id="block:own", assignment="field", layout_block="ILB9"),
            field(layer="block", id="block:unnamed", assignment="virtual", layout_block="ILB53"),
        ]
        kept = beans.Beans("IB:AUTO:0052", "ILB52")
        beans.check_numbers_kept(rows, beans.NameMemory({"block:a": kept}, set()))
        with self.assertRaisesRegex(MapError, "block:a has no number in .*; add its row: id block:a, number 52$"):
            beans.check_numbers_kept(rows, beans.NameMemory({}, set()))
        with self.assertRaisesRegex(MapError, "numbers block:gone, which is no staging block"):
            beans.check_numbers_kept(rows, beans.NameMemory({"block:a": kept, "block:gone": kept}, set()))
        with self.assertRaises(MapError) as renamed:
            beans.check_numbers_kept(rows, beans.NameMemory({"block:gone": kept}, set()))
        self.assertIn("block:a has no number in", str(renamed.exception))
        self.assertIn("move its old row's id to the new id", str(renamed.exception))
        self.assertIn("numbers block:gone,", str(renamed.exception))
        self.assertNotIn("number 52", str(renamed.exception))


class ReExports(unittest.TestCase):
    def test_staging_re_exports_its_keys_and_bean_numbers(self):
        for module, names in (
            (level_keys, ("end_switches", "helix_ends", "level_keys", "line_cp", "part_row", "piece_keys")),
            (level_keys, ("piece_trials", "staging_keys", "staging_trials", "level_trials", "BandRows", "BandRefs")),
            (beans, ("BEAN_NAME", "PART_BLOCK_FIRST", "Beans", "NameMemory", "part_bean_names")),
            (beans, ("staging_part_names", "taken_bean_names")),
        ):
            for name in names:
                with self.subTest(name=name):
                    self.assertIs(getattr(staging, name), getattr(module, name))


class TrackEnds(unittest.TestCase):
    def test_end_switches_are_the_switch_ends_in_number_order_once(self):
        track = {"ends": (("sw", "23"), ("sw", "7"))}
        self.assertEqual(level_keys.end_switches(track), ["7", "23"])
        self.assertEqual(level_keys.end_switches({"ends": (("sw", "5"), ("sw", "5"))}), ["5"])
        self.assertEqual(level_keys.end_switches({"ends": (("sw", "5"), ("bumper", None))}), ["5"])

    def test_a_switch_end_with_no_number_stops(self):
        with self.assertRaisesRegex(MapError, "a switch end with no number"):
            level_keys.end_switches({"ends": (("sw", None), ("sw", "5"))})

    def test_helix_ends_are_both_switch_numbers(self):
        helix = {"Helix Outer": {"block": "Track Helix Outer", "staging_switch": "39", "level_switch": "131A"}}
        self.assertEqual(level_keys.helix_ends(helix), {"Track Helix Outer": {"39", "131"}})

    def test_a_level_switch_with_no_number_stops(self):
        with self.assertRaisesRegex(MapError, "helix track Helix Inner: level_switch 'A1' is no switch number"):
            level_keys.helix_ends({"Helix Inner": {"block": "B", "staging_switch": "40", "level_switch": "A1"}})


class OneRowPerDevice(unittest.TestCase):
    def test_unique_rows_pass(self):
        rows_of.check_unique([{"layer": "fb", "id": "fb:1:N"}, {"layer": "fb", "id": "fb:1:R"}], "rows")

    def test_a_device_given_twice_or_a_row_with_no_id_stops(self):
        rows = [{"layer": "fb", "id": "fb:1:N"}, {"layer": "fb", "id": "fb:1:N"}, {"layer": "block", "id": ""}]
        with self.assertRaisesRegex(MapError, r"^rows: block \(no id\), fb fb:1:N given by no row or by more than "):
            rows_of.check_unique(rows, "rows")


class SwitchSteps(unittest.TestCase):
    """as_built_switch_rows for one switch, over fake wiring rows and field rows."""

    WIRED = {
        ("turnout", "Switch 5"): wire("M2T408"),
        ("fb", "FB Switch 5 N"): wire("M2S410"),
        ("fb", "FB Switch 5 R"): wire("M2S411"),
    }

    @staticmethod
    def rows(wires, owner=None):
        nodes = SimpleNamespace(take_frozen=lambda kind, device: wires.get((kind, device)))
        given = plant.AsBuilt(1, {"5": ["5"]}, {"5": "CP Yard"}, owner or {})
        return bdm.master_rows(plant.as_built_switch_rows(nodes, given))

    def test_a_device_with_no_wiring_row_is_named_by_the_owners_name(self):
        with self.assertRaisesRegex(MapError, "^Yard lead N: no row in wiring.csv, and its level's nodes are as built"):
            self.rows(self.WIRED, {("1", "fb:5:N"): field(user_name="Yard lead N")})

    def test_a_wired_switch_gives_its_turnout_and_feedback_rows(self):
        got = self.rows(self.WIRED)
        self.assertEqual(
            [(r["layer"], r["id"], r["jmri_name"]) for r in got],
            [("turnout", "switch:5", "M2T408"), ("fb", "fb:5:N", "M2S410"), ("fb", "fb:5:R", "M2S411")],
        )
        self.assertEqual([r["cp"] for r in got[1:]], ["CP Yard", "CP Yard"])  # the feedback: its interlocking
        self.assertTrue(all(r["description"] and r["written_by"] == rows_of.WRITER for r in got))

    def test_the_owners_dcc_address_gives_an_alias_row(self):
        got = self.rows(self.WIRED, {("1", "switch:5"): field(dcc="23")})
        alias = [r for r in got if r["id"] == "dcc:5"]
        self.assertEqual(len(alias), 1)
        self.assertEqual(alias[0]["notes"], "LCC alias of Switch 5 (M2T408)")

    def bound(self, **owned):
        """check_staging_bindings over switch 5's rows with the owner's cells ({id: cells}) over them."""
        made = self.rows(self.WIRED)
        rows = [bdm.owner_over(r, owned.get(r["id"].replace(":", "_"))) for r in made]
        bdm.check_staging_bindings(rows, made)

    def test_a_device_bound_by_neither_its_address_nor_its_name_stops(self):
        for cells in (
            {"system_name": "M2T999", "jmri_name": "M2T999"},
            {"jmri_name": "IT:HART:9"},
            {"user_name": "Yard lead", "jmri_name": "Switch 5", "assignment": "virtual"},
        ):
            with (
                self.subTest(cells=cells),
                self.assertRaisesRegex(
                    MapError, rf"\(id switch:5\): its jmri_name '{cells['jmri_name']}' is neither .* address M2T408$"
                ),
            ):
                self.bound(switch_5=field(**cells))

    def test_every_wrong_binding_is_named_at_once(self):
        with self.assertRaisesRegex(MapError, r"id switch:5\).*M2T408; .*staging fb FB Switch 5 N \(id fb:5:N\)"):
            self.bound(switch_5=field(jmri_name="Old"), fb_5_N=field(jmri_name="FB Old"))

    def test_a_name_changed_with_its_binding_or_a_cleared_binding_passes(self):
        self.bound(switch_5=field(user_name="Yard lead", jmri_name="Yard lead"))
        self.bound(switch_5=field(user_name="Yard lead"))


class BlockSteps(unittest.TestCase):
    """as_built_level_rows over a fake block layer: the stops no committed drawing reaches."""

    @staticmethod
    def given(**changed) -> as_built.AsBuiltBlocks:
        track = {"name": "Track 1-3", "ends": (("sw", "1"), ("sw", "3")), "cm": 20.0, "loop": False}
        part = {"part_of": "OS Switch 1", "level": 1, "track": track, "cm": 20.0, "why": "the rule"}
        pin = inputs.StagingPin(2, "OS Switch 1", 4, 0, "os:1")
        return as_built.AsBuiltBlocks(
            level=1,
            lay=SimpleNamespace(parts={"Track 1-3": part}, tracks={}),
            blocks={"OS Switch 1"},
            trials={"OS Switch 1": "OS Switch 1", "Track 1-3": "Track 1A-3A"},
            ids={"OS Switch 1": "os:1", "Track 1-3": "block:1A-3A"},
            cp_of={},
            field={},
            pins=[pin],
            wired={pin.id: pin},
            places=inputs.Places({}, {}, {}, {}),
            helix={},
            numbers=beans.NameMemory({}, set()),
            bad=[],
        )._replace(**changed)

    def test_a_part_takes_its_blocks_detector(self):
        block, part, detector = as_built.as_built_level_rows(self.given())
        self.assertEqual((block["id"], block["node"]), ("os:1", "4"))
        self.assertEqual((detector["id"], detector["blocks"]), ("det:os:1", "OS Switch 1"))
        self.assertEqual(
            part["jmri_comment"],
            "Part of OS Switch 1, the track from Switch 1 to Switch 3; occupancy Block 4-1 / M2S400",
        )

    def test_a_block_with_no_id_and_its_part_with_no_detector_stop_together(self):
        with self.assertRaises(MapError) as cm:
            as_built.as_built_level_rows(self.given(ids={"Track 1-3": "block:1A-3A"}))
        self.assertIn("staging block OS Switch 1: the plan gives it no ends, so no device ID", str(cm.exception))
        self.assertIn("staging part Track 1-3: its block OS Switch 1 has no row", str(cm.exception))

    def test_an_os_block_takes_any_role_of_the_owners_but_a_line_role(self):
        for role in ("os", "xover_corner", "home"):
            as_built.as_built_level_rows(self.given(field={("1", "os:1"): self.owned(role=role)}))
        for role in devices.LINE_ROLES:
            with (
                self.subTest(role=role),
                self.assertRaisesRegex(
                    MapError, rf"block OS Switch 1 \(id os:1\): an OS block cannot take the line role '{role}'"
                ),
            ):
                as_built.as_built_level_rows(self.given(field={("1", "os:1"): self.owned(role=role)}))

    def test_an_owners_comment_that_reads_as_wiring_stays_a_comment(self):
        words = {("1", "os:1"): self.owned(jmri_comment="Node: 4 lead; {occupancy}")}
        block, part, _detector = as_built.as_built_level_rows(self.given(field=words))
        self.assertEqual((block["wiring"], block["jmri_comment"]), ("", "Node: 4 lead; occupancy Block 4-1 / M2S400"))
        self.assertTrue(part["jmri_comment"].endswith("; occupancy Block 4-1 / M2S400"))

    @staticmethod
    def owned(**cells):
        return field(level="1", layer="block", id="os:1", **cells)

    def test_two_blocks_with_one_id_or_a_taken_number_stop(self):
        with self.assertRaisesRegex(MapError, "^staging's block and occupancy rows: block os:1 given by no row or by"):
            as_built.as_built_level_rows(self.given(ids={"OS Switch 1": "os:1", "Track 1-3": "os:1"}))
        held = beans.NameMemory({"block:1A-3A": beans.Beans("IB:AUTO:0052", "ILB52")}, {"ILB52"})
        with self.assertRaisesRegex(MapError, "^staging parts: Track 1-3: its row has layout_block ILB52, which"):
            as_built.as_built_level_rows(self.given(numbers=held))


class CommittedRows(unittest.TestCase):
    """staging_switch_rows over the committed files: one row per device, in layer then name order."""

    def test_the_committed_switch_rows_are_one_per_device(self):
        rows = bdm.staging_switch_rows(devices.Files.here())
        rows_of.check_unique(rows, "staging's turnout and feedback rows")
        order = [(devices.LAYERS.index(r["layer"]), staging.natural(r["user_name"])) for r in rows]
        self.assertEqual(order, sorted(order))
        self.assertEqual({r["layer"] for r in rows}, {"turnout", "fb"})


if __name__ == "__main__":
    unittest.main()
