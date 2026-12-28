"""hartlib.layout.devices: the writers' rules, row forms, writers and nits: wiki/decisions/ADR-039-data-masters-in-git.md"""

from __future__ import annotations

import csv
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices as D  # noqa: E402
from devices_fixtures import (  # noqa: E402,F401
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


class TheWritersRules(unittest.TestCase):
    def test_a_writer_replaces_only_its_own_rows_and_the_result_is_in_order(self):
        held = [
            turnout(),
            mast("Mast 2L"),
            mast("Mast 4L", system_name="IF$vsm:basic:one-low($2)", jmri_name="IF$vsm:basic:one-low($2)"),
        ]
        new = [mast("Mast 6L", system_name="IF$vsm:basic:one-low($3)", jmri_name="IF$vsm:basic:one-low($3)")]
        got = D.replace_rows(held, OTHER, new)  # virtual masts: the rule's, no field facts
        self.assertEqual([r["user_name"] for r in got], ["Switch 1", "Mast 6L"])

    def test_a_writer_not_in_the_one_list_is_refused(self):
        with self.assertRaisesRegex(D.DevicesError, "writer 'other.py' is not one of"):
            D.replace_rows([], "other.py", [])

    def test_a_row_naming_another_writer_is_refused(self):
        with self.assertRaisesRegex(D.DevicesError, "held by someone else"):
            D.replace_rows([], "build_device_map.py", [mast()])

    def test_a_writer_will_not_take_the_key_of_a_row_someone_else_holds(self):
        held = [unplaced()]  # a Store's device: the field file's
        clash = unplaced() | {"written_by": "build_device_map.py"}
        with self.assertRaisesRegex(
            D.DevicesError,
            r"would rewrite row\(s\) it does not hold: 'Test 999'.*held by "
            r"devices_field.csv",
        ):
            D.replace_rows(held, "build_device_map.py", [clash])
        other = mast() | {"written_by": "build_device_map.py", "level": "2"}
        with self.assertRaisesRegex(D.DevicesError, "held by build_device_map.py"):
            D.replace_rows([other], OTHER, [mast() | {"level": "2"}])

    def test_a_result_that_breaks_a_check_is_refused(self):
        with self.assertRaisesRegex(D.DevicesError, "description is empty"):
            D.replace_rows([], OTHER, [mast() | {"description": ""}])


class TheRowForms(unittest.TestCase):
    OLD = dict(
        level="1",
        cp="Brick",
        layer="turnout",
        user_name="Switch 1",
        system_name="M2T408",
        jmri_name="M2T408",
        node="4",
        dcc="100",
        comment="Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2",
        trial_name="Switch 1",
        notes="",
        blocks="",
        detector="",
        stop="",
        switch="",
        facing="",
        protects="",
        dir="",
        role="turnout",
    )

    def test_a_field_turnouts_dcc_group_is_split_out_and_put_back(self):
        r = D.master_row(dict(self.OLD, id="switch:1"), "")
        self.assertEqual(
            (r["wiring"], r["dcc"], r["jmri_comment"]), ("Node: 4 Turnout: 0 | OU: 1 Ports: 1,2", "100", "")
        )
        self.assertEqual(dict(D.device_map_row(r), role=r["role"]), self.OLD)

    def test_text_that_is_not_wiring_is_a_jmri_comment(self):
        old = dict(
            self.OLD,
            layer="mast",
            user_name="Mast 2L",
            comment="Brick | Switch 1",
            dcc="",
            system_name="IF$vsm:basic:one-low($1)",
            jmri_name="IF$vsm:basic:one-low($1)",
            role="hidden",
        )
        r = D.master_row(old, OTHER)
        self.assertEqual(
            (r["wiring"], r["jmri_comment"], r["role"], r["assignment"]), ("", "Brick | Switch 1", "hidden", "virtual")
        )
        self.assertEqual(dict(D.device_map_row(r), role=r["role"]), old)

    def test_a_comment_that_cannot_be_split_back_fails(self):
        with self.assertRaisesRegex(D.DevicesError, "does not survive the split"):
            D.master_row(
                dict(self.OLD, id="switch:1", comment="Node: 4 Turnout: 0 | OU: 1 Ports: 1,2"), ""
            )  # no DCC group

    def test_a_dcc_text_that_is_not_a_second_group_fails(self):
        with self.assertRaises(ValueError):
            D.master_row(dict(self.OLD, comment="Node: 4 DCC: 100"), "")

    def test_a_row_missing_columns_fails(self):
        with self.assertRaisesRegex(D.DevicesError, "misses columns"):
            D.master_row({"layer": "turnout", "user_name": "x"}, "")

    def test_the_role_is_the_writers_never_the_names(self):
        """A writer states each row's role (hand-off row 8): master_row keeps it whatever the name says, and stops on
        a row with none, one not in ROLES, or a layer a device map does not hold."""
        odd = dict(
            self.OLD,
            layer="block",
            user_name="OS Switch 7",
            system_name="",
            jmri_name="",
            node="",
            dcc="",
            comment="",
            role="track",
        )  # an OS-shaped name: the role given wins
        self.assertEqual(D.master_row(odd, "build_device_map.py")["role"], "track")
        for role in (None, "", "siding"):
            with self.subTest(role=role), self.assertRaisesRegex(D.DevicesError, "gives it role"):
                row = {k: v for k, v in self.OLD.items() if k != "role"} if role is None else dict(self.OLD, role=role)
                D.master_row(row, "build_device_map.py")
        with self.assertRaisesRegex(D.DevicesError, "has no sensor rows"):
            D.master_row(dict(self.OLD, layer="sensor", user_name="SML Mode"), OTHER)
        self.assertFalse(hasattr(D, "role_of") or hasattr(D, "block_role"))

    def test_assignments_come_from_the_jmri_name(self):
        self.assertEqual(
            [
                D.assignment_of(n)
                for n in (
                    "",
                    "IT:HART:C3:101",
                    "IH:HART:C1:2R",
                    "IF$vsm:basic:one-low($1)",
                    "IF$shsm:basic:one-searchlight(IH:HART:C1:2R)",
                    "IF$shsm:basic:one-searchlight(IH432)",
                    "IH432",
                    "M2T408",
                )
            ],
            ["none", "virtual", "virtual", "virtual", "virtual", "field", "field", "field"],
        )

    def test_every_role_a_device_map_row_can_have_has_a_description(self):
        for role in D.ROLES:
            if role in ("panel_status",):
                continue
            with self.subTest(role):
                self.assertTrue(D.describe(blank(user_name="X 1", role=role, assignment="field")).endswith("."))
        with self.assertRaisesRegex(D.DevicesError, "no description rule for role 'panel_status'"):
            D.describe(blank(user_name="X", role="panel_status"))


def hand_keep(files, layer="turnout", user="Switch 1"):
    """Make one row of the copied master hand-kept again (no written_by; every committed row has a
    writer), moved ahead of the writers' rows of its level as a hand-kept row stands, and return it."""
    rows = [r.cells() for r in D.load(files)]
    i = next(i for i, r in enumerate(rows) if r["layer"] == layer and r["user_name"] == user)
    row = dict(rows.pop(i), written_by="")
    at = next(i for i, r in enumerate(rows) if r["level"] == row["level"])
    rows.insert(at, row)
    files.master.write_text(D.master_text(rows), encoding="utf-8")
    return row


class TheWriters(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.files = D.Files(self.tmp / "devices.csv", self.tmp / "devices.columns.csv")
        D.one_file_copy(self.files.master)  # a copy that holds every cell, edited row by row
        shutil.copyfile(REAL.dictionary, self.files.dictionary)

    def test_the_master_and_its_dictionary_check_clean(self):
        self.assertEqual(D.stale(self.files), [])

    def test_a_device_not_on_the_layout_yet_passes_the_check(self):
        """A Store's level-less row (split_store --apply) has no role: it is on no device map, so the check leaves it
        out rather than stopping on its empty role."""
        self.files.master.write_text(D.master_text([r.cells() for r in D.load(self.files)] + [unplaced()]), "utf-8")
        self.assertTrue(any(D.is_unplaced(r) for r in D.load(self.files)))
        self.assertEqual(D.stale(self.files), [])

    def test_a_row_the_old_form_readers_cannot_convert_fails_the_check(self):
        rows = [r.cells() for r in D.load(self.files)]
        row = next(
            r for r in rows if r["role"] == "turnout" and r["assignment"] == "field" and r["wiring"] and r["dcc"]
        )
        row["wiring"] = row["wiring"] + " | DCC: 1"  # a DCC group of its own beside the dcc column
        self.files.master.write_text(D.master_text(rows), encoding="utf-8")
        got = D.stale(self.files)
        self.assertEqual(len(got), 1)
        self.assertIn(row["user_name"], got[0])

    def test_the_device_maps_leave_out_spare_and_status_rows_and_split_levels(self):
        staging = D.device_map_rows([r.cells() for r in D.load(self.files)], ("1",))
        both = D.device_map_rows([r.cells() for r in D.load(self.files)], ("2", "3"))
        self.assertEqual({r["level"] for r in staging}, {"1"})
        self.assertEqual({r["level"] for r in both}, {"2", "3"})
        names = {r["user_name"] for r in staging}
        self.assertFalse(names & {"unused Block 2-2", "SML Mode", "Turnout FB status"})

    WRITER = "build_device_map.py"  # every level's rows, masts and heads too (naming-layers step 12)

    def mine(self, files):
        return [r.cells() for r in D.load(files) if r.written_by == self.WRITER]

    def test_a_writer_that_gives_its_rows_back_unchanged_changes_no_file(self):
        out = D.outputs_after_rows(self.WRITER, self.mine(self.files), self.files)
        for path, text in out.items():
            self.assertEqual(path.read_text(encoding="utf-8"), text, path.name)

    def test_a_writer_that_drops_a_row_changes_only_its_own_rows_of_the_master(self):
        mine = self.mine(self.files)
        drop = next(r for r in mine if r["role"] == "hidden")  # a virtual mast: no field cells
        gone = (drop["level"], drop["layer"], drop["user_name"])
        out = D.outputs_after_rows(self.WRITER, [r for r in mine if r is not drop], self.files, warn=lambda line: None)
        before = {(r.level_cell, r.layer, r.user_name) for r in D.load(self.files)}
        after = {(r["level"], r["layer"], r["user_name"]) for r in csv.DictReader(io.StringIO(out[self.files.master]))}
        self.assertEqual(len(before - after), 1)
        self.assertEqual(before - after, {gone})
        self.assertEqual(after - before, set())  # no row is added
        held = [r.cells() for r in D.load(self.files) if r.written_by != self.WRITER]
        kept = [r for r in csv.DictReader(io.StringIO(out[self.files.master])) if r["written_by"] != self.WRITER]
        self.assertEqual(kept, held)  # every other writer's and hand-kept row is as it was

    def test_a_writer_that_renames_a_device_the_field_file_names_is_refused(self):
        """A rename keeps the key (the id), and the field row names the mast (Mast 6LB): a writer that gives
        another name would override the owner's, so the write stops and says to drop the field row's user name."""
        pair = D.pair_copy(self.tmp / "pair")
        mine = self.mine(pair)
        first = next(r for r in mine if r["user_name"] == "Mast 6LB")  # the wired mast
        renamed = [dict(r, user_name=r["user_name"] + " X") if r is first else r for r in mine]
        with self.assertRaisesRegex(
            D.DevicesError,
            r"build_device_map.py names id 'mast:\S+' \(level 1, mast\) "
            r"'Mast 6LB X', but devices_field.csv names it 'Mast 6LB'",
        ):
            D.outputs_after_rows(self.WRITER, renamed, pair, warn=lambda line: None)

    def test_a_writer_that_would_drop_an_id_the_field_file_holds_is_refused(self):
        """Decision 3: a gone ID with owner's cells (Mast 6LB's node, in devices_field.csv) stops the write, which
        lists it, its cells and the new IDs of its level and layer."""
        pair = D.pair_copy(self.tmp / "pair")
        mine = self.mine(pair)
        first = next(r for r in mine if r["user_name"] == "Mast 6LB")
        moved = [dict(r, id="mast:99:A:west") if r is first else r for r in mine]
        with self.assertRaisesRegex(
            D.DevicesError,
            rf"id '{first['id']}' \(Mast 6LB \(level 1, mast\)\) is gone "
            r"from the plan, and its field row holds user_name 'Mast 6LB', "
            r"node '4': move them to the device's new id \(new on level 1, "
            r"mast: mast:99:A:west\), or remove the row",
        ):
            D.outputs_after_rows(self.WRITER, moved, pair, warn=lambda line: None)

    def test_a_rule_mast_and_a_panel_status_bean_may_go_without_saying_so(self):
        """Rows the rule makes (a virtual staging mast) or panel_items.json writes carry no field facts, so their
        writers drop them freely (build_device_map.py and panel_items.py pass no drops)."""
        mine = [r for r in self.mine(self.files) if r["user_name"] != "Mast 4LA"]
        out = D.outputs_after_rows(self.WRITER, mine, self.files, warn=lambda line: None)
        self.assertNotIn(",Mast 4LA,", out[self.files.master])
        status = [r.cells() for r in D.load(self.files) if r.written_by == "panel_items.json"]
        out = D.outputs_after_rows("panel_items.json", [r for r in status if r["user_name"] != "SML Mode"], self.files)
        self.assertNotIn(",SML Mode,", out[self.files.master])

    def test_the_guarded_rows_are_the_field_files(self):
        """The rows a writer may not drop are the ones devices_field.csv names: staging's field devices (less its
        spares, which wiring.csv makes), the wired mast and head, and the masts whose names the owner keeps (staging's
        6L and 8R pairs, whose letters the plan's order would swap: naming-layers step 12; the intermediates A83 and
        B92, whose mileposts moved), which hold a name only."""
        keys = D.field_index()
        self.assertTrue(keys)
        rows = {D.key_of(r): r for r in D.load()}
        named = {
            k
            for k, f in keys.items()
            if f["layer"] == "mast" and not any(f[c] for c in D.FIELD_COLUMNS if c != "user_name")
        }
        self.assertEqual({rows[k].assignment for k in set(keys) - named}, {"field"})
        self.assertEqual({k[0] for k in set(keys) - named}, {"1"})
        self.assertEqual(
            sorted(rows[k].user_name for k in named), ["Mast 6LA", "Mast 8RA", "Mast 8RB", "Mast A83", "Mast B92"]
        )

    def test_a_writer_may_drop_a_main_or_upper_row_without_saying_so(self):
        """A writer may drop a row the field file holds no cells for (here a main level spur): the row is the
        rule's alone."""
        held = [
            r for r in D.load(self.files) if r.written_by == "build_device_map.py" and r.level == 2 and r.role == "spur"
        ]
        gone = (held[0].level_cell, held[0].layer, held[0].user_name)
        rest = [
            r.cells()
            for r in D.load(self.files)
            if r.written_by == "build_device_map.py" and (r.level_cell, r.layer, r.user_name) != gone
        ]
        out = D.outputs_after_rows("build_device_map.py", rest, self.files)
        after = {(r["level"], r["layer"], r["user_name"]) for r in csv.DictReader(io.StringIO(out[self.files.master]))}
        self.assertNotIn(gone, after)

    def test_a_writer_that_gives_a_row_a_hand_kept_row_has_is_refused(self):
        hand = hand_keep(self.files)
        stray = dict(D.device_map_row(hand), role=hand["role"], id=hand["id"])
        with self.assertRaisesRegex(D.DevicesError, "would rewrite row"):
            D.outputs_after(OTHER, [stray], self.files)

    def test_a_row_the_writer_gave_that_is_not_a_device_map_layer_is_refused(self):
        row = dict(TheRowForms.OLD, layer="sensor", user_name="SML Mode")
        with self.assertRaisesRegex(D.DevicesError, "has no sensor rows"):
            D.outputs_after(OTHER, [row], self.files)


class TheNits(unittest.TestCase):
    def test_field_rows_with_no_system_name_do_not_clash_with_each_other(self):
        fb = lambda user: blank(level="1", layer="fb", role="fb", user_name=user, assignment="field", description="x")
        text = problems([fb("a"), fb("b")])
        self.assertNotIn("is line", text)
        self.assertIn("a field device needs", text)

    def test_one_data_folder_moves_every_file(self):
        f = D.Files.under(Path("/x/data"))
        self.assertEqual({p.parent for p in (f.master, f.dictionary)}, {Path("/x/data")})

    def test_a_row_with_a_wrong_column_set_is_a_devices_error(self):
        with self.assertRaisesRegex(D.DevicesError, "misses columns"):
            D.master_row({"layer": "turnout", "user_name": "x", "comment": "", "extra": ""}, "")

    def test_a_stale_master_points_at_its_writer(self):
        f = D.Files.here()
        self.assertEqual(
            D.stale_message(f.master, f, "jmri/build/schematic/x.py"),
            "devices_generated.csv is stale: run python3 jmri/build/schematic/x.py",
        )


if __name__ == "__main__":
    unittest.main()
