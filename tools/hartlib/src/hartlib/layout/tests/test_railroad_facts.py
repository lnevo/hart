"""hartlib.layout.railroad_facts on small fixtures: the strict CSV reader, switches.csv and its lower level and
main/upper views, interlockings, stations, OS labels, plan overrides, block lengths, the device map's rows and helpers
and the main/upper join. test_railroad.py holds the same readers to the committed data through
hartlib.layout.railroad; test_station_groups.py covers the desk areas."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices  # noqa: E402
from hartlib.layout import railroad_facts as rf  # noqa: E402
from master_edit import name_store  # noqa: E402  a fixture's name store
from railroad_facts_tmp import Tmp  # noqa: E402

# ---------------------------------------------------------------- read_rows and small helpers


class ReadRows(Tmp):
    def test_required_and_optional_columns_only_values_stripped(self) -> None:
        p = self.write("a.csv", "a,b,c\n 1 ,2, 3\n")
        self.assertEqual(rf.read_rows(p, ("a",), optional=("c", "z", "a")), [(2, {"a": "1", "c": "3", "z": ""})])

    def test_an_optional_column_at_the_end_of_a_short_row_is_empty(self) -> None:
        p = self.write("a.csv", "a,b,c\n1,2\n")
        self.assertEqual(rf.read_rows(p, ("a",), optional=("c",)), [(2, {"a": "1", "c": ""})])

    def test_a_short_row_without_a_required_field_stops(self) -> None:
        p = self.write("a.csv", "a,b,c\n1,2\n")
        self.fails(lambda: rf.read_rows(p, ("a", "c")), r"^a.csv line 2: 3 fields \(a,b,c\), not 2$")

    def test_a_row_whose_quoted_field_spans_lines_is_named_by_its_first_line(self) -> None:
        p = self.write("a.csv", 'a,b\n1,"x\ny"\n\n2,3,4\n')
        self.fails(lambda: rf.read_rows(p, ("a",)), r"^a.csv line 5: 2 fields \(a,b\), not 3$")
        p = self.write("b.csv", '# note\na,b\n1,"x\ny\nz"\n2,3\n')
        self.assertEqual([n for n, _ in rf.read_rows(p, ("a",), note=True)], [3, 6])
        p = self.write("c.csv", 'a,b\n1,"x\ny",9\n')
        self.fails(lambda: rf.read_rows(p, ("a",)), r"^c.csv line 2: 2 fields \(a,b\), not 3$")

    def test_a_long_row_stops(self) -> None:
        p = self.write("a.csv", "a,b,c\n1,2,3,4\n")
        self.fails(lambda: rf.read_rows(p, ("a",)), r"^a.csv line 2: 3 fields \(a,b,c\), not 4$")

    def test_a_missing_column_stops_naming_the_header(self) -> None:
        p = self.write("a.csv", "a,b\n1,2\n")
        self.fails(lambda: rf.read_rows(p, ("a", "c", "d")), r"^a.csv: no column c, d \(the header is a,b\)$")

    def test_a_note_line_counts_in_the_line_numbers(self) -> None:
        p = self.write("a.csv", "# from somewhere\na\n1\n2\n")
        self.assertEqual([n for n, _ in rf.read_rows(p, ("a",), note=True)], [3, 4])
        self.fails(
            lambda: rf.read_rows(self.write("b.csv", "a\n1\n"), ("a",), note=True), "b.csv line 1: the note line"
        )

    def test_a_file_that_cannot_be_read(self) -> None:
        self.fails(lambda: rf.read_rows(self.tmp / "none.csv", ("a",)), r"none.csv: cannot read it")


class SmallHelpers(Tmp):
    def test_natural(self) -> None:
        self.assertEqual(
            sorted(["Switch 101", "Switch 9", "Switch 10b", "Switch 10a"], key=rf.natural),
            ["Switch 9", "Switch 10a", "Switch 10b", "Switch 101"],
        )

    def test_switch_number(self) -> None:
        for label, want in (
            ("129A", "129"),
            ("129B", "129"),
            ("223*", "223"),
            ("101B*", "101"),
            ("107", "107"),
            ("", ""),
            (None, ""),
        ):
            with self.subTest(label):
                self.assertEqual(rf.switch_number(label), want)

    def test_device_list(self) -> None:
        self.assertEqual(rf.device_list(" Track A ;; Track B;"), ["Track A", "Track B"])
        self.assertEqual(rf.device_list(""), [])
        self.assertEqual(rf.device_list(None), [])

    def test_track_labels(self) -> None:
        self.assertEqual(rf.track_labels({}), {})
        self.assertEqual(rf.track_labels({rf.TRACK_LABELS: {"Helix Outer": "Outer"}}), {"Helix Outer": "Outer"})
        for bad in ({"Helix Outer": ""}, {" ": "Outer"}, {"Helix Outer": 3}, ["Helix Outer"]):
            with self.subTest(bad):
                with self.assertRaisesRegex(rf.FactsError, "track_labels: .* is not an object of plan name to label"):
                    rf.track_labels({rf.TRACK_LABELS: bad})

    def test_sources_under_a_data_folder_and_but(self) -> None:
        data = Path("/x/data")
        s = rf.Sources.under(data, tables_xml=Path("/x/tables.xml"))
        self.assertEqual(
            (s.switches, s.interlockings, s.lcos_nodes, s.stations, s.block_lengths, s.tables),
            (
                data / "switches.csv",
                data / "schematic/interlockings.csv",
                data / "schematic/lcos_nodes.csv",
                data / "schematic/stations.csv",
                data / "block_lengths.csv",
                Path("/x/tables.xml"),
            ),
        )
        self.assertEqual(s.plan_overrides.name, "plan_overrides.json")
        self.assertEqual(s.devices, devices.master_path(data))
        swapped = s.but(switches=Path("/y.csv"))
        self.assertEqual((swapped.switches, swapped.stations), (Path("/y.csv"), s.stations))

    def test_master_at_names_the_file_holding_the_row(self) -> None:
        master = self.master()
        self.assertEqual(
            rf.master_at(master, "Switch 9", 1, "turnout"), "devices_field.csv: Switch 9 (level 1, turnout)"
        )
        self.assertEqual(
            rf.master_at(master, "No Such Row", "1", "turnout"), "devices_generated.csv: No Such Row (level 1, turnout)"
        )

    def test_master_at_with_the_index_given_names_the_row_alike(self) -> None:
        master = self.master()
        index = devices.index(master)
        for name in ("Switch 9", "No Such Row"):
            self.assertEqual(rf.master_at(master, name, 1, "turnout", index), rf.master_at(master, name, 1, "turnout"))


# ---------------------------------------------------------------- switches.csv


def sw(**cells) -> dict:
    return dict.fromkeys(rf.SWITCH_COLUMNS + rf.SWITCH_OPTIONAL, "") | {k: str(v) for k, v in cells.items()}


# The fixture's name store: the lower level blocks its rows give by ID (a one-file master beside it, SwitchFiles)
NAMES = {
    "os:1": "OS Switch 1",
    "block:1B-end": "Track A",
    "block:1C-end": "Track B",
    "os:7:A-13C": "OS Switch 7",
    "block:5C-7B": "Track Scale",
    "os:7:A-5B": "OS Switch 7b",
    "block:c": "Track C",
    "block:d": "Track D",
}


def write_names(path: Path, names: dict[str, str] = NAMES) -> Path:
    """A one-file device master at `path` holding a level 1 block of each {id: user name} in `names`."""
    return name_store(path, names)


def switch_rows() -> list[dict]:
    """Lower level Switch 1 (one OS block) and the Switch 7 crossover (two), main 101 (halves A and B) and the local
    switch 107, and upper 201. The rows sit on lines 2 to 8."""
    return [
        sw(
            level=1,
            switch=1,
            os_id="os:1",
            closed_id="block:1B-end",
            thrown_id="block:1C-end",
            hand="L",
            hand_source="owner",
            le_ident="TOL1",
            cats_inverted="no",
            ctc_is=1,
            ctc_signals="yes",
        ),
        sw(
            level=1,
            switch=7,
            os_id="os:7:A-13C",
            closed_id="block:5C-7B",
            thrown_id="os:7:A-5B",
            hand="L",
            hand_source="owner",
            le_ident="TO117",
            cats_inverted="yes",
            ctc_is=7,
            ctc_signals="no",
        ),
        sw(level=1, switch=7, os_id="os:7:A-5B", closed_id="block:c", thrown_id="block:d"),
        sw(level=2, switch=101, half="101A", hand="R", hand_source="plan"),
        sw(level=2, switch=101, half="101B", hand_source="plan"),
        sw(level=2, switch=107, half="107", hand="L", hand_source="owner", area="Yard", notes="a yard switch"),
        sw(level=3, switch=201, half="201"),
    ]


def lower_level_rows() -> list[tuple[int, dict[str, str]]]:
    """Lower level rows of the master in read_lower_level_rows' form: Switch 1's turnout, and a block that is no
    turnout."""
    blank = dict.fromkeys(rf.LOWER_LEVEL_COLUMNS, "")
    return [
        (2, blank | dict(layer="turnout", user_name="Switch 1", system_name="M2T1", dcc="100", cp="Brick")),
        (3, blank | dict(layer="block", user_name="Switch 7", system_name="IB7")),
    ]


class SwitchFiles(Tmp):
    """switches.csv fixtures, each with its name store beside it (a one-file devices.csv of NAMES, which
    read_switch_rows finds there); no tests of its own, so a subclass runs only its own."""

    def path(self, rows=None) -> Path:
        write_names(self.tmp / devices.ONE_FILE)
        return self.write_rows(
            "switches.csv", rf.SWITCH_COLUMNS + rf.SWITCH_OPTIONAL, switch_rows() if rows is None else rows
        )

    def changed(self, line: int, **cells) -> Path:
        """The fixture with the row on `line` changed."""
        rows = switch_rows()
        rows[line - 2] |= {k: str(v) for k, v in cells.items()}
        return self.path(rows)


class SwitchRows(SwitchFiles):
    def test_the_rows_in_file_order(self) -> None:
        rows = rf.read_switch_rows(self.path())
        self.assertEqual(
            [(r.line, r.level, r.switch, r.key) for r in rows],
            [
                (2, 1, 1, "OS Switch 1"),
                (3, 1, 7, "OS Switch 7"),
                (4, 1, 7, "OS Switch 7b"),
                (5, 2, 101, "101A"),
                (6, 2, 101, "101B"),
                (7, 2, 107, "107"),
                (8, 3, 201, "201"),
            ],
        )
        self.assertEqual([r.by_os for r in rows], [True] * 3 + [False] * 4)
        self.assertEqual(
            (rows[0].os_id, rows[0].closed_id, rows[0].thrown_id), ("os:1", "block:1B-end", "block:1C-end")
        )

    def test_switch_groups_by_level(self) -> None:
        rows = rf.read_switch_rows(self.path())
        self.assertEqual(
            {n: [r.line for r in rs] for n, rs in rf.switch_groups(rows, (1,)).items()}, {1: [2], 7: [3, 4]}
        )
        self.assertEqual(list(rf.switch_groups(rows, rf.LEVEL_NUMBERS)), [101, 107, 201])
        self.assertEqual(rf.switch_groups(rows, ()), {})

    def test_local_switches_are_main_and_upper_first_rows_with_an_area(self) -> None:
        want = [rf.LocalSwitch(7, "107", 2, "Yard", "a yard switch")]
        self.assertEqual(rf.local_switches(rf.read_switch_rows(self.path())), want)
        self.assertEqual(rf.read_local_switches(self.path()), want)

    def test_the_owners_wired_exception_is_read_onto_the_local_switch(self) -> None:
        got = rf.read_local_switches(self.changed(7, wired="yes"))
        self.assertEqual(got, [rf.LocalSwitch(7, "107", 2, "Yard", "a yard switch", wired=True)])
        main = rf.join_main_upper([], got)
        self.assertTrue(main["107"].wired)

    def test_a_file_with_no_wired_column_reads_no_exception(self) -> None:
        write_names(self.tmp / devices.ONE_FILE)
        p = self.write_rows("switches.csv", rf.SWITCH_COLUMNS, switch_rows(), dropped=rf.SWITCH_OPTIONAL)
        self.assertEqual([r.wired for r in rf.read_local_switches(p)], [False])

    def test_hands_are_the_half_keyed_rows_that_give_one(self) -> None:
        want = {"101A": rf.Hand(5, "101A", "R", "plan"), "107": rf.Hand(7, "107", "L", "owner")}
        self.assertEqual(rf.hands(rf.read_switch_rows(self.path())), want)
        self.assertEqual(rf.read_hands(self.path()), want)

    def test_a_bad_row_stops_naming_the_file_and_line(self) -> None:
        cases = (
            ((8, dict(switch="x")), r"switches.csv line 8: switch is a whole number, not 'x'"),
            ((8, dict(level=4)), r"line 8 \(Switch 201\): level is 1, 2 or 3"),
            (
                (8, dict(level=2, switch=101, half=101)),
                r"line 8 \(Switch 101\): Switch 101 is also on line 5; a switch's rows "
                r"go together",
            ),
            (
                (8, dict(level=1, switch=101, half="", os_id="os:101", closed_id="a", thrown_id="b")),
                r"switches.csv lines 5 \(level 2\) and 8 \(level 1\) both use Switch 101",
            ),
            ((6, dict(half="101A")), r"switches.csv lines 5 and 6: both are 101A"),
            ((8, dict(half="201C")), r"line 8 \(Switch 201\): half is 201, 201A or 201B, not '201C'"),
            ((8, dict(le_ident="TO1")), r"line 8 \(Switch 201\): le_ident bind"),
            (
                (8, dict(os_id="os:201")),
                r"line 8 \(Switch 201\): a lower level row is keyed by its OS block.*not os_id 'os:201'",
            ),
            ((8, dict(closed_id="block:x")), r"line 8 \(Switch 201\): closed_id and thrown_id go with an os_id"),
            ((8, dict(hand="X", hand_source="owner")), r"line 8 \(Switch 201\): hand is L, R or blank, got 'X'"),
            ((8, dict(hand="L")), r"line 8 \(Switch 201\): a hand needs a hand_source.*got hand 'L', hand_source ''$"),
            (
                (8, dict(hand_source="owner")),
                r"line 8 \(Switch 201\): a hand needs a hand_source.*got hand '', hand_source 'owner'$",
            ),
            (
                (8, dict(hand="L", hand_source="guess")),
                r"line 8 \(Switch 201\): a hand needs a hand_source.*got hand 'L', hand_source 'guess'$",
            ),
            ((6, dict(area="Yard")), r"line 6 \(Switch 101\): area hold.*first row \(line 5\) only$"),
            (
                (4, dict(hand="L", hand_source="owner")),
                r"line 4 \(Switch 7\): hand, hand_source hold.*first row \(line 3\) only$",
            ),
            ((2, dict(half="1")), r"line 2 \(Switch 1\): a row keyed by its OS block has no half"),
            ((2, dict(hand_source="plan")), r"line 2 \(Switch 1\): hand_source plan is for rows keyed by their half"),
            ((2, dict(os_id="os:2")), r"line 2 \(Switch 1\): a row keyed by its OS block gives the device IDs"),
            ((2, dict(thrown_id="")), r"line 2 \(Switch 1\): a row keyed by its OS block gives the device IDs"),
            (
                (2, dict(closed_id="block:x")),
                r"line 2 \(Switch 1\): closed_id block:x is no level 1 device of the "
                r"device master",
            ),
            ((4, dict(os_id="os:7:A-9")), r"line 4 \(Switch 7\): os_id os:7:A-9 is no level 1 device"),
            ((2, dict(os_id="")), r"line 2 \(Switch 1\): a lower level row is keyed by its OS block"),
            ((7, dict(wired="no")), r"line 7 \(Switch 107\): wired is yes or blank, not 'no'"),
            ((8, dict(wired="yes")), r"line 8 \(Switch 201\): wired yes is for a local switch.*wired already$"),
            ((2, dict(wired="yes")), r"line 2 \(Switch 1\): wired is for main and upper switches"),
            ((6, dict(wired="yes", area="")), r"line 6 \(Switch 101\): wired yes is for a local switch"),
        )
        for (line, cells), pattern in cases:
            with self.subTest(cells):
                self.fails(lambda: rf.read_switch_rows(self.changed(line, **cells)), pattern)

    def test_a_half_keyed_switch_has_one_row_or_both_halves(self) -> None:
        rows = switch_rows()
        del rows[4]  # 101A alone
        self.fails(
            lambda: rf.read_switch_rows(self.path(rows)),
            r"line 5 \(Switch 101\): a switch keyed by its halves has one row, half 101, or two, halves 101A "
            r"and 101B; not 101A",
        )

    def test_a_missing_column_stops(self) -> None:
        p = self.write_rows(
            "switches.csv", rf.SWITCH_COLUMNS[:-1], switch_rows(), dropped=rf.SWITCH_COLUMNS[-1:] + rf.SWITCH_OPTIONAL
        )
        self.fails(lambda: rf.read_switch_rows(p), r"switches.csv: no column notes")

    def test_the_labels_are_the_name_stores_names_of_the_ids(self) -> None:
        rows = rf.read_switch_rows(self.path())
        self.assertEqual(
            [(r.os_block, r.closed_leg, r.thrown_leg) for r in rows[:3]],
            [
                ("OS Switch 1", "Track A", "Track B"),
                ("OS Switch 7", "Track Scale", "OS Switch 7b"),
                ("OS Switch 7b", "Track C", "Track D"),
            ],
        )
        self.assertEqual({(r.os_block, r.closed_leg, r.thrown_leg) for r in rows[3:]}, {("", "", "")})

    def test_a_rename_in_the_name_store_relabels_the_row(self) -> None:
        """A rename by ID in the device master alone reaches SwitchRow, with switches.csv as it was."""
        path = self.path()
        before = path.read_bytes()
        write_names(self.tmp / devices.ONE_FILE, NAMES | {"os:1": "OS Brick", "block:1B-end": "Track Brick Lead"})
        row = rf.read_switch_rows(path)[0]
        self.assertEqual(
            (row.os_block, row.closed_leg, row.thrown_leg, row.key),
            ("OS Brick", "Track Brick Lead", "Track B", "OS Brick"),
        )
        self.assertEqual(path.read_bytes(), before)

    def test_a_callers_names_win(self) -> None:
        names = {("1", i): n.upper() for i, n in NAMES.items()}
        self.assertEqual(rf.read_switch_rows(self.path(), names)[0].closed_leg, "TRACK A")

    def test_a_name_column_stops(self) -> None:
        """The file holds IDs only: a label column back in the header stops the read, whatever its cells hold."""
        for label in rf.LABEL_COLUMNS:
            with self.subTest(label):
                p = self.write_rows(
                    "switches.csv", rf.SWITCH_COLUMNS + (label,), switch_rows(), dropped=rf.SWITCH_OPTIONAL
                )
                self.fails(lambda: rf.read_switch_rows(p), rf"switches.csv: {label} are no columns")


class StagingSwitches(SwitchFiles):
    def test_a_switch_of_the_os_keyed_rows_with_its_turnout_row(self) -> None:
        got = rf.read_switches(self.path(), self.tmp / "devices.csv", lower_level_rows())
        self.assertEqual(list(got), [1, 7])
        self.assertEqual(
            got[1],
            rf.Switch(
                number=1,
                level=1,
                le_ident="TOL1",
                cats_inverted=False,
                ctc_is=1,
                ctc_signals=True,
                legs=(rf.Leg("OS Switch 1", "Track A", "Track B", "os:1"),),
                hand="L",
                hardware="M2T1",
                dcc="100",
                cp="Brick",
            ),
        )
        s7 = got[7]
        self.assertEqual(
            (s7.os_blocks, s7.hand, s7.cats_inverted, s7.ctc_signals),
            (("OS Switch 7", "OS Switch 7b"), "L", True, False),
        )
        self.assertEqual((s7.hardware, s7.dcc, s7.cp), ("", "", ""))  # the master's "Switch 7" is no turnout row
        self.assertEqual((s7.turnout, s7.uss_slot, got[1].uss_slot), ("Switch 7", 3, 0))

    def test_staging_switches_takes_rows_read_already(self) -> None:
        got = rf.lower_level_switches(
            rf.read_switch_rows(self.path()), self.path(), self.tmp / "devices.csv", lower_level_rows()
        )
        self.assertEqual(list(got), [1, 7])
        self.assertEqual(
            (got[1].hardware, got[1].dcc, got[1].uss_slot, got[7].turnout, got[7].uss_slot),
            ("M2T1", "100", 0, "Switch 7", 3),
        )

    def test_a_bad_first_row_stops(self) -> None:
        cases = (
            (
                (2, dict(le_ident="", ctc_signals="")),
                r"line 2 \(Switch 1\): a lower level switch's first row gives "
                r"le_ident, ctc_signals$",
            ),
            ((3, dict(ctc_is=1)), r"switches.csv lines 2 \(Switch 1\) and 3 \(Switch 7\) both use USS lever IS1$"),
            ((2, dict(cats_inverted="maybe")), r"line 2 \(Switch 1\): expected yes or no, got 'maybe'"),
            ((2, dict(ctc_is="x")), r"line 2 \(Switch 1\): ctc_is is a whole number, not 'x'"),
        )
        for (line, cells), pattern in cases:
            with self.subTest(cells):
                self.fails(
                    lambda: rf.read_switches(self.changed(line, **cells), self.tmp / "d.csv", lower_level_rows()),
                    pattern,
                )

    def test_switch_turnouts_looks_at_the_numbers_asked_for(self) -> None:
        rows = lower_level_rows()
        self.assertEqual(rf.switch_turnouts(self.tmp / "d.csv", rows, [1, 7]), {1: rows[0][1]})
        self.assertEqual(rf.switch_turnouts(self.tmp / "d.csv", rows, []), {})
        twice = rows + [(4, rows[0][1] | {"system_name": "M2T2"})]
        self.fails(
            lambda: rf.switch_turnouts(self.master(), twice, [1]),
            r"Switch 1 \(level 1, turnout\): two rows are both the turnout Switch 1",
        )


class StagingDevicesRead(Tmp):
    """read_lower_level_devices on rows given; a fixture master names a row in a message."""

    def rows(self, **cells):
        return [
            (2, dict.fromkeys(rf.LOWER_LEVEL_COLUMNS, "") | dict(layer="turnout", user_name="Switch 1", dcc="100")),
            (3, dict.fromkeys(rf.LOWER_LEVEL_COLUMNS, "") | dict(layer="block", user_name="OS Switch 1") | cells),
        ]

    def test_the_rows_by_layer_and_name(self) -> None:
        got = rf.read_lower_level_devices(self.master(), self.rows())
        self.assertEqual(
            [(r.line, r.layer, r.user_name, r.dcc) for r in got.rows],
            [(2, "turnout", "Switch 1", "100"), (3, "block", "OS Switch 1", "")],
        )
        self.assertEqual(got.by_name[("block", "OS Switch 1")].line, 3)
        self.assertEqual((got.names("turnout"), got.names("mast")), ({"Switch 1"}, set()))

    def test_an_empty_name_or_a_dcc_that_is_no_number_stops(self) -> None:
        with self.assertRaisesRegex(rf.FactsError, "user_name is empty"):
            rf.read_lower_level_devices(self.master(), self.rows(user_name=""))
        with self.assertRaisesRegex(rf.FactsError, r"dcc is a number or blank, not 'x1'"):
            rf.read_lower_level_devices(self.master(), self.rows(dcc="x1"))


# ---------------------------------------------------------------- interlockings, stations, OS labels, nodes


class Interlockings(Tmp):
    ROWS = [
        dict(level=1, interlocking="Brick", switches="1,3"),
        dict(level=2, interlocking="CP 101", switches="101, 103", area="North"),
        dict(level=3, interlocking="CP 201", switches="201", area="South", notes="a note"),
    ]

    def path(self, *extra: dict) -> Path:
        return self.write_rows(
            "interlockings.csv", ("level", "interlocking", "switches", "area", "notes"), self.ROWS + list(extra)
        )

    def test_every_level_or_the_levels_asked_for(self) -> None:
        got = rf.read_interlockings(self.path())
        self.assertEqual(got[1], rf.Interlocking(3, 2, "CP 101", ("101", "103"), "North", ""))
        self.assertEqual([i.name for i in got], ["Brick", "CP 101", "CP 201"])
        self.assertEqual([i.name for i in rf.read_interlockings(self.path(), levels=(2,))], ["CP 101"])
        # the same name on another level is fine
        self.assertEqual(len(rf.read_interlockings(self.path(dict(level=1, interlocking="CP 101", switches="5")))), 4)

    def test_a_bad_row_stops_whatever_levels_are_asked_for(self) -> None:
        cases = (
            (dict(level=4, interlocking="X", switches="5", area="A"), r"line 5: level is 1, 2 or 3"),
            (dict(level=2, interlocking="X", switches=""), r"line 5 \(X\): switches is a list of switch numbers"),
            (
                dict(level=2, interlocking="X", switches="105,1a", area="A"),
                r"switches is a list of switch numbers, not '105,1a'",
            ),
            (
                dict(level=2, interlocking="CP 101", switches="105", area="A"),
                r"line 5: an interlocking is named, once per level",
            ),
            (dict(level=2, interlocking="", switches="105", area="A"), r"line 5: an interlocking is named"),
            (
                dict(level=2, interlocking="CP 103", switches="103", area="A"),
                r"line 5: switch 103 is in CP 101 and CP 103",
            ),
            (
                dict(level=1, interlocking="Plane", switches="5", area="A"),
                r"line 5 \(Plane\): a lower level interlocking has no area",
            ),
            (dict(level=3, interlocking="CP 203", switches="203"), r"line 5 \(CP 203\): no area"),
        )
        for row, pattern in cases:
            with self.subTest(row):
                self.fails(lambda: rf.read_interlockings(self.path(row), levels=(1,)), pattern)


if __name__ == "__main__":
    unittest.main()
