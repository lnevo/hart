import csv
import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import block_lengths, layer_files, railroad as R  # noqa: E402
from master_edit import change  # noqa: E402
from railroad_copy import REPO, Copy  # noqa: E402


class Readers(Copy):
    """Each reader stops on its own file's shape, naming the file and line."""

    def test_columns_and_field_counts(self) -> None:
        self.edit("switches", ",hand_source,area,", ",hand_source,")
        self.fails(lambda: R.read_local_switches(self.src.switches), "switches.csv: no column area")
        self.edit("lcos_nodes", "2,North,42,", "2,North,42,x,y,")
        self.fails(lambda: R.read_lcos_nodes(self.src.lcos_nodes), r"lcos_nodes.csv line 11: 5 fields")
        self.fails(lambda: R.read_rows(self.tmp / "missing.csv", ["a"]), "cannot read it")

    def test_the_device_maps_facts_are_columns(self) -> None:
        """An occupancy row's blocks and detector, and a mast's switch, facing and protected block, are columns of
        their own (DEVICE_FACTS): read and checked, never parsed out of the notes or comment."""
        dm = R.read_device_map(self.src.devices)
        occ = dm.by_user("occupancy")
        self.assertEqual(
            (occ["BS Helix Inner"].served, occ["BS Helix Inner"].detector), (["Track Helix Inner"], "planned")
        )
        self.assertEqual(occ["BS 101 Spur 1"].detector, "none")
        mast = dm.by_user("mast")["Mast 132RA"]
        self.assertEqual((mast.switch, mast.facing, mast.protected), ("131", "Track Helix Outer", []))
        self.assertEqual(dm.by_user("mast")["Mast A83"].protected, ["Track 107 Loop 1"])
        for user, columns, msg in (
            ("BS 101 Spur 1", dict(blocks="Track 101 Spur 2"), "not the one block"),
            ("BS 101 Spur 1", dict(detector="planned"), "needs system name"),
            ("BS 101 Spur 1", dict(detector="dark"), "is not one of"),
            ("BS Helix Inner", dict(detector="wired"), "calls it wired"),
        ):
            with self.subTest(msg=msg):
                text = self.src.devices.read_text(encoding="utf-8")
                change(self.src.devices, self.key("occupancy", user), **columns)
                self.fails(lambda: R.read_device_map(self.src.devices), msg)
                self.src.devices.write_text(text, encoding="utf-8")

    def test_extra_columns_are_allowed_and_every_switches_column_is_needed(self) -> None:
        """A column a reader does not use may be added; switches.csv needs every column of its own (SWITCH_COLUMNS),
        in the header and in each row."""
        text = self.src.switches.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.src.switches.write_text(
            "\n".join([lines[0] + ",note"] + [l + ",x" for l in lines[1:]]) + "\n", encoding="utf-8"
        )
        self.assertEqual(R.Railroad(self.src).switches[9].hand, "L")
        # the last two columns gone: wired (SWITCH_OPTIONAL, read as blank when missing) and notes
        self.src.switches.write_text(
            "\n".join(l.rsplit(",", 2)[0] for l in lines if '"' not in l) + "\n", encoding="utf-8"
        )
        self.fails(lambda: R.read_switch_rows(self.src.switches), "switches.csv: no column notes")
        self.src.switches.write_text(text + "1,99,,OS Switch 99,Track A,Track B\n", encoding="utf-8")  # short
        self.fails(
            lambda: R.read_switch_rows(self.src.switches), rf"switches.csv line {len(lines) + 1}: 15 fields .*, not 6"
        )
        self.src.block_lengths.write_text(
            ",".join(block_lengths.PLAN_COLUMNS) + ",extra\n1,block:3B-end,105.2,,x\n", encoding="utf-8"
        )
        self.assertEqual(block_lengths.read_plan(self.src.block_lengths)["block:3B-end"].plan_in, 105.2)

    def test_switches_read_only_their_own_rows(self) -> None:
        """A bad staging row elsewhere is the facts check's to report; it does not stop switch loading
        (cats_turnout_io.py loads switches)."""
        rr = R.Railroad(self.src)
        rows = rr.staging_rows + [(999, self.staging_row(layer="turnout", user_name="Lamp 1", dcc="1x"))]
        self.assertEqual(R.switch_turnouts(self.src.devices, rows, [1])[1]["system_name"], "M2T408")
        self.assertEqual(rr.switches[1].hardware, "M2T408")
        self.fails(
            lambda: R.read_staging_devices(self.src.devices, rows),
            "Lamp 1 \\(level 1, turnout\\): dcc is a number or blank",
        )
        twice = rows + [(1000, self.staging_row(layer="turnout", user_name="Switch 1"))]
        self.fails(lambda: R.switch_turnouts(self.src.devices, twice, [1]), "two rows are both the turnout Switch 1")

    def test_a_switchs_hardware_and_dcc_are_its_turnout_rows_own_columns_its_cp_the_switch_lists(self) -> None:
        change(self.src.devices, ("1", "turnout", "Switch 1"), dcc="140")
        sw = R.Railroad(self.src).switches[1]
        self.assertEqual((sw.hardware, sw.dcc, sw.cp), ("M2T408", "140", "Brick"))  # stations.csv's desk area

    def test_a_tables_file_that_cannot_be_read(self) -> None:
        bad = self.tmp / "tables.xml"
        bad.write_text("<layout-config>", encoding="utf-8")
        self.fails(lambda: R.read_tables(bad), "tables.xml: cannot read it as a tables file")
        self.fails(lambda: R.read_tables(self.tmp / "none.xml"), "none.xml: cannot read it as a tables file")

    def test_a_user_name_given_to_two_beans_of_one_type(self) -> None:
        """Two turnouts, sensors, masts or blocks under one user name stop the read, naming the file, the type, the
        name and both system names; the same name on beans of different types is fine."""
        dup = self.tmp / "dup.xml"
        for kind, tag, box, system in (
            ("turnout", "turnout", "turnouts", "MT1"),
            ("sensor", "sensor", "sensors", "MS1"),
            ("mast", "virtualsignalmast", "signalmasts", "MF1"),
            ("block", "block", "blocks", "IB1"),
        ):
            with self.subTest(kind):
                dup.write_text(
                    f"<layout-config><{box}>"
                    f"<{tag}><systemName>{system}</systemName><userName>Twin</userName><x/></{tag}>"
                    f"<{tag}><systemName>{system}9</systemName><userName>Twin</userName><x/></{tag}>"
                    f"</{box}></layout-config>",
                    encoding="utf-8",
                )
                self.fails(
                    lambda: R.read_tables(dup),
                    f"dup.xml: two {kind}s have the user name 'Twin': {system} and {system}9$",
                )
        dup.write_text(
            "<layout-config><turnouts><turnout><systemName>MT1</systemName><userName>Twin</userName>"
            "</turnout><turnout><systemName>MT2</systemName></turnout></turnouts>"
            "<sensors><sensor><systemName>MS1</systemName><userName>Twin</userName></sensor></sensors>"
            "</layout-config>",
            encoding="utf-8",
        )
        t = R.read_tables(dup)
        self.assertEqual((t.turnouts, t.sensors), ({"Twin": "MT1"}, {"Twin": "MS1"}))
        # The repo's file reads as before: every named bean, once.
        live, root = R.read_tables(REPO.tables), R.tables.read(REPO.tables)
        for got, beans in (
            (live.turnouts, R.tables.turnouts(root)),
            (live.sensors, R.tables.sensors(root)),
            (live.masts, R.tables.masts(root)),
        ):
            self.assertEqual(
                got, {R.tables.user_name(b): R.tables.system_name(b) for b in beans if R.tables.user_name(b)}
            )
        self.assertEqual(live.blocks, {R.tables.user_name(b) or R.tables.system_name(b) for b in R.tables.blocks(root)})

    def test_a_bare_block_sharing_a_user_name_stops_the_read(self) -> None:
        """The block check covers every form JMRI writes: a block kept only as names, and one written both bare and
        in full (one bean, not twins)."""
        dup = self.tmp / "bare.xml"
        bare = "<block><systemName>IB{n}</systemName><userName>Twin</userName></block>"
        full = "<block><systemName>IB{n}</systemName><userName>Twin</userName><permissive>no</permissive></block>"
        for what, body in (
            ("two bare", bare.format(n=1) + bare.format(n=2)),
            ("bare then full", bare.format(n=1) + full.format(n=2)),
            ("two sections", bare.format(n=1) + "</blocks><blocks>" + full.format(n=2)),
        ):
            with self.subTest(what):
                dup.write_text(f"<layout-config><blocks>{body}</blocks></layout-config>", encoding="utf-8")
                self.fails(lambda: R.read_tables(dup), "bare.xml: two blocks have the user name 'Twin': IB1 and IB2$")
        dup.write_text(
            f"<layout-config><blocks>{bare.format(n=1)}{full.format(n=1)}</blocks></layout-config>", encoding="utf-8"
        )
        self.assertEqual(R.read_tables(dup).blocks, {"Twin"})

    def test_empty_names_are_not_twins(self) -> None:
        """Beans without a user name never clash, and one without a system name neither clashes with a named bean
        nor hides two that do."""
        f = self.tmp / "empty.xml"

        def write(*beans: tuple[str, str]) -> None:
            f.write_text(
                "<layout-config><turnouts>"
                + "".join(f"<turnout><systemName>{s}</systemName><userName>{u}</userName></turnout>" for s, u in beans)
                + "</turnouts></layout-config>",
                encoding="utf-8",
            )

        write(("MT1", ""), ("MT2", " "), ("MT3", "Solo"))
        self.assertEqual(R.read_tables(f).turnouts, {"Solo": "MT3"})
        write(("", "Twin"), (" ", "Twin"))
        self.assertEqual(R.read_tables(f).turnouts, {"Twin": ""})
        for beans in ((("", "Twin"), ("MT1", "Twin")), (("MT1", "Twin"), ("", "Twin"))):
            write(*beans)
            self.assertEqual(R.read_tables(f).turnouts, {"Twin": "MT1"})
        write(("MT1", "Twin"), ("", "Twin"), ("MT2", "Twin"))
        self.fails(lambda: R.read_tables(f), "empty.xml: two turnouts have the user name 'Twin': MT1 and MT2$")
        write(("", "Twin"), ("MT1", "Twin"), ("MT2", "Twin"))
        self.fails(lambda: R.read_tables(f), "empty.xml: two turnouts have the user name 'Twin': MT1 and MT2$")

    def test_a_noted_file_needs_its_note_line(self) -> None:
        noted = self.tmp / "noted.csv"
        noted.write_text("mast,facing,protects\nMast 2L,Track Main West,OS Switch 1\n", encoding="utf-8")
        self.fails(lambda: R.read_rows(noted, ("mast",), note=True), "noted.csv line 1: the note line")

    def test_a_mast_needs_its_facing_block(self) -> None:
        self.edit("masts", "1,Mast 2R,st:brick,1,Track Main West,", "1,Mast 2R,st:brick,1,,")
        self.fails(lambda: R.read_masts(self.src.masts), "masts.csv line 7: mast Mast 2R: a visible mast faces a block")

    def test_read_masts_gives_the_rows_of_the_levels_asked_for(self) -> None:
        staging = R.read_masts(self.src.masts, levels=(1,))
        self.assertEqual((len(staging), staging[0].level, staging[0].mast, staging[0].line), (30, 1, "Bumper EH-1", 2))
        self.assertEqual({m.level for m in R.read_masts(self.src.masts)}, {1, 2, 3})

    def test_staging_devices_are_level_1_rows_of_the_device_layers(self) -> None:
        sd = R.read_staging_devices(self.src.devices)
        self.assertEqual(len(sd.rows), 250)
        self.assertEqual(sd.by_name[("turnout", "Switch 1")].system_name, "M2T408")
        self.assertNotIn(("sensor", "SML Mode"), sd.by_name)  # a panel status lamp is no device layer's
        self.assertIn("Track Barn", sd.names("block"))

    def test_staging_devices_name_and_dcc(self) -> None:
        rows = R.read_staging_rows(self.src.devices)
        self.fails(
            lambda: R.read_staging_devices(self.src.devices, rows + [(999, self.staging_row(layer="turnout"))]),
            r"\(level 1, turnout\): user_name is empty",
        )
        change(self.src.devices, ("1", "turnout", "Switch 1"), dcc="1x")
        self.fails(lambda: R.read_staging_devices(self.src.devices), "dcc is a number or blank, not '1x'")

    def test_switches_are_the_adr021_loader(self) -> None:
        self.append("switches", "2,9,9,,,,,,,,,,,")
        self.fails(lambda: R.Railroad(self.src).switches, r"lines 7 \(level 1\) and \d+ \(level 2\) both use Switch 9")
        self.add_staging_row(
            layer="block",
            role="os",
            id="os:99",
            user_name="OS Switch 99",
            assignment="none",
            description="Block OS Switch 99.",
        )
        self.edit("switches", "2,9,9,,,,,,,,,,,", "1,99,,os:99,block:9B-end,block:9C-end,,,,TO999,maybe,99,no,")
        self.fails(lambda: R.Railroad(self.src).switches, r"\(Switch 99\): expected yes or no, got 'maybe'")
        self.edit("switches", "TO999,maybe,99,no,", ",,,,")
        self.fails(
            lambda: R.Railroad(self.src).switches,
            r"\(Switch 99\): a staging switch's first row gives le_ident, cats_inverted, ctc_is, ctc_signals",
        )

    def test_switches_csv_rows_by_level(self) -> None:
        """Each row is held to its level's shape and names its file and line (read_switch_rows)."""
        text = self.src.switches.read_text(encoding="utf-8")
        cases = (
            # a staging row's OS block is its os_id; its name is the name store's (naming-layers step 5)
            (
                "1,9,,os:9,",
                "1,9,,os:11,",
                r"line 7 \(Switch 9\): a row keyed by its OS block gives the "
                r"device IDs of it \(os_id os:9, or os:9:<half>\)",
            ),
            ("os:9,block:9B-end,block:9C-end,", "os:9,,block:9C-end,", "and of its legs \\(closed_id, thrown_id\\)"),
            (
                "os:9,block:9B-end,",
                "os:9,block:9X-end,",
                r"line 7 \(Switch 9\): closed_id block:9X-end is no level 1 "
                r"device of the device master",
            ),
            ("2,105,105,,,,", "2,105,105,,block:105B,,", "closed_id and thrown_id go with an os_id"),
            (
                "2,105,105,,,,",
                "2,105,105,os:105,,,",
                "a main or upper row is keyed by its half until its switches are bound",
            ),
            # a staging row with its IDs blanked is told it needs them, not a half-keyed row's rules (code review)
            (
                "os:9,block:9B-end,block:9C-end,",
                ",,,",
                r"line 7 \(Switch 9\): a staging row is keyed by its OS "
                r"block and gives the device IDs of it \(os_id os:9",
            ),
            ("1,9,,os:9,", "1,9,9,os:9,", "a row keyed by its OS block has no half"),
            ("block:9C-end,L,owner,", "block:9C-end,L,plan,", "hand_source plan is for rows keyed by their half"),
            ("block:9C-end,L,owner,", "block:9C-end,L,,", "a hand needs a hand_source"),
            ("block:9C-end,L,owner,", "block:9C-end,,owner,", "a hand needs a hand_source"),
            ("block:9C-end,L,owner,", "block:9C-end,L,someone,", "a hand needs a hand_source"),
            (
                "os:7:A-13C,,,,,",
                "os:7:A-13C,,,,TO117,",
                r"line 6 \(Switch 7\): le_ident hold a fact of the whole switch: give them on its first row \(line 5\)",
            ),
            ("2,105,105,", "2,105,106,", r"\(Switch 105\): half is 105, 105A or 105B, not '106'"),
            (
                "2,105,105,,,,L,plan,West,,",
                "2,105,105,,,,L,plan,West,TO1,",
                "le_ident bind a row keyed by its OS block .* a row keyed by its half leaves them blank",
            ),
            ("2,105,105,", "4,105,105,", "level is 1, 2 or 3"),
            ("2,101,101B,", "2,101,101A,", r"lines \d+ and \d+: both are 101A"),
        )
        for old, new, msg in cases:
            with self.subTest(new=new):
                self.assertIn(old, text)
                self.src.switches.write_text(text.replace(old, new, 1), encoding="utf-8")
                self.fails(lambda: R.read_switch_rows(self.src.switches), msg)
        more = (
            # a crossover's later staging row gives no hand: staging's hand is the switch's (Switch.hand)
            (
                "1,7,,os:7:A-5B,block:7B-33C,os:7:A-13C,,,",
                "1,7,,os:7:A-5B,block:7B-33C,os:7:A-13C,R,owner,",
                r"line 6 \(Switch 7\): hand, hand_source hold a fact of the whole switch",
            ),
            # an owner row gives its hand; only a plan row waits for build_hands.py
            ("2,105,105,,,,L,plan,", "2,105,105,,,,,owner,", "an owner hand_source a hand"),
            # one row, half N, or both halves NA and NB
            (
                "2,105,105,",
                "2,105,105A,",
                r"\(Switch 105\): a switch keyed by its halves has one row, half 105, or "
                r"two, halves 105A and 105B; not 105A",
            ),
            ("2,101,101B,", "2,101,101,", r"\(Switch 101\): .* not 101, 101A"),
        )
        for old, new, msg in more:
            with self.subTest(new=new):
                self.assertIn(old, text)
                self.src.switches.write_text(text.replace(old, new, 1), encoding="utf-8")
                self.fails(lambda: R.read_switch_rows(self.src.switches), msg)
        # a new plan row may leave its hand blank for build_hands.py; it is no hand until then
        self.src.switches.write_text(text.replace("2,105,105,,,,L,plan,", "2,105,105,,,,,plan,", 1), encoding="utf-8")
        self.assertNotIn("105", R.read_hands(self.src.switches))
        # a row's shape is its key's (naming-layers step 14), but only staging's switches are bound to the live
        # panels so far: a main row keyed by its OS block stops (code review: staging_switches and build_hands read
        # OS-keyed rows as staging's)
        self.src.switches.write_text(
            text.replace("2,105,105,,,,L,plan,", "2,105,,os:105,block:105B,block:105C,L,owner,", 1), encoding="utf-8"
        )
        self.fails(lambda: R.read_switch_rows(self.src.switches), "keyed by its half until its switches are bound")
        # a main or upper row has no OS block or legs
        self.src.switches.write_text(text, encoding="utf-8")
        self.assertEqual(
            {(r.os_block, r.closed_leg, r.thrown_leg) for r in R.read_switch_rows(self.src.switches) if not r.by_os},
            {("", "", "")},
        )
        self.src.switches.write_text(text + "1,9,,os:9:B,block:9B-end,block:9C-end,,,,,,,,\n", encoding="utf-8")
        self.fails(
            lambda: R.read_switch_rows(self.src.switches), r"Switch 9 is also on line 7; a switch's rows go together"
        )

    def test_switches_csv_and_its_dictionary_have_the_readers_columns(self) -> None:
        """switches.csv's header is SWITCH_COLUMNS then SWITCH_OPTIONAL, in order, and switches.columns.csv describes each column once."""
        with REPO.switches.open(newline="", encoding="utf-8") as fh:
            self.assertEqual(tuple(next(csv.reader(fh))), R.SWITCH_COLUMNS + R.SWITCH_OPTIONAL)
        with (REPO.switches.parent / "switches.columns.csv").open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(
            rows[0], ["column", "description", "type", "required", "key", "refs", "values"]
        )  # check_data.py
        self.assertEqual(tuple(r[0] for r in rows[1:]), R.SWITCH_COLUMNS + R.SWITCH_OPTIONAL)
        self.assertTrue(all(len(r) == len(rows[0]) and r[1].strip() for r in rows[1:]), rows)

    def test_the_views_of_switches_csv(self) -> None:
        """Staging switches (level 1, legs in row order, the first row's whole-switch columns), local switches (main and
        upper switches whose first row gives an area) and hands (main and upper rows with a hand) are views of one file."""
        rr = R.Railroad(self.src)
        self.assertEqual(rr.switches[7].os_blocks, ("OS Switch 7", "OS Switch 7b"))
        self.assertEqual(rr.switches[35].os_blocks, ("OS Switch 35b", "OS Switch 35a"))
        self.assertEqual((rr.switches[7].le_ident, rr.switches[7].hand), ("TO117", "L"))
        self.assertEqual(set(rr.switches), {r.switch for r in rr.switch_rows if r.level == 1})
        local = {s.switch: s for s in rr.local_switches}
        self.assertEqual(
            (local["101"].level, local["101"].area, local["101"].notes), (2, "Peninsula", "Yard throat crossover")
        )
        self.assertNotIn("107", local)  # a control point switch: no area here
        self.assertEqual((rr.hands["101A"].hand, rr.hands["101A"].source), ("L", "plan"))
        self.assertNotIn("225", rr.hands)  # the double crossover has a row, no hand
        self.assertFalse(any(label.isdigit() and int(label) < 100 for label in rr.hands))

    def test_interlockings(self) -> None:
        read = lambda: R.read_interlockings(self.src.interlockings)  # noqa: E731
        rr = R.Railroad(self.src, upto="inputs")
        self.assertEqual({i.level for i in rr.interlockings}, {1, 2, 3})
        self.assertEqual({i.level for i in rr.level_control_points}, {2, 3})
        self.assertEqual(
            [i.name for i in R.read_interlockings(self.src.interlockings, (1,))],
            ["Brick", "Plane", "Barn", "East End", "Princess"],
        )
        self.edit("interlockings", "3,CP 211,211,", '2,CP 211,"211,107",')
        self.fails(read, "switch 107 is in CP 107 and CP 211")
        self.edit("interlockings", '2,CP 211,"211,107",', "4,CP 211,211,")
        self.fails(read, "level is 1, 2 or 3")
        self.edit("interlockings", "4,CP 211,211,", "3,CP 201,211,")
        self.fails(read, "named, once per level; 'CP 201' is not")
        self.edit("interlockings", "3,CP 201,211,Peninsula", "3,CP 211,211,")
        self.fails(read, r"\(CP 211\): no area")
        self.edit("interlockings", "3,CP 211,211,", "3,CP 211,211,Peninsula")
        self.edit("interlockings", "1,Barn,7,,", "1,Barn,7,Barn,")
        self.fails(read, "a staging interlocking has no area")
        self.edit("interlockings", "1,Barn,7,Barn,", "1,Barn,x,,")
        self.fails(read, "switches is a list of switch numbers")

    def test_brick_and_plane_are_two_interlockings_and_brick_plane_is_a_signalled_block(self) -> None:
        # Brick holds Switches 1 and 3, Plane Switch 5 (owner, 2026-12-28); Track Brick-Plane, between them, holds a
        # train, so Masts 2L and 6R stand at its ends facing it
        got = {i.name: i for i in R.read_interlockings(REPO.interlockings, (1,))}
        self.assertEqual((got["Brick"].switches, got["Plane"].switches), (("1", "3"), ("5",)))
        self.assertEqual((got["Brick"].no_train, got["Plane"].no_train), ((), ()))
        with REPO.masts.open(newline="") as f:
            facing = {r["mast"]: r["facing"] for r in csv.DictReader(f) if r["level"] == "1"}
        self.assertEqual(facing.get("Mast 2L"), "Track Brick-Plane")
        self.assertEqual(facing.get("Mast 6R"), "Track Brick-Plane")

    def test_no_train_is_pairs_of_the_interlockings_own_switches_on_staging(self) -> None:
        read = lambda: R.read_interlockings(self.src.interlockings)  # noqa: E731
        self.edit("interlockings", ',"23,31,33",,,', ',"23,31,33",,23-7,')
        self.fails(read, "no_train is pairs of two of its switches")
        self.edit("interlockings", ',"23,31,33",,23-7,', ',"23,31,33",,23-23,')
        self.fails(read, "no_train is pairs of two of its switches")
        self.edit("interlockings", ',"23,31,33",,23-23,', ',"23,31,33",,23-33;31-33,')
        self.assertEqual(R.no_train_pairs(read()), frozenset({frozenset({"23", "33"}), frozenset({"31", "33"})}))
        self.edit("interlockings", '"107,109,111,117,119",West,', '"107,109,111,117,119",West,107-109')
        self.fails(read, "no_train is for staging")

    def test_join_main_upper_refuses_a_staging_interlocking(self) -> None:
        rr = R.Railroad(self.src, upto="inputs")
        with self.assertRaisesRegex(R.FactsError, "Brick, Plane, Barn, East End, Princess are not main or upper"):
            R.join_main_upper(rr.interlockings, [])

    def test_local_switches_and_nodes(self) -> None:
        self.append("switches", "2,101,101A,,,,L,plan,Peninsula,,,,,again")
        self.fails(
            lambda: R.read_local_switches(self.src.switches),
            r"\(Switch 101\): Switch 101 is also on line 25; a switch's rows go together",
        )
        self.append("lcos_nodes", "node:west-upper-z,3,West,42,again")
        self.fails(lambda: R.read_lcos_nodes(self.src.lcos_nodes), "both list node 42")

    def test_a_switch_in_a_control_point_and_local(self) -> None:
        self.edit("switches", "2,107,107,,,,L,plan,,,,,,", "2,107,107,,,,L,plan,West,,,,,also")
        self.fails(
            lambda: R.Railroad(self.src).main_upper_switches,
            r"switch 107 is in a control point and in switches.csv \(line \d+, CP 107\)",
        )

    def test_plan_overrides(self) -> None:
        section = lambda data: self.src.plan_overrides.write_text(
            json.dumps({"_sections": True, "staging": {}, "main_upper": data}), encoding="utf-8"
        )
        data = layer_files.read("plan_overrides", "main_upper", self.src.plan_overrides.parent)
        data["edits"].append({"op": "relabel", "map": {}})
        section(data)
        self.fails(
            lambda: R.read_plan_overrides(self.src.plan_overrides),
            r"plan_overrides.json\[main_upper\]: 2 relabel edits",
        )
        self.src.plan_overrides.write_text("{", encoding="utf-8")
        self.fails(lambda: R.read_plan_overrides(self.src.plan_overrides), "not a readable layer section .*not JSON")
        section({"edits": [{"map": {}}]})
        self.fails(lambda: R.read_plan_overrides(self.src.plan_overrides), "objects with an `op`")
        self.src.plan_overrides.write_text('{"_sections": true, "staging": {}}', encoding="utf-8")
        self.fails(lambda: R.read_plan_overrides(self.src.plan_overrides), "no section 'main_upper'")
        self.fails(
            lambda: R.read_plan_overrides(self.src.plan_overrides.with_name("main_upper.plan_overrides.json")),
            "the plan overrides are plan_overrides.json",
        )

    def test_plan_overrides_are_named_by_the_sheet_read(self) -> None:
        relabel = {"edits": [{"op": "relabel", "map": {}}]}
        self.src.plan_overrides.write_text(
            json.dumps({"_sections": True, "staging": relabel, "main_upper": relabel}), encoding="utf-8"
        )
        self.assertEqual(R.read_plan_overrides(self.src.plan_overrides).name, "plan_overrides.json[main_upper]")
        self.assertEqual(R.read_plan_overrides(self.src.plan_overrides, "staging").name, "plan_overrides.json[staging]")

    def test_hands_read_strictly(self) -> None:
        self.edit("switches", "2,101,101A,,,,L,", "2,101,101A,,,,X,")
        self.fails(
            lambda: R.read_hands(self.src.switches), r"switches.csv line 25 \(Switch 101\): hand is L, R or blank"
        )

    def test_device_map(self) -> None:
        dm = R.read_device_map(self.src.devices)
        self.assertEqual(dm.blocks["Track 107-109"].trial, {"Track 107A-109B"})
        self.assertEqual(dm.heads_by_system["IH3332"].user_name, "Head 108LA Top")
        self.assertEqual(dm.turnouts["101"].role, "turnout")
        occ = self.key("occupancy", "BS Switch 101")
        change(self.src.devices, occ, jmri_name="IS:OS101")
        self.fails(lambda: R.read_device_map(self.src.devices), "BS Switch 101 has no virtual IS:HART:C3:B:")
        change(self.src.devices, occ, jmri_name="IS:HART:C3:B:OS101")
        # a detector swapped in by its row (assignment field, ADR-028) is held to its wired M2S sensor, by the
        # column, not the level (naming-layers step 14)
        swap = self.key("occupancy", "BS Switch 107")
        system = R.read_device_map(self.src.devices).by_user("occupancy")["BS Switch 107"].system_name
        text = self.src.devices.read_text(encoding="utf-8")
        change(self.src.devices, swap, assignment="field", jmri_name=system, detector="wired", start="")
        row = R.read_device_map(self.src.devices).by_user("occupancy")["BS Switch 107"]
        self.assertEqual((row.swapped, row.jmri_name), (True, system))
        change(self.src.devices, swap, detector="planned")
        self.fails(lambda: R.read_device_map(self.src.devices), "BS Switch 107 is a field detector")
        self.src.devices.write_text(text, encoding="utf-8")
        # the master holds a (level, layer, name) once, as its own loader checks before the map is read
        change(self.src.devices, self.key("turnout", "DCC Switch 103"), user_name="DCC Switch 101")
        self.fails(
            lambda: R.read_device_map(self.src.devices),
            r"DCC Switch 101 \(level 2, turnout\): the same level, layer and user_name twice",
        )

    def test_a_master_that_cannot_be_read(self) -> None:
        self.fails(lambda: R.read_device_map(self.tmp / "missing.csv"), "cannot read it")
        self.fails(lambda: R.read_staging_rows(self.tmp / "missing.csv"), "cannot read it")
        bad = self.tmp / "devices.csv"
        bad.write_text("level,layer\n2,mast\n", encoding="utf-8")
        self.fails(lambda: R.read_device_map(bad), "the header is not the master's columns")


if __name__ == "__main__":
    unittest.main()
