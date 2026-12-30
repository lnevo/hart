"""device_map_rows: the row makers' columns and refusals, bean_cells' comments and refusals on small rows, and
follow_swaps' copies. The whole-map behaviour is pinned by build_device_map.py --check and test_swap_by_row.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")

import device_map_rows as rows  # noqa: E402
from device_map_records import DeviceMapRow  # noqa: E402
from map_error import MapError  # noqa: E402
from hartlib.layout import devices, level_devices  # noqa: E402
from hartlib.layout import railroad  # noqa: E402

NOTE = level_devices.VIRTUAL_NOTE


def row(**cells: str) -> dict[str, str]:
    """A main-level master row with the cells bean_cells and follow_swaps read, `cells` over the defaults."""
    base = dict(
        level="2",
        layer="block",
        role="track",
        id="",
        assignment="virtual",
        user_name="",
        system_name="",
        jmri_name="",
        jmri_comment="",
        cp="",
        part_of="",
        notes="",
        wiring="",
        dcc="",
        node="",
        description="",
        **dict.fromkeys(railroad.DEVICE_FACTS, ""),
    )
    return {**base, **cells}


class DeviceRow(unittest.TestCase):
    def test_every_column_of_the_record_and_the_facts_given(self) -> None:
        mast = rows.Device(2, "CP 107", "mast", "Mast 108L", "home", "mast:107:A:west")
        got = rows.device_row(mast, dir="west", facing="Track 107-109")
        self.assertEqual(set(got), set(DeviceMapRow.__annotations__))
        self.assertEqual(
            {c: got[c] for c in railroad.DEVICE_FACTS},
            dict.fromkeys(railroad.DEVICE_FACTS, "") | {"dir": "west", "facing": "Track 107-109"},
        )

    def test_the_fact_columns_are_the_records(self) -> None:
        base = {
            "level",
            "cp",
            "layer",
            "id",
            "user_name",
            "system_name",
            "jmri_name",
            "node",
            "dcc",
            "comment",
            "trial_name",
            "notes",
            "role",
        }
        self.assertEqual(set(DeviceMapRow.__annotations__) - base, set(railroad.DEVICE_FACTS))

    def test_a_column_that_is_no_fact_stops(self) -> None:
        with self.assertRaisesRegex(MapError, r"mast Mast 108L: unknown fact columns \['colour'\]"):
            rows.device_row(rows.Device(2, "", "mast", "Mast 108L", "home", "m"), colour="red")


class BeanCells(unittest.TestCase):
    def setUp(self) -> None:
        self.det = row(
            layer="occupancy",
            role="detector",
            id="det:1",
            user_name="BS 107",
            jmri_name="IS:B:107",
            blocks="Track 107; OS Switch 107",
            system_name="M2S3305",
        )
        self.block = row(layer="block", id="block:1", user_name="Track 107", jmri_comment="CP 107")
        self.mast = row(
            layer="mast",
            role="home",
            id="mast:107:A:west",
            user_name="Mast 108L",
            cp="CP 107",
            switch="107",
            dir="west",
            jmri_name="IF$shsm:basic:one-searchlight(IH:HART:C3:108L)",
            system_name="IF$shsm:basic:one-searchlight(IH3332)",
        )
        self.head = row(
            layer="head", role="head", id="mast:107:A:west:single", user_name="Head 108L", jmri_name="IH:HART:C3:108L"
        )

    def cells(self, *given: dict[str, str]) -> dict[str, tuple[str, str]]:
        return {r["user_name"]: (r["start"], r["bean_comment"]) for r in rows.bean_cells(list(given))}

    def test_each_layers_comment(self) -> None:
        got = self.cells(self.det, self.block, self.mast, self.head)
        self.assertEqual(got["BS 107"], ("inactive", f"{NOTE} | planned M2S3305 (draft)"))
        self.assertEqual(got["Track 107"], ("", "BS 107 / IS:B:107; CP 107"))
        self.assertEqual(
            got["Mast 108L"], ("", "CP 107 | Switch 107 | West | planned IF$shsm:basic:one-searchlight(IH3332) (draft)")
        )
        self.assertEqual(got["Head 108L"], ("", f"CP 107 | Switch 107 | {NOTE} | planned IH3332 (draft)"))

    def test_a_row_that_makes_no_bean_has_its_cells_emptied(self) -> None:
        lower_level = row(level="1", layer="block", user_name="Track 1", start="x", bean_comment="y")
        self.assertEqual(self.cells(lower_level), {"Track 1": ("", "")})

    def test_a_field_detector_starts_as_it_reports_and_names_its_wiring(self) -> None:
        det = dict(self.det, assignment="field", wiring="Node: 4 Sensor: 3")
        self.assertEqual(self.cells(det)["BS 107"], ("", "Node: 4 Sensor: 3"))

    def test_a_block_no_detector_names_stops(self) -> None:
        with self.assertRaisesRegex(MapError, "block Track 9 .level 2.: no detector row names it"):
            rows.bean_cells([row(layer="block", id="block:9", user_name="Track 9")])
        with self.assertRaisesRegex(MapError, "no detector row names its block Track 9"):
            rows.bean_cells([row(layer="block", id="block:9#1", user_name="Track 9 1", part_of="Track 9")])

    def test_a_head_with_no_mast_row_stops(self) -> None:
        with self.assertRaisesRegex(MapError, r"head Head 108L \(mast:107:A:west:single\): no mast row of its id"):
            rows.bean_cells([self.head])

    def test_a_thrown_switch_with_no_turnout_row_stops(self) -> None:
        with self.assertRaisesRegex(MapError, "switches 125 start Thrown"):
            rows.bean_cells([self.det, self.block], frozenset({"125"}))


class FollowSwaps(unittest.TestCase):
    def test_rows_with_no_swap_come_back_as_copies_with_the_same_cells(self) -> None:
        given = [row(layer="block", id="block:1", user_name="Track 107")]
        got = rows.follow_swaps(given, {})
        self.assertEqual(got, given)
        self.assertIsNot(got[0], given[0])

    def test_a_mast_whose_head_row_is_missing_stands_as_it_is(self) -> None:
        mast = row(layer="mast", id="mast:107:A:west", jmri_name="IF$shsm:basic:one-searchlight(IH:HART:C3:108L)")
        self.assertIs(rows.mast_on_heads(mast, {}), mast)


class RowMakers(unittest.TestCase):
    def test_a_switch_gives_its_turnout_alias_and_feedback(self):
        got = rows.switch_device_rows(
            rows.SwitchSpec(1, "Brick", "7", ["7", "7"], "117", "M2T1308", alias_notes="LCC alias"),
            rows.Wired("M2T1308", 13, "Node: 13 Turnout: 0"),
            {
                "N": rows.Wired("M2S1367", 13, "Node: 13 Sensor: 0"),
                "R": rows.Wired("M2S1368", 13, "Node: 13 Sensor: 1"),
            },
        )
        self.assertEqual(
            [(r["id"], r["user_name"], r["jmri_name"], r["role"]) for r in got],
            [
                ("switch:7", "Switch 7", "M2T1308", "turnout"),
                ("dcc:7", "DCC Switch 7", "MTT117", "lcc_alias"),
                ("fb:7:N", "FB Switch 7 N", "M2S1367", "fb"),
                ("fb:7:R", "FB Switch 7 R", "M2S1368", "fb"),
            ],
        )
        self.assertEqual(got[0]["trial_name"], "Switch 7")  # the two halves' labels, once
        bare = rows.switch_device_rows(
            rows.SwitchSpec(1, "", "9", ["9"], "", ""),
            rows.Wired("M2T1310", 13, ""),
            {"N": rows.Wired("M2S1", 13, ""), "R": rows.Wired("M2S2", 13, "")},
            alias=False,
        )
        self.assertEqual([r["id"] for r in bare], ["switch:9", "fb:9:N", "fb:9:R"])
        self.assertEqual(bare[1]["jmri_name"], "")  # DIRECT feedback: no sensor of its own

    def test_a_switchs_rows_take_the_shape_of_its_turnouts_assignment(self):
        # why: Naming-layers step 14: a field turnout's alias is a turnout of its own and its feedback sensors; a virtual
        # why: one's alias names its bean and its feedback has none, on any level.
        self.assertEqual(rows.switch_shape("M2T3308", "123"), ("MTT123", True))
        self.assertEqual(rows.switch_shape("IT:HART:C3:107", "123"), ("IT:HART:C3:107", False))
        main = rows.switch_device_rows(
            rows.SwitchSpec(2, "CP 107", "107", ["107"], 123, "M2T3308"),
            rows.Wired("M2T3308", 33, "Node: 33 Turnout: 0"),
            {"N": rows.Wired("M2S3367", 33, ""), "R": rows.Wired("M2S3368", 33, "")},
        )
        self.assertEqual([r["jmri_name"] for r in main], ["M2T3308", "MTT123", "M2S3367", "M2S3368"])

    def test_a_swap_is_one_cell_the_jmri_name(self):
        # why: Code review of step 14: an owner's row giving only a jmri_name sets the assignment its name gives (a swap is
        # why: one cell, ADR-028), so the alias and feedback follow; an owner's assignment wins; an internal name stays
        # why: virtual.
        gen = dict.fromkeys(devices.COLUMNS, "")
        gen.update(
            level="2",
            layer="turnout",
            role="turnout",
            id="switch:107",
            user_name="Switch 107",
            system_name="M2T3308",
            jmri_name="IT:HART:C3:107",
            assignment="virtual",
            dcc="123",
        )
        field = dict.fromkeys(devices.COLUMNS, "")
        self.assertEqual(rows.owner_over(gen, dict(field, jmri_name="M2T3308"))["assignment"], "field")
        self.assertEqual(rows.owner_over(gen, dict(field, jmri_name="IT:HART:C3:107"))["assignment"], "virtual")
        self.assertEqual(
            rows.owner_over(gen, dict(field, jmri_name="M2T3308", assignment="none"))["assignment"], "none"
        )
        alias = dict(gen, role="lcc_alias", id="dcc:107", user_name="DCC Switch 107", system_name="MTT123")
        got = rows.follow_swaps([rows.owner_over(gen, dict(field, jmri_name="M2T3308")), alias], {})
        self.assertEqual((got[1]["jmri_name"], got[1]["assignment"]), ("MTT123", "field"))

    def test_a_mast_follows_its_swapped_heads_in_one_pass(self):
        # why: mast_on_heads: the mast's name is rebuilt from its heads by ID and place, in one pass, so heads whose names
        # why: trade places (top to the bottom's old name) still land each in its own slot; a mast with no field head, or the
        # why: owner's own mast row, is kept.
        def row(layer, ident, jmri, assignment):
            r = dict.fromkeys(devices.COLUMNS, "")
            r.update(
                level="2",
                layer=layer,
                role="head" if layer == "head" else "home",
                id=ident,
                user_name=ident,
                jmri_name=jmri,
                assignment=assignment,
            )
            return r

        mast = row("mast", "mast:107:B:west", "IF$shsm:basic:two-searchlight(IH3332)(IH3333)", "field")
        top = row("head", "mast:107:B:west:top", "IH3333", "field")  # A->B
        bottom = row("head", "mast:107:B:west:bottom", "IH3334", "field")  # B->C
        heads = {(r["level"], r["id"]): r for r in (top, bottom)}
        self.assertEqual(rows.mast_on_heads(mast, heads)["jmri_name"], "IF$shsm:basic:two-searchlight(IH3333)(IH3334)")
        virtual = row(
            "mast",
            "mast:107:B:west",
            "IF$shsm:basic:two-searchlight(IH:HART:C3:108LA_Top)(IH:HART:C3:108LA_Bottom)",
            "virtual",
        )
        unswapped = {
            k: dict(v, jmri_name=f"IH:HART:C3:108LA_{k[1].rsplit(':', 1)[1].title()}", assignment="virtual")
            for k, v in heads.items()
        }
        self.assertIs(rows.mast_on_heads(virtual, unswapped), virtual)
        got = rows.follow_swaps([virtual, top, bottom], {})
        self.assertEqual(
            (got[0]["jmri_name"], got[0]["assignment"]), ("IF$shsm:basic:two-searchlight(IH3333)(IH3334)", "field")
        )
        own = dict.fromkeys(devices.COLUMNS, "") | {"jmri_name": virtual["jmri_name"]}
        self.assertEqual(rows.follow_swaps([virtual, top, bottom], {("2", "mast:107:B:west"): own})[0], virtual)

    def test_the_owners_values_go_over_the_generated_ones(self):
        gen = dict.fromkeys(devices.COLUMNS, "")
        gen.update(
            level="2",
            layer="block",
            role="spur",
            id="block:103BB-end",
            user_name="Track 103 Spur",
            assignment="none",
            notes="111.0 cm",
            written_by="build_device_map.py",
        )
        gen["description"] = devices.describe(gen)
        self.assertEqual(rows.owner_over(gen, None), gen)
        field = dict.fromkeys(devices.COLUMNS, "")
        field.update(level="2", layer="block", id="block:103BB-end", user_name="Track Coal Spur")
        got = rows.owner_over(gen, field)
        self.assertEqual({c for c in got if got[c] != gen[c]}, {"user_name", "description"})  # empty: no override
        self.assertIn("Track Coal Spur", got["description"])

    def test_a_templated_owner_comment_keeps_the_filled_generated_one(self):
        # why: Code review of step 7: a field jmri_comment with {occupancy} is the builder's to fill: when the generated cell
        # why: already follows it, it stands (as devices.merge takes it); else the field text goes over it, for the caller to
        # why: fill.
        gen = dict.fromkeys(devices.COLUMNS, "")
        gen.update(
            level="2",
            layer="block",
            role="track",
            id="block:x",
            user_name="Track X",
            jmri_comment="Lead; occupancy Block 13-1 / M2S1300",
        )
        field = dict.fromkeys(devices.COLUMNS, "")
        field.update(level="2", layer="block", id="block:x", jmri_comment=f"Lead; {devices.OCCUPANCY_MARK}")
        self.assertEqual(rows.owner_over(gen, field)["jmri_comment"], "Lead; occupancy Block 13-1 / M2S1300")
        self.assertEqual(
            rows.owner_over(dict(gen, jmri_comment="Track X"), field)["jmri_comment"], f"Lead; {devices.OCCUPANCY_MARK}"
        )


if __name__ == "__main__":
    unittest.main()
