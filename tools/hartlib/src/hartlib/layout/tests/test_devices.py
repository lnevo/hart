"""hartlib.layout.devices: the device master, its dictionary, the checks, the parts, unplaced devices and staging facts."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices as D  # noqa: E402
from devices_fixtures import (  # noqa: E402,F401
    BEAN,
    OTHER,
    REAL,
    blank,
    mast,
    problems,
    setUpModule,
    tearDownModule,
    turnout,
    unplaced,
)


def old_form(rows, levels=("1",)) -> list[dict]:
    """The device-map rows of `levels` (device_map_rows) each with its role and id, as a writer gives them to
    outputs_after."""
    return [
        dict(D.device_map_row(r), role=r["role"], id=r["id"])
        for r in rows
        if r["level"] in levels and r["role"] not in D.OUT_OF_MAPS
    ]


class TheCommittedMaster(unittest.TestCase):
    def test_it_loads_and_every_row_has_a_description_and_a_known_writer(self):
        rows = D.load()
        self.assertGreater(len(rows), 700)
        self.assertTrue(all(r.description.strip() for r in rows))
        self.assertLessEqual({r.written_by for r in rows}, {""} | set(D.WRITERS))

    def test_the_three_generated_files_are_what_it_generates(self):
        self.assertEqual(D.stale(), [])

    def test_the_dictionary_describes_every_column_and_only_those(self):
        self.assertEqual(list(D.read_dictionary(REAL.dictionary)), list(D.COLUMNS))

    def test_levels_are_one_structure_and_hold_spares_and_status_beans(self):
        rows = D.load()
        self.assertEqual({r.level_cell for r in rows if not D.is_unplaced(r)}, {"1", "2", "3"})
        self.assertEqual({r.user_name for r in rows if r.role == "spare"}, {"unused Block 2-2", "unused Block 3-8"})
        self.assertEqual(
            {r.user_name for r in rows if r.role == "panel_status"},
            {"Bridge HBLOOP", "SML Mode", "Track Power", "Turnout FB status"},
        )

    def test_the_command_checks_the_checkout(self):
        self.assertEqual(D.main(["check"]), 0)


class TheMasterAgainstTables(unittest.TestCase):
    """The guards the old public name map had against tables.xml, now on the master."""

    @classmethod
    def setUpClass(cls):
        import xml.etree.ElementTree as ET
        from hartlib.layout import paths

        root = ET.parse(paths.REPO_TABLES_XML).getroot()
        cls.rows = D.load()
        cls.system_names = {e.text.strip() for e in root.iter("systemName") if e.text}

        def beans(tag):
            return [
                ((e.findtext("systemName") or "").strip(), (e.findtext("userName") or "").strip())
                for e in root.iter(tag)
            ]

        cls.turnouts, cls.blocks, cls.heads = beans("turnout"), beans("block"), beans("signalhead")
        cls.masts = beans("signalmast") + beans("virtualsignalmast")
        cls.names = {layer: {r.user_name for r in cls.rows if r.layer == layer} for layer in D.LAYERS}

    def test_every_live_user_name_on_a_turnout_block_mast_or_head_has_a_row(self):
        missing = [
            f"{layer} {user} ({system})"
            for layer, beans in (
                ("turnout", [b for b in self.turnouts if b[0].startswith("M2T")]),
                ("block", self.blocks),
                ("mast", self.masts),
                ("head", [b for b in self.heads if b[0].startswith("IH")]),
            )
            for system, user in beans
            if user and user not in self.names[layer]
        ]
        self.assertEqual(missing, [])

    def test_every_field_device_system_name_is_in_tables_xml(self):
        missing = [
            f"{r.user_name} {r.system_name}"
            for r in self.rows
            if r.assignment == "field"
            and r.system_name.startswith(("M2T", "M2S", "IH", "MTT"))
            and r.system_name not in self.system_names
        ]
        self.assertEqual(missing, [])

    def test_field_rows_for_wired_hardware_carry_a_comment(self):
        bare = [
            f"{r.layer} {r.user_name}"
            for r in self.rows
            if r.assignment == "field"
            and r.system_name.startswith(("M2T", "M2S", "IH", "MTT"))
            and not (r.wiring or r.jmri_comment)
            and not D.is_unplaced(r)
        ]  # kept as the Store had it
        self.assertEqual(bare, [])

    def test_mtt_100_to_119_are_lcc_aliases_named_dcc_switch(self):
        by_system = {r.system_name: r for r in self.rows if r.system_name.startswith("MTT")}
        wrong = [
            name
            for name in (f"MTT{n}" for n in range(100, 120))
            if name not in by_system
            or by_system[name].role != "lcc_alias"
            or not by_system[name].user_name.startswith("DCC Switch ")
        ]
        self.assertEqual(wrong, [])

    def test_mast_comments_name_the_protected_switch(self):
        masts = {r.user_name: r for r in self.rows if r.layer == "mast" and r.level == 1}
        self.assertEqual(masts["Mast 2L"].jmri_comment, "Brick Plane | Switch 1")
        self.assertEqual(masts["Mast 67"].jmri_comment, "Princess")


class TheDictionary(unittest.TestCase):
    def read(self, text: str):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "devices.columns.csv"
            p.write_text(text, encoding="utf-8")
            return D.read_dictionary(p)

    def full(self) -> str:
        return "column,file,description\n" + "".join(f"{c},{D.column_file(c)},text\n" for c in D.COLUMNS)

    def test_a_complete_dictionary_reads(self):
        self.assertEqual(set(self.read(self.full())), set(D.COLUMNS))

    def test_a_column_with_no_description_fails(self):
        text = self.full().replace("cp,field,text\n", "cp,field,\n")
        with self.assertRaisesRegex(D.DevicesError, "cp has no description"):
            self.read(text)

    def test_a_master_column_missing_from_the_dictionary_fails(self):
        with self.assertRaisesRegex(D.DevicesError, "dir is a master column with no description"):
            self.read(self.full().replace("dir,generated,text\n", ""))

    def test_a_described_column_the_master_lacks_fails(self):
        with self.assertRaisesRegex(D.DevicesError, "colour is described but is no master column"):
            self.read(self.full() + "colour,generated,text\n")

    def test_a_column_described_twice_or_a_bad_header_fails(self):
        with self.assertRaisesRegex(D.DevicesError, "cp is described twice"):
            self.read(self.full() + "cp,field,again\n")
        with self.assertRaisesRegex(D.DevicesError, "header is column,file,description"):
            self.read("name,text\n")

    def test_a_column_in_the_wrong_file_fails(self):
        """The file column says which file may hold a column: the key and FIELD_COLUMNS the field file, the rest the
        generated file alone."""
        self.assertEqual(
            {c for c in D.COLUMNS if D.column_file(c) == "field"}, set(D.KEY) | set(D.FIELD_HELD) | set(D.FIELD_COLUMNS)
        )
        with self.assertRaisesRegex(D.DevicesError, "wiring is in file 'generated', not 'field'"):
            self.read(self.full().replace("wiring,generated,", "wiring,field,"))

    def test_a_missing_file_fails(self):
        with self.assertRaisesRegex(D.DevicesError, "cannot read it"):
            D.read_dictionary(Path("/nonexistent/devices.columns.csv"))


class TheChecks(unittest.TestCase):
    def test_valid_rows_pass(self):
        D.check_rows([turnout(), mast()])

    def test_a_value_outside_its_allowed_set_fails(self):
        for col, bad in (
            ("level", "4"),
            ("layer", "relay"),
            ("role", "gizmo"),
            ("assignment", "alias"),
            ("written_by", "by_hand.py"),
        ):
            with self.subTest(col):
                row = turnout()
                row[col] = bad
                self.assertIn(col if col != "level" else "level", problems([row]))

    def test_an_empty_description_or_name_fails(self):
        self.assertIn("description is empty", problems([turnout() | {"description": " "}]))
        self.assertIn("user_name is empty", problems([turnout("")]))

    def test_the_same_level_layer_and_name_twice_fails_but_another_level_may_share_a_name(self):
        self.assertIn(
            "Switch 1 (level 1, turnout): the same level, layer and user_name twice", problems([turnout(), turnout()])
        )
        D.check_rows([turnout(), turnout() | {"level": "2", "system_name": "M2T9", "jmri_name": "M2T9"}])

    def test_a_virtual_turnout_and_its_lcc_alias_may_share_a_jmri_name(self):
        virtual = turnout("Switch 101", assignment="virtual", jmri_name="IT:HART:C3:101", level="2")
        alias = virtual | {"user_name": "DCC Switch 101", "role": "lcc_alias", "system_name": "MTT120", "id": "dcc:101"}
        D.check_rows([virtual, alias])
        self.assertIn(
            "jmri_name 'IT:HART:C3:101' is Switch 101 (level 2, turnout)'s",
            problems([virtual, virtual | {"user_name": "Switch 103"}]),
        )

    def test_field_rows_have_system_name_equal_to_jmri_name(self):
        row = turnout(jmri_name="M2T409")
        row["role"] = "fb"
        self.assertIn("field, but system_name 'M2T408' is not jmri_name 'M2T409'", problems([row]))

    def test_a_field_turnout_the_tables_bind_by_its_user_name_is_the_one_exception(self):
        D.check_rows([turnout(jmri_name="Switch 1")])

    def test_field_needs_names_and_none_has_no_jmri_name(self):
        self.assertIn("a field device needs", problems([turnout(system_name="")]))
        self.assertIn("assignment none, but jmri_name", problems([turnout(assignment="none")]))
        self.assertIn("a virtual device needs a jmri_name", problems([turnout(assignment="virtual", jmri_name="")]))

    def test_spare_goes_with_role_spare_and_has_its_detector_name(self):
        row = blank(
            level="1",
            layer="occupancy",
            role="turnout",
            user_name="unused",
            assignment="spare",
            system_name="M2S201",
            jmri_name="M2S201",
            description="x",
        )
        self.assertIn("assignment spare and role spare go together", problems([row]))
        row = row | {"role": "spare", "jmri_name": ""}
        self.assertIn("a spare detector has its M2S name", problems([row]))

    def test_panel_status_goes_with_the_panel_items_writer(self):
        row = blank(
            level="1",
            layer="sensor",
            role="panel_status",
            user_name="SML Mode",
            assignment="virtual",
            system_name="IS:SML_MODE",
            jmri_name="IS:SML_MODE",
            description="x",
        )
        self.assertIn("role panel_status and written_by panel_items.json go together", problems([row]))
        D.check_rows([row | {"written_by": "panel_items.json"}])

    def test_only_a_line_block_lists_places_in_cp(self):
        self.assertIn(
            "cp 'Brick;Plane' is a list, but a turnout sits in one control point", problems([turnout(cp="Brick;Plane")])
        )
        D.check_rows(
            [
                blank(
                    level="1",
                    layer="block",
                    role="track",
                    user_name="Track X",
                    assignment="none",
                    cp="Brick;Plane",
                    description="x",
                )
            ]
        )
        self.assertEqual(D.cp_list({"cp": "Brick;Plane"}), ["Brick", "Plane"])
        self.assertEqual(D.cp_list({"cp": ""}), [])

    def test_a_row_has_one_comment(self):
        self.assertIn("wiring and jmri_comment are both set", problems([turnout(jmri_comment="x")]))

    def test_the_name_map_copy_is_gone(self):
        """The six pnm_ columns (the name map's copy, R9e) are no master columns: their facts are in cp, system_name,
        dcc, wiring, jmri_comment and notes."""
        self.assertFalse([c for c in D.COLUMNS if c.startswith("pnm_")])
        self.assertFalse(hasattr(D, "name_map_lines"))

    def test_rows_out_of_order_fail(self):
        self.assertIn("out of order", problems([mast(), turnout()]))
        hand_after_writer = [
            mast(),
            mast("Mast 4L", system_name="IF$vsm:basic:one-low($2)", jmri_name="IF$vsm:basic:one-low($2)")
            | {"written_by": ""},
        ]
        self.assertIn("out of order", problems(hand_after_writer))


def block(user="OS Switch 9", **cells) -> dict:
    return blank(
        **{
            **dict(
                level="1",
                layer="block",
                role="os",
                user_name=user,
                assignment="field",
                system_name="IB:AUTO:0040",
                jmri_name="IB:AUTO:0040",
                layout_block="ILB40",
                written_by="build_device_map.py",
                description="Block.",
            ),
            **cells,
        }
    )


def part(user="Track 9-11", part_of="OS Switch 9", **cells) -> dict:
    return blank(
        **{
            **dict(
                level="1",
                layer="block",
                role="part",
                user_name=user,
                assignment="none",
                part_of=part_of,
                written_by="build_device_map.py",
                description="Part.",
            ),
            **cells,
        }
    )


class TheParts(unittest.TestCase):
    """A block row with part_of is a piece of track inside another block: it makes no JMRI block,
    layout block or occupancy row of its own, and the block it names exists and is no part itself."""

    def test_a_part_of_an_existing_block_passes(self):
        D.check_rows([block(), part()])

    def test_role_part_and_part_of_go_together(self):
        self.assertIn("role part and part_of go together", problems([block(), part(role="track")]))
        self.assertIn("role part and part_of go together", problems([block(), part(part_of="")]))

    def test_only_a_block_row_is_a_part(self):
        self.assertIn("part_of is for a block row", problems([block(), part(layer="occupancy")]))

    def test_a_part_has_no_detector_of_its_own_on_every_level(self):
        """One rule for every level: a part is a JMRI block whose occupancy sensor is its block's,
        so it has no detector, wiring, node or DCC address of its own, and no field assignment."""
        for level in ("1", "2"):
            home = (
                block(level=level)
                if level == "1"
                else block(level="2", assignment="none", system_name="", jmri_name="", layout_block="")
            )
            for col, value in (
                ("assignment", "field"),
                ("node", "4"),
                ("detector", "wired"),
                ("wiring", "Node: 4 Block: 2"),
                ("dcc", "100"),
            ):
                with self.subTest(level=level, col=col):
                    self.assertIn(
                        "a part has no detector of its own", problems([home, part(level=level, **{col: value})])
                    )

    def test_a_part_may_be_a_jmri_block_of_its_own_on_every_level(self):
        # main and upper's links and staging's 16 pieces: a JMRI block and layout block whose
        # sensor is its block's
        main = block(level="2", assignment="none", system_name="", jmri_name="", layout_block="")
        D.check_rows(
            [main, part(level="2", system_name="IB9", jmri_name="IB9", layout_block="ILB9", assignment="virtual")]
        )
        D.check_rows([block(), part(jmri_name="IB:AUTO:0099", layout_block="ILB99", assignment="virtual")])

    def test_a_parts_description_is_the_same_on_every_level(self):
        for level in ("1", "2"):
            self.assertEqual(
                D.describe(part(level=level)),
                "Piece Track 9-11 of block OS Switch 9: a JMRI block of its own on OS Switch 9's occupancy sensor.",
            )
        self.assertFalse(hasattr(D, "STAGING_LEVELS"))

    def test_the_block_it_names_is_on_the_parts_own_level(self):
        other = block(level="2", assignment="none", system_name="", jmri_name="", layout_block="")
        self.assertIn("part_of 'OS Switch 9' is no block row", problems([part(), other]))
        # a level 2 part that has a level 1 block's name is no part of a chain on level 1
        other11 = other | {"user_name": "OS Switch 11", "id": "os:11"}
        D.check_rows([block(), part(), other11, part(level="2", user_name="OS Switch 9", part_of="OS Switch 11")])

    def test_the_block_it_names_must_exist(self):
        self.assertIn("part_of 'OS Switch 11' is no block row", problems([block(), part(part_of="OS Switch 11")]))

    def test_a_part_of_a_part_is_refused_so_no_chain_or_cycle(self):
        chain = [block(), part(), part("Track 7-9", part_of="Track 9-11")]
        self.assertIn("part_of 'Track 9-11' is itself a part", problems(chain))
        cycle = [part("Track 1-3", part_of="Track 3-5"), part("Track 3-5", part_of="Track 1-3")]
        self.assertIn("itself a part", problems(cycle))

    def test_a_start_is_one_its_layer_takes_on_a_row_with_a_bean(self):
        """start (naming-layers step 9): inactive on a detector, closed or thrown on a turnout, on a row with a bean of
        its own (a jmri_name, not an LCC alias); empty anywhere else."""
        D.check_rows([turnout(start="thrown"), mast(bean_comment="any words")])
        self.assertIn(
            "start 'inactive' is not one a turnout row takes (closed, thrown)", problems([turnout(start="inactive")])
        )
        self.assertIn("start 'closed' is not one a mast row takes (none)", problems([mast(start="closed")]))
        self.assertIn(
            "start is set, but the row makes no bean of its own", problems([turnout(role="lcc_alias", start="closed")])
        )
        self.assertIn(
            "start is set, but the row makes no bean of its own",
            problems([turnout(assignment="none", system_name="", jmri_name="", start="closed")]),
        )

    def test_the_device_maps_leave_parts_out(self):
        self.assertIn("part", D.OUT_OF_MAPS)
        self.assertIn("a JMRI block of its own", D.describe(part()))


class TheUnplacedDevices(unittest.TestCase):
    """A device added in PanelPro and not on the layout yet has no level, cp or role, and carries its Store beans in
    jmri_bean; it comes after every level's rows."""

    def test_a_level_less_row_with_its_bean_passes(self) -> None:
        D.check_rows([turnout(), unplaced()])

    def test_no_level_needs_a_bean(self) -> None:
        self.assertIn("or empty for a device kept by its jmri_bean", problems([unplaced(jmri_bean="")]))

    def test_a_row_with_a_level_has_no_bean(self) -> None:
        self.assertIn("jmri_bean is for a level-less device", problems([turnout(jmri_bean=BEAN)]))

    def test_a_level_less_row_has_no_cp_role_or_writer_yet(self) -> None:
        got = problems([unplaced(cp="Brick", role="turnout", written_by="build_device_map.py")])
        self.assertIn("has no cp, role, written_by", got)

    def test_its_bean_is_its_own(self) -> None:
        self.assertIn("holds no bean named 'MTT998'", problems([unplaced(system_name="MTT998", jmri_name="MTT998")]))
        self.assertIn("not JSON", problems([unplaced(jmri_bean="{")]))

    def test_it_comes_after_every_level(self) -> None:
        self.assertIn("out of order", problems([unplaced(), turnout()]))


class TheStagingFacts(unittest.TestCase):
    """What the pnm_ columns held that the master's own columns lacked, now in them."""

    @classmethod
    def setUpClass(cls):
        cls.rows = {(r.level_cell, r.layer, r.user_name): r.cells() for r in D.load()}

    def test_a_line_blocks_cp_lists_the_places_it_joins(self):
        """The stations (or control points) of the switches at a line block's two ends,
        plus a station whose tracks name it, in stations.csv's order; its sensor has its block's."""
        cp = lambda layer, name, level="1": self.rows[(level, layer, name)]["cp"]  # noqa: E731
        self.assertEqual(cp("block", "Track Main East"), "Barn;East End")
        self.assertEqual(cp("block", "Track Main West"), "Brick Plane;East End")
        self.assertEqual(cp("block", "Track East Ext"), "Brick Plane;Barn")
        self.assertEqual(cp("block", "Track W-1"), "Brick Plane;West Yard")  # West Yard lists W-1 too
        self.assertEqual(cp("occupancy", "BS EH-1"), "Barn;Engine House")  # was empty
        # one block across the levels: each row lists its own level's place first
        self.assertEqual(cp("block", "Track Helix Inner"), "Princess;CP 127")
        self.assertEqual(cp("block", "Track Helix Outer"), "Princess;CP 127")
        self.assertEqual(cp("block", "Track Helix Inner", "3"), "CP 127;Princess")
        self.assertEqual(cp("occupancy", "BS Helix Inner", "3"), "CP 127;Princess")
        self.assertEqual(cp("block", "Track Helix Outer", "2"), "CP 127;Princess")
        self.assertEqual(cp("block", "Track 127-221", "3"), "CP 201;CP 127")  # upper's CP first
        self.assertEqual(cp("block", "Track 119-123", "2"), "CP 107;CP 123")

    def test_every_sensor_has_its_blocks_cp_and_only_a_line_block_a_list(self):
        blocks = {(r["level"], r["user_name"]): r["cp"] for r in self.rows.values() if r["layer"] == "block"}
        for r in self.rows.values():
            if r["layer"] == "occupancy" and r["role"] != "spare":
                self.assertEqual(r["cp"], blocks[(r["level"], r["blocks"])], r["user_name"])
            if D.LIST in r["cp"]:
                self.assertIn(r["role"], D.LINE_ROLES, r["user_name"])

    def test_the_old_name_maps_notes_kept_their_facts(self):
        """The internal heads' note and the alias's turnout and address, which the pnm_notes held."""
        rows = [r for k, r in self.rows.items() if k[0] == "1"]
        internal = [r for r in rows if r["layer"] == "head" and r["assignment"] == "virtual"]
        self.assertEqual({r["notes"] for r in internal}, {"internal, not wired"})
        turnouts = {r["user_name"]: r["system_name"] for r in rows if r["role"] == "turnout"}
        aliases = [r for r in rows if r["role"] == "lcc_alias"]
        self.assertEqual(len(aliases), 20)
        for r in aliases:
            sw = r["user_name"].removeprefix("DCC ")
            self.assertEqual(r["notes"], f"LCC alias of {sw} ({turnouts[sw]})")

    def test_head_6lb_says_it_is_one_high_head(self):
        self.assertEqual(
            self.rows[("1", "head", "Head 6LB")]["notes"], "one high head (owner 2026-11-19); IH433 dropped"
        )


if __name__ == "__main__":
    unittest.main()
