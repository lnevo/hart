"""The device map's small readers and lower level helpers that had no test of their own: helix_pins, read_places,
loop_placeholder, helix_ends, line_cp, part_row, piece_trials, the steps of device_map_as_built.py and
taken_bean_names. They pin the behaviour the split of build_device_map.py into device_map_inputs.py,
device_map_schematic.py and the other device_map modules keeps; none needs the schematic plugin."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_device_map as bdm  # noqa: E402
import device_map_as_built as as_built  # noqa: E402
import device_map_inputs as inputs  # noqa: E402
import device_map_level_keys as level_keys  # noqa: E402
import device_map_master as master  # noqa: E402
import device_map_schematic as schematic  # noqa: E402
from hartlib.layout import railroad  # noqa: E402
from hartlib.layout import devices, parked, tables_build, wiring  # noqa: E402

WIRING_HEAD = ",".join(wiring.COLUMNS) + "\n"
STATIONS_HEAD = "level,station,switches,tracks,desk_code,notes\n"
INTERLOCKINGS_HEAD = "level,interlocking,switches,area,notes\n"


def field_row(**cells: str) -> dict[str, str]:
    return dict(dict.fromkeys(devices.COLUMNS, ""), **cells)


def fake_blocks(*, blocks=(), ids=None, parts=None, tracks=None, **given) -> as_built.AsBuiltBlocks:
    """The lower level's drawn blocks with nothing in them but what a test gives."""
    empty = dict(
        level=1,
        lay=SimpleNamespace(parts=parts or {}, tracks=tracks or {}),
        blocks=set(blocks),
        trials=dict.fromkeys(blocks, ""),
        ids=ids or {},
        cp_of={},
        field={},
        pins=[],
        wired={},
        places=inputs.Places({}, {}, {}, {}),
        helix={},
        numbers=master.NameMemory({}, set()),
        bad=[],
    )
    return as_built.AsBuiltBlocks(**{**empty, **given})


class TempFiles(unittest.TestCase):
    def file(self, name: str, text: str) -> Path:
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name) / name
        p.write_text(text, encoding="utf-8")
        return p


class Readers(TempFiles):
    def test_helix_pins_are_the_main_and_upper_helix_detectors_by_staging_block_id(self):
        """naming-layers step 5: {lower level helix block id: pin}, the main or upper helix track's switch label (101 of
        det:block:101A-helix) found in the helix map, so a renamed helix track keeps its detector."""
        p = self.file(
            "wiring.csv",
            WIRING_HEAD + "2,detector,det:block:101A-helix,,,,,,node:helix-upper-b,2,,,planned,\n"
            "2,detector,det:track:107-109,,107,109,,,node:north-main-a,1,,,planned,\n"
            "2,detector,det:os:107,,,,,,node:north-main-a,2,,,planned,\n"
            "1,detector,det:block:7A-13C,,,,,,node:west-lower-b,1,,,wired,\n",
        )
        self.assertEqual(bdm.helix_pins(p), {"block:39B-helix": (31, 1)})
        self.assertEqual(bdm.helix_pins(p, {"101": "block:37B-helix"}), {"block:37B-helix": (31, 1)})
        with self.assertRaisesRegex(
            bdm.MapError,
            r"line 2: det:block:101A-helix is on helix switch 101, which the "
            r"helix map \(125\) does not have",
        ):
            bdm.helix_pins(p, {"125": "block:37B-helix"})

    def test_helix_pins_of_the_committed_file(self):
        self.assertEqual(bdm.helix_pins(), {"block:39B-helix": (31, 1), "block:37B-helix": (31, 0)})

    def test_a_bad_wiring_file_is_a_map_error(self):
        p = self.file(
            "wiring.csv", WIRING_HEAD + "2,detector,det:block:101A-helix,,,,,,node:helix-upper-b,9,,,planned,\n"
        )
        with self.assertRaisesRegex(bdm.MapError, "index is 1 to 8"):
            bdm.helix_pins(p)

    def places(self, stations: str, interlockings: str):
        """read_places of these rows: stations.csv in a schematic folder of a copy whose field and generated files
        are the repo's (the name store names the tracks cell's block IDs from them)."""
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root = Path(d.name)
        (root / "schematic").mkdir()
        for name in (devices.FIELD_FILE, devices.GENERATED_FILE):
            (root / name).write_bytes((devices.field_path().parent / name).read_bytes())
        path = root / "schematic" / "stations.csv"
        path.write_text(STATIONS_HEAD + stations, encoding="utf-8")
        return bdm.read_places(path, self.file("interlockings.csv", INTERLOCKINGS_HEAD + interlockings))

    def test_read_places(self):
        got = self.places(
            '1,West Yard,"3,5",block:3B-end;block:3C-end,WY,\n2,Princess,131,none,PR,\n',
            '1,Brick,"1,3",,\n2,CP 127,"127,129",West,\n',
        )
        self.assertEqual(
            got.of,
            {
                "3": ("West Yard",),
                "5": ("West Yard",),
                "131": ("Princess",),
                "1": ("Brick",),
                "127": ("CP 127",),
                "129": ("CP 127",),
            },
        )
        self.assertEqual(got.order, {"West Yard": 0, "Princess": 1, "Brick": 2, "CP 127": 3})
        self.assertEqual(got.level, {"West Yard": 1, "Princess": 2, "Brick": 1, "CP 127": 2})
        self.assertEqual(got.tracks, {"Track W-1": ["West Yard"], "Track W-2": ["West Yard"]})

    def test_a_place_on_two_levels_stops(self):
        with self.assertRaisesRegex(bdm.MapError, "Brick is a station or control point of levels 1 and 2"):
            self.places("1,Brick,3,none,BK,\n", "2,Brick,127,West,\n")

    def test_an_unreadable_places_file_is_a_map_error(self):
        with self.assertRaisesRegex(bdm.MapError, "stations.csv"):
            self.places("1,,3,none,BK,\n", "")

    def test_loop_placeholder(self):
        self.assertEqual(bdm.loop_placeholder("Track 107 Loop", 2), "Track 107 Loop 2")
        self.assertEqual(bdm.loop_placeholder("Track 107-109", None), "Track 107-109")

    def test_staging_nodes_are_lcos_nodes_level_1(self):
        want = {n.node for n in railroad.read_lcos_nodes(railroad.Sources.under().lcos_nodes) if n.level == 1}
        self.assertEqual(bdm.lower_level_nodes(), want)
        self.assertTrue(want)


