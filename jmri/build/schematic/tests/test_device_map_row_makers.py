from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from hartlib.layout import devices  # noqa: E402


class RowMakers(unittest.TestCase):
    # why: device_map_rows: one maker of a switch's rows and one way the owner's values go over a generated row.

    def test_a_switch_gives_its_turnout_alias_and_feedback(self):
        import device_map_rows as rm

        got = rm.switch_device_rows(
            rm.SwitchSpec(1, "Brick", "7", ["7", "7"], "117", "M2T1308", alias_notes="LCC alias"),
            rm.Wired("M2T1308", 13, "Node: 13 Turnout: 0"),
            {"N": rm.Wired("M2S1367", 13, "Node: 13 Sensor: 0"), "R": rm.Wired("M2S1368", 13, "Node: 13 Sensor: 1")},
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
        bare = rm.switch_device_rows(
            rm.SwitchSpec(1, "", "9", ["9"], "", ""),
            rm.Wired("M2T1310", 13, ""),
            {"N": rm.Wired("M2S1", 13, ""), "R": rm.Wired("M2S2", 13, "")},
            alias=False,
        )
        self.assertEqual([r["id"] for r in bare], ["switch:9", "fb:9:N", "fb:9:R"])
        self.assertEqual(bare[1]["jmri_name"], "")  # DIRECT feedback: no sensor of its own

    def test_a_switchs_rows_take_the_shape_of_its_turnouts_assignment(self):
        # why: Naming-layers step 14: a field turnout's alias is a turnout of its own and its feedback sensors; a virtual
        # why: one's alias names its bean and its feedback has none, on any level.
        import device_map_rows as rm

        self.assertEqual(rm.switch_shape("M2T3308", "123"), ("MTT123", True))
        self.assertEqual(rm.switch_shape("IT:HART:C3:107", "123"), ("IT:HART:C3:107", False))
        main = rm.switch_device_rows(
            rm.SwitchSpec(2, "CP 107", "107", ["107"], 123, "M2T3308"),
            rm.Wired("M2T3308", 33, "Node: 33 Turnout: 0"),
            {"N": rm.Wired("M2S3367", 33, ""), "R": rm.Wired("M2S3368", 33, "")},
        )
        self.assertEqual([r["jmri_name"] for r in main], ["M2T3308", "MTT123", "M2S3367", "M2S3368"])

    def test_a_swap_is_one_cell_the_jmri_name(self):
        # why: Code review of step 14: an owner's row giving only a jmri_name sets the assignment its name gives (a swap is
        # why: one cell, ADR-028), so the alias and feedback follow; an owner's assignment wins; an internal name stays
        # why: virtual.
        import device_map_rows as rm

        gen = dict.fromkeys(rm.devices.COLUMNS, "")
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
        field = dict.fromkeys(rm.devices.COLUMNS, "")
        self.assertEqual(rm.owner_over(gen, dict(field, jmri_name="M2T3308"))["assignment"], "field")
        self.assertEqual(rm.owner_over(gen, dict(field, jmri_name="IT:HART:C3:107"))["assignment"], "virtual")
        self.assertEqual(rm.owner_over(gen, dict(field, jmri_name="M2T3308", assignment="none"))["assignment"], "none")
        alias = dict(gen, role="lcc_alias", id="dcc:107", user_name="DCC Switch 107", system_name="MTT123")
        got = rm.follow_swaps([rm.owner_over(gen, dict(field, jmri_name="M2T3308")), alias], {})
        self.assertEqual((got[1]["jmri_name"], got[1]["assignment"]), ("MTT123", "field"))

    def test_a_mast_follows_its_swapped_heads_in_one_pass(self):
        # why: mast_on_heads: the mast's name is rebuilt from its heads by ID and place, in one pass, so heads whose names
        # why: trade places (top to the bottom's old name) still land each in its own slot; a mast with no field head, or the
        # why: owner's own mast row, is kept.
        import device_map_rows as rm

        def row(layer, ident, jmri, assignment):
            r = dict.fromkeys(rm.devices.COLUMNS, "")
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
        self.assertEqual(rm.mast_on_heads(mast, heads)["jmri_name"], "IF$shsm:basic:two-searchlight(IH3333)(IH3334)")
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
        self.assertIs(rm.mast_on_heads(virtual, unswapped), virtual)
        got = rm.follow_swaps([virtual, top, bottom], {})
        self.assertEqual(
            (got[0]["jmri_name"], got[0]["assignment"]), ("IF$shsm:basic:two-searchlight(IH3333)(IH3334)", "field")
        )
        own = dict.fromkeys(rm.devices.COLUMNS, "") | {"jmri_name": virtual["jmri_name"]}
        self.assertEqual(rm.follow_swaps([virtual, top, bottom], {("2", "mast:107:B:west"): own})[0], virtual)

    def test_a_swap_by_one_row_brings_the_alias_and_feedback(self):
        # why: follow_swaps: the owner's row makes Switch 107 a field turnout; its alias and feedback rows follow, a detector
        # why: swapped the same way is wired, and a row the owner gives its own jmri_name keeps it.
        import device_map_rows as rm

        def row(layer, role, ident, system, jmri, assignment, **more):
            r = dict.fromkeys(rm.devices.COLUMNS, "")
            r.update(
                level="2",
                layer=layer,
                role=role,
                id=ident,
                user_name=ident,
                system_name=system,
                jmri_name=jmri,
                assignment=assignment,
                dcc="123" if layer == "turnout" else "",
                **more,
            )
            return r

        rows = [
            row("turnout", "turnout", "switch:107", "M2T3308", "M2T3308", "field"),
            row("turnout", "lcc_alias", "dcc:107", "MTT123", "IT:HART:C3:107", "virtual"),
            row("fb", "fb", "fb:107:N", "M2S3367", "", "none"),
            row("fb", "fb", "fb:107:R", "M2S3368", "", "none"),
            row("occupancy", "track", "det:block:107B-107C#1", "M2S3305", "M2S3305", "field", detector="planned"),
            row("turnout", "turnout", "switch:109", "M2T3309", "IT:HART:C3:109", "virtual"),
            row("fb", "fb", "fb:109:N", "M2S3369", "", "none"),
        ]
        got = {r["id"]: r for r in rm.follow_swaps(rows, {("2", "fb:107:R"): {"jmri_name": "M2S9999"}})}
        self.assertEqual((got["dcc:107"]["jmri_name"], got["dcc:107"]["assignment"]), ("MTT123", "field"))
        self.assertEqual((got["fb:107:N"]["jmri_name"], got["fb:107:N"]["assignment"]), ("M2S3367", "field"))
        self.assertEqual(got["fb:107:R"]["jmri_name"], "")  # the owner's own row: left to it
        self.assertEqual(got["det:block:107B-107C#1"]["detector"], "wired")
        self.assertEqual(got["fb:109:N"]["jmri_name"], "")  # a virtual turnout's: as generated

    def test_the_owners_values_go_over_the_generated_ones(self):
        import device_map_rows as rm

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
        self.assertEqual(rm.owner_over(gen, None), gen)
        field = dict.fromkeys(devices.COLUMNS, "")
        field.update(level="2", layer="block", id="block:103BB-end", user_name="Track Coal Spur")
        got = rm.owner_over(gen, field)
        self.assertEqual({c for c in got if got[c] != gen[c]}, {"user_name", "description"})  # empty: no override
        self.assertIn("Track Coal Spur", got["description"])

    def test_a_templated_owner_comment_keeps_the_filled_generated_one(self):
        # why: Code review of step 7: a field jmri_comment with {occupancy} is the builder's to fill: when the generated cell
        # why: already follows it, it stands (as devices.merge takes it); else the field text goes over it, for the caller to
        # why: fill.
        import device_map_rows as rm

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
        self.assertEqual(rm.owner_over(gen, field)["jmri_comment"], "Lead; occupancy Block 13-1 / M2S1300")
        self.assertEqual(
            rm.owner_over(dict(gen, jmri_comment="Track X"), field)["jmri_comment"], f"Lead; {devices.OCCUPANCY_MARK}"
        )