class Places(unittest.TestCase):
    PLACES = bdm.Places(
        of={"57": ("Princess",), "131": ("CP 127",), "3": ("West Yard",)},
        order={"West Yard": 0, "Princess": 1, "CP 127": 2},
        level={"West Yard": 1, "Princess": 2, "CP 127": 2},
        tracks={"Track Helix Outer": ["West Yard"]},
    )

    def test_helix_ends_are_both_levels_switches(self):
        helix = {"x": {"block": "Track Helix Outer", "lower_level_switch": "57", "level_switch": "131A"}}
        self.assertEqual(bdm.helix_ends(helix), {"Track Helix Outer": {"57", "131"}})

    def test_line_cp_puts_the_rows_own_level_first(self):
        track = {"ends": [("sw", "131"), ("helix", "x")]}
        ends = {"Track Helix Outer": {"57", "131"}}
        self.assertEqual(bdm.line_cp("Track Helix Outer", 2, track, self.PLACES, ends), "Princess;CP 127;West Yard")
        self.assertEqual(bdm.line_cp("Track Helix Outer", "1", track, self.PLACES, ends), "West Yard;Princess;CP 127")
        self.assertEqual(bdm.line_cp("Track Helix Outer", 2, track, self.PLACES), "CP 127;West Yard")

    def test_a_block_in_no_place_has_no_cp(self):
        self.assertEqual(bdm.line_cp("Track 9-11", 1, {"ends": [("sw", "9"), ("sw", "11")]}, self.PLACES), "")


class StagingHelpers(TempFiles):
    def test_part_row(self):
        part = {"track": {"cm": 30, "ends": [("sw", "5"), ("sw", "3")]}, "part_of": "OS Switch 3", "why": "a link"}
        row = bdm.part_row("1", "Track 3-5", part, "Track 3B")
        self.assertEqual(set(row), set(devices.COLUMNS))
        self.assertEqual(
            (
                row["level"],
                row["layer"],
                row["role"],
                row["assignment"],
                row["part_of"],
                row["trial_name"],
                row["written_by"],
            ),
            ("1", "block", "part", "none", "OS Switch 3", "Track 3B", "build_device_map.py"),
        )
        self.assertEqual(
            row["notes"], "a piece of the 30 cm track from Switch 3 to Switch 5, part of OS Switch 3 (a link)"
        )
        self.assertTrue(row["description"])

    def test_piece_trials_keys_each_strand_and_skips_one_inside_a_crossover(self):
        got = bdm.piece_trials(
            {0: {"s1": ["Track A", "Track B"], "s2": ["OS Switch 9"]}},
            {0: {"s1": ("3B-5A", True)}},
            {0: {"OS Switch 9"}},
        )
        self.assertEqual(got, {"Track A": ["Track 3B-5A 2/2"], "Track B": ["Track 3B-5A 1/2"]})

    def test_piece_trials_stops_on_a_strand_with_no_key(self):
        with self.assertRaisesRegex(bdm.MapError, "strand s1 of band 0 has blocks"):
            bdm.piece_trials({0: {"s1": ["Track A"]}}, {0: {}}, {0: set()})

    def test_a_spare_is_named_by_its_input(self):
        (row,) = as_built.as_built_spares(fake_blocks(pins=[inputs.LowerLevelPin(3, "", 13, 0)]))
        self.assertEqual(
            (
                row["level"],
                row["layer"],
                row["role"],
                row["user_name"],
                row["assignment"],
                row["node"],
                row["system_name"],
                row["jmri_name"],
                row["wiring"],
            ),
            ("1", "occupancy", "spare", "unused Block 13-1", "spare", "13", "M2S1300", "M2S1300", "Node: 13 Block: 1"),
        )
        self.assertEqual(row["detector"], "none")  # a spare detector is none

    @staticmethod
    def barn(comment):
        track = {"name": "Track Barn", "ends": [("sw", "7"), ("sw", "13")], "loop": False}
        return fake_blocks(
            blocks=("Track Barn",),
            ids={"Track Barn": "block:7A-13C"},
            tracks={"Track Barn": (track, None)},
            field={("1", "block:7A-13C"): field_row(jmri_comment=comment)},
            wired={"block:7A-13C": inputs.LowerLevelPin(2, "Track Barn", 13, 1, "block:7A-13C")},
        )

    def test_a_blocks_detector_fills_the_occupancy_mark(self):
        given = self.barn(f"Barn track; {devices.OCCUPANCY_MARK}")
        got = as_built.as_built_block(given, "Track Barn", {})
        self.assertEqual((got["node"], got["jmri_comment"]), ("13", "Barn track; occupancy Block 13-2 / M2S1301"))
        self.assertEqual(given.bad, [])

    def test_a_comment_with_no_mark_for_the_detector_is_a_problem(self):
        given = self.barn("Barn track")
        as_built.as_built_block(given, "Track Barn", {})
        self.assertEqual(len(given.bad), 1)
        self.assertIn("Track Barn: its jmri_comment 'Barn track' has no", given.bad[0])

    def test_taken_bean_names_leave_out_the_staging_blocks_the_builder_numbers(self):
        """Naming-layers step 7: the builder numbers the lower level's parts and any block with no field row, so its own
        level 1 block rows' names are its memory, not taken; a field row's (no writer) and other levels' are."""

        def row(level, role, *names, writer="build_device_map.py"):
            return dict(
                level=level,
                layer="block",
                role=role,
                system_name=names[0],
                jmri_name=names[1],
                layout_block=names[2],
                written_by=writer,
            )

        got = master.taken_bean_names(
            [
                row("1", "part", "", "IB:AUTO:0060", "ILB60"),
                row("1", "track", "", "IB:AUTO:0062", "ILB62"),
                row("2", "part", "", "IB:AUTO:0061", "ILB61"),
                row("1", "track", "IB:AUTO:0010", "", "ILB10", writer=""),
            ]
        )
        self.assertFalse({"IB:AUTO:0060", "ILB60", "IB:AUTO:0062", "ILB62"} & got)
        self.assertLessEqual({"IB:AUTO:0061", "ILB61", "IB:AUTO:0010", "ILB10"}, got)

    def test_taken_bean_names_read_a_rewritten_file_again(self):
        """The scan of the two files is cached on their text: a rewrite of the same size and mtime is seen."""
        p = self.file("template.xml", "<b>IB:AUTO:0901</b>")
        when = p.stat()
        with (
            unittest.mock.patch.object(tables_build, "TEMPLATE", p),
            unittest.mock.patch.object(parked, "PARKED_XML", p),
        ):
            self.assertEqual(master.taken_bean_names([]), {"IB:AUTO:0901"})
            p.write_text("<b>IB:AUTO:0902</b>", encoding="utf-8")
            os.utime(p, ns=(when.st_atime_ns, when.st_mtime_ns))
            self.assertEqual(master.taken_bean_names([]), {"IB:AUTO:0902"})


class StagingRowSteps(unittest.TestCase):
    """as_built_level_rows' steps over a fake block layer: what each reads of the field rows and the problems it
    finds."""

    def test_unnamed_blocks_are_those_the_owner_gives_no_bean_names(self):
        given = fake_blocks(
            blocks=("A", "B", "C", "D"),
            ids={"A": "block:a", "B": "block:b", "C": "block:c"},
            field={
                ("1", "block:b"): field_row(jmri_name="IB:AUTO:0001", layout_block="ILB1"),
                ("1", "block:c"): field_row(user_name="Track C", jmri_name="IB:AUTO:0002"),
            },
        )
        self.assertEqual(list(as_built.as_built_beans(given)), ["A"])
        self.assertEqual(len(given.bad), 1)
        self.assertIn("lower level block Track C (id block:c): it gives jmri_name but not layout_block", given.bad[0])

    def test_a_pin_on_a_helix_block_or_an_undrawn_block_is_a_problem(self):
        given = fake_blocks(
            blocks=("H", "T"),
            ids={"H": "block:h", "T": "block:t"},
            helix={"H": {"37", "131"}},
            pins=[
                inputs.LowerLevelPin(2, "H", 13, 0, "block:h"),
                inputs.LowerLevelPin(3, "X", 13, 1, "block:x"),
                inputs.LowerLevelPin(4, "T", 13, 2, "block:t"),
                inputs.LowerLevelPin(5, "", 13, 3),
            ],
        )
        as_built.check_pins(given)
        self.assertEqual(len(given.bad), 2)
        self.assertIn("line 2: H is a helix block", given.bad[0])
        self.assertIn("line 3: the lower level has no block X (block:x)", given.bad[1])

    def test_block_role_by_id_then_by_track_ends(self):
        def role(name, ident):
            given = fake_blocks(blocks=(name,), ids={name: ident}, tracks={"Track T": ({"ends": []}, None)})
            return as_built.as_built_block(given, name, {})["role"]

        self.assertEqual(role("OS Switch 5", "os:5"), "os")
        self.assertEqual(role("OS Switch 5", "os:5:A-B"), "xover_corner")
        with unittest.mock.patch.object(as_built, "line_role", side_effect=bdm.MapError("no role")):
            with self.assertRaisesRegex(bdm.MapError, "^no role$"):
                role("Track T", "block:t")
        with unittest.mock.patch.object(as_built, "line_role", return_value="spur"):
            self.assertEqual(role("Track T", "block:t"), "spur")

    def test_a_field_row_is_a_drawn_blocks_by_id_or_by_the_name_of_a_block_with_no_id(self):
        field = {
            ("1", "block:a"): field_row(layer="block", user_name="Owner A"),
            ("1", "block:b"): field_row(layer="block", user_name="B"),
            ("1", "det:block:a"): field_row(layer="occupancy", user_name="B"),
            ("1", "switch:1"): field_row(layer="turnout", user_name="Switch 1"),
            ("2", "block:c"): field_row(layer="block", user_name="C"),
        }
        given = fake_blocks(blocks=("A", "B"), ids={"A": "block:a"}, field=field)
        as_built.check_field_rows(given)
        self.assertEqual(given.bad, [])
        given = fake_blocks(blocks=("A", "Z"), ids={"A": "block:a"}, field=field)
        as_built.check_field_rows(given)
        self.assertEqual(len(given.bad), 1)
        self.assertRegex(given.bad[0], r"the drawing has no block for: block B \(id block:b\)$")

    def test_spares_are_unblocked_pins_and_pins_on_a_part(self):
        spare_pin, part_pin = inputs.LowerLevelPin(2, "", 13, 0), inputs.LowerLevelPin(3, "P", 13, 1, "block:p")
        given = fake_blocks(
            ids={"P": "block:p"},
            parts={"P": {}},
            field={("1", "x"): field_row(layer="occupancy", user_name="unused Block 13-1")},
            pins=[spare_pin, part_pin, inputs.LowerLevelPin(4, "T", 13, 2, "block:t")],
        )
        got = as_built.as_built_spares(given)
        self.assertEqual([r["user_name"] for r in got], ["unused Block 13-1", "unused Block 13-2"])
        as_built.check_field_rows(given)
        self.assertEqual(len(given.bad), 1)  # the row is not listed a second time, as one with no block
        self.assertIn("occupancy unused Block 13-1 is a spare input", given.bad[0])


class TheSplit(TempFiles):
    """The readers live in device_map_inputs.py, which never loads the builder; build_device_map re-exports them."""

    READERS = (
        "CPS",
        "NODES",
        "OS_BLOCK",
        "PINS",
        "LOWER_LEVEL_SHEET",
        "STATIONS",
        "UID",
        "WIRING",
        "Places",
        "LowerLevelPin",
        "frozen_wires",
        "helix_pins",
        "loop_placeholder",
        "read_places",
        "read_lower_level_pins",
        "lower_level_cps",
        "lower_level_nodes",
        "lower_level_switches",
        "wiring_rows",
    )

    def test_the_builder_re_exports_the_readers(self):
        for name in self.READERS:
            with self.subTest(name=name):
                self.assertIs(getattr(bdm, name), getattr(inputs, name))
        self.assertIs(bdm.SOURCES, inputs.SOURCES)

    LEVEL_KEYS = ("helix_ends", "level_keys", "line_cp", "part_row", "piece_trials")

    def test_the_builder_re_exports_the_level_keys(self):
        for name in self.LEVEL_KEYS:
            with self.subTest(name=name):
                self.assertIs(getattr(bdm, name), getattr(level_keys, name))

    SCHEMATIC = (
        "block_overrides",
        "check_helix_ends",
        "corner_blocks_of",
        "dx_corners",
        "helix_tracks",
        "home_and_posts",
        "labels_by_level",
        "line_role",
        "loop_halves",
        "main_upper_layer",
        "named_tracks",
        "overrides_keys",
        "read_pins",
        "split_edges",
        "split_tracks",
        "lower_level_layer",
        "xover_corners",
    )

    def test_the_builder_re_exports_the_node_allocator(self):
        import device_map_nodes as nodes

        for name in ("CAP", "MAX_OU", "LOWER_LEVEL", "NoBoardRoom", "Nodes"):
            with self.subTest(name=name):
                self.assertIs(getattr(bdm, name), getattr(nodes, name))

    def test_the_builder_re_exports_the_row_stages(self):
        import device_map_level_masts as level_masts
        import device_map_master as master
        import device_map_plant as plant

        for module, names in (
            (plant, ("NOT_WIRED", "NO_DETECTOR", "block_sensor", "occupancy_user", "assign_ports")),
            (level_masts, ("HEAD_NOT_WIRED", "head_name", "virtual_memory")),
            (master, ("WRITER", "block_beans", "check_virtual", "startup_thrown")),
        ):
            for name in names:
                with self.subTest(name=name):
                    self.assertIs(getattr(bdm, name), getattr(module, name))

    def test_the_build_records_are_device_map_records(self):
        import device_map_records as rec

        for name in (
            "Corners",
            "DeviceMapRow",
            "Drawing",
            "LineMast",
            "MapBuild",
            "MapInputs",
            "MapOutput",
            "PlacedMast",
            "Runs",
            "VisibleMast",
        ):
            with self.subTest(name=name):
                self.assertIs(getattr(bdm, name), getattr(rec, name))

    def test_map_inputs_come_from_the_railroad(self):
        rr = SimpleNamespace(
            plan_overrides=SimpleNamespace(data={"edits": []}),
            level_control_points=["cp"],
            lcos_nodes=["node"],
            local_switches=["local"],
        )
        self.assertEqual(bdm.MapInputs.of(rr), bdm.MapInputs({"edits": []}, ["cp"], ["node"], ["local"]))
        self.assertEqual(bdm.MapInputs({}, [], []).local, ())

    def test_build_returns_its_named_parts(self):
        """build() returns MapOutput; a caller unpacks it as (control points, rows, parts) or reads it by name."""
        self.assertEqual(bdm.MapOutput._fields, ("control_points", "rows", "parts"))
        self.assertEqual(bdm.Drawing._fields, ("bands", "joined", "runs", "corners"))

    def test_the_builder_re_exports_the_schematic_helpers(self):
        for name in self.SCHEMATIC:
            with self.subTest(name=name):
                self.assertIs(getattr(bdm, name), getattr(schematic, name))
        self.assertIs(as_built.builder, schematic.builder)

    def test_no_module_loads_the_builder_at_import(self):
        for mod in (
            "device_map_inputs",
            "device_map_as_built",
            "device_map_as_built_masts",
            "device_map_schematic",
            "device_map_nodes",
        ):
            with self.subTest(mod=mod):
                code = f"import sys; import {mod}; sys.exit('build_device_map' in sys.modules)"
                got = subprocess.run([sys.executable, "-c", code], cwd=HERE.parent, capture_output=True, text=True)
                self.assertEqual(got.returncode, 0, got.stderr)

    def test_a_patched_reader_path_reaches_the_builders_readers(self):
        """The readers' default paths are device_map_inputs' (its docstring): patched there, the builder reads it."""
        p = self.file(
            "wiring.csv", WIRING_HEAD + "2,detector,det:block:101A-helix,,,,,,node:helix-upper-b,3,,,planned,\n"
        )
        with unittest.mock.patch.object(inputs, "WIRING", p):
            self.assertEqual(bdm.helix_pins(), {"block:39B-helix": (31, 2)})

    def test_run_as_a_script_the_builder_is_the_running_module(self):
        """python3 build_device_map.py: builder() gets the running module, not a second copy loaded by name."""
        code = (
            "import runpy, sys\n"
            "sys.argv = ['build_device_map.py', '--check']\n"
            "try:\n"
            "    runpy.run_path('build_device_map.py', run_name='__main__')\n"
            "except SystemExit:\n"
            "    pass\n"
            "import device_map_schematic\n"
            "print(device_map_schematic.builder().__name__)\n"
        )
        got = subprocess.run([sys.executable, "-c", code], cwd=HERE.parent, capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout.strip().splitlines()[-1], "__main__")

    def test_the_staging_layer_reads_the_builders_paths_when_called(self):
        """builder() is the builder as it is then: a patched OUT reaches lower_level_part_names, as it did in one
        module."""
        self.assertIs(as_built.builder(), bdm)
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(bdm, "OUT", Path(d) / devices.MASTER_FILE):
            with self.assertRaises(railroad.FactsError):  # no device files there: read from the patched folder
                master.lower_level_part_names()
        with unittest.mock.patch.object(bdm, "OVERRIDES", Path("/nonexistent/plan_overrides.json")):
            self.assertEqual(schematic.block_overrides(), Path("/nonexistent") / "block_overrides.csv")

    def test_read_pins_needs_its_tracks(self):
        """The reader takes the tracks it resolves against; the builder's read_pins gives the solved schematic's."""
        with self.assertRaises(TypeError):
            inputs.read_pins(None)  # pylint: disable=no-value-for-parameter
        p = self.file("wiring.csv", WIRING_HEAD + "2,detector,det:os:123,,,,,,node:north-main-a,1,,,planned,\n")
        self.assertEqual(inputs.read_pins(p, [], set()), {"OS Switch 123": (42, 0)})
        self.assertEqual(bdm.read_pins(p, found=[], split=set()), {"OS Switch 123": (42, 0)})


class TheRun(TempFiles):
    """main()'s steps after the build: what --check reports and what a write prints and returns."""

    def setUp(self):
        self.tmp = self.file("seed.txt", "").parent

    def wanted(self, held=()):
        path = self.tmp / "out.csv"
        return path, bdm.Wanted({path: "new\n"}, Counter({"turnout": 2, "fb": 4}), list(held))

    def run_step(self, step, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = step(*args)
        return status, out.getvalue(), err.getvalue()

    def test_a_write_writes_the_stale_outputs_and_prints_the_counts(self):
        path, want = self.wanted()
        status, out, err = self.run_step(bdm._write, want, [path])
        self.assertEqual((status, path.read_text(encoding="utf-8"), err), (0, "new\n", ""))
        self.assertEqual(out.splitlines(), [f"wrote {path}", "2 turnout, 4 fb"])

    def test_a_write_with_staging_masts_held_writes_and_exits_2(self):
        path, want = self.wanted(held=["Track 9-11 has no plan length"])
        status, out, err = self.run_step(bdm._write, want, [path])
        self.assertEqual((status, path.read_text(encoding="utf-8")), (3, "new\n"))
        self.assertNotIn("turnout", out)
        self.assertIn("rows written, the lower level's masts kept as they were: Track 9-11 has no plan length", err)

    def test_a_check_is_1_on_a_stale_output_or_held_masts(self):
        self.assertEqual(self.run_step(bdm._report_stale, [], []), (0, "", ""))
        status, out, err = self.run_step(bdm._report_stale, [bdm.GENERATED], [])
        self.assertEqual((status, out), (1, ""))
        self.assertIn(bdm.GENERATED.name, err)
        status, _out, err = self.run_step(bdm._report_stale, [], ["no plan length"])
        self.assertEqual(
            (status, err), (1, "build_device_map.py: the lower level's masts not placed again: no plan length\n")
        )

    def wanted_with(self, check: bool) -> tuple[list[tuple], list[str]]:
        drawing = bdm.Drawing([], {}, lambda band: [], {})
        out = bdm.MapOutput({}, [{"layer": "turnout"}], [])
        calls, said = [], []

        def outputs(got_drawing, got_out, warn=None, held=None):
            calls.append((got_drawing, got_out, held))
            if warn:
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    warn("a row moved")
                said.append(err.getvalue())
            return {}

        with (
            unittest.mock.patch.object(bdm, "build", side_effect=lambda d, i: calls.append((d, i)) or out),
            unittest.mock.patch.object(bdm, "master_outputs", side_effect=outputs),
            unittest.mock.patch.object(bdm, "generated_text", return_value="{}\n"),
        ):
            got = bdm.wanted(drawing, "the inputs", check=check)
        self.assertEqual(calls, [(drawing, "the inputs"), (drawing, out, [])])
        self.assertEqual(got.counts, Counter({"turnout": 1}))
        return calls, said

    def test_wanted_gives_build_and_master_outputs_the_one_drawing(self):
        _calls, said = self.wanted_with(check=False)
        self.assertEqual(said, [])

    def test_wanted_under_check_marks_each_warning_check_only(self):
        _calls, said = self.wanted_with(check=True)
        self.assertEqual(said, [bdm.device_changes.CHECK_ONLY + "a row moved\n"])

    def test_a_fact_that_stops_the_build_is_named_and_exits_2(self):
        self.assertEqual(
            self.run_step(bdm._stopped, bdm.MapError("switch 9 is in no control point")),
            (2, "", "build_device_map.py: switch 9 is in no control point\n"),
        )

    def test_a_bad_input_file_exits_2_before_the_drawing_is_solved(self):
        gone = railroad.Sources.under().but(interlockings=self.tmp / "gone.csv")
        with (
            unittest.mock.patch.object(bdm, "sources", return_value=gone),
            unittest.mock.patch.object(bdm, "solve", side_effect=AssertionError("solved")),
        ):
            status, _out, err = self.run_step(bdm.main, ["--check"])
        self.assertEqual(status, 2)
        self.assertIn("gone.csv", err)

    def test_the_control_points_are_the_stations_once_a_main_level_has_one(self):
        cps = {"CP 9": {"switches": ["9"]}}
        station = unittest.mock.Mock(level=1)
        with unittest.mock.patch.object(bdm.railroad, "read_stations", return_value=[station]):
            self.assertIn('"CP 9"', bdm.generated_text(cps))
        self.assertEqual(bdm.generated_text(cps), bdm.GENERATED.read_text(encoding="utf-8"))

    def test_held_wiring_reads_the_given_pins_and_frozen_wires(self):
        held = bdm._held([], bdm.Supplied(pins={}, frozen=[]), [], set(), {})
        self.assertEqual((held.os_pin_level, held.cps, held.devices, held.blocks), ({}, frozenset(), set(), set()))
        self.assertIsInstance(held.nodes, bdm.Nodes)

    def test_a_pin_on_a_node_the_node_list_lacks_stops(self):
        with self.assertRaisesRegex(bdm.MapError, "Track 1-3 is pinned to node 4, which lcos_nodes.csv does not list"):
            bdm._held([], bdm.Supplied(pins={"Track 1-3": (4, 0)}, frozen=[]), [], set(), {})


if __name__ == "__main__":
    unittest.main()
