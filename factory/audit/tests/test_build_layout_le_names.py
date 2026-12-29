"""build_layout_le: page preferences, facts readers, device names, pieces: wiki/pipelines/schematic-panels.md"""

from __future__ import annotations

import copy
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import device_ids  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import railroad as T_railroad  # noqa: E402  the device map's columns
from le_build_fixtures import B, LEVEL_SENSORS  # noqa: E402


class PagePreferences(unittest.TestCase):
    """The window and the lower level's rows are the page's preferences (le_window, le_row): without them, or with a
    bad one, the build stops naming it, before drawing."""

    def test_a_missing_or_bad_window_or_row_stops(self) -> None:
        page = dict(B.schematic()[1])
        for prefs, why in (
            ({"le_row": None}, "hold no le_row"),
            ({"le_window": None}, "hold no le_window"),
            ({"le_window": [1900]}, "le_window must be"),
            ({"le_row": 0}, "le_row must be"),
        ):
            bad = {k: v for k, v in dict(page, **prefs).items() if v is not None}
            with self.subTest(prefs=prefs), self.assertRaisesRegex(B.BuildError, why):
                B.build(as_live=True, page=bad)


class FactsReaders(unittest.TestCase):
    """The build reads switches.csv and the main and upper device map through hartlib.layout.railroad (le_common): the same
    facts, and a file it cannot read stops the build with a BuildError naming the file and row, not a traceback."""

    def setUp(self) -> None:
        self.lc = sys.modules["le_common"]
        self.lc.lower_level_switches.cache_clear()
        self.addCleanup(self.lc.lower_level_switches.cache_clear)

    def test_staging_switches_are_hartlibs(self) -> None:
        from hartlib.layout import railroad

        self.assertEqual(B.lower_level_switches(), railroad.Railroad(upto="inputs").switches)
        self.assertIs(B.lower_level_switches(), B.lower_level_switches())  # read once per run

    def test_a_bad_switches_file_stops_with_a_build_error(self) -> None:
        rr = self.lc.railroad
        real = rr.Railroad
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "switches.csv"
            text = (paths.LAYOUT_DATA / "switches.csv").read_text(encoding="utf-8")
            row = next(ln for ln in text.splitlines(True) if ln.startswith("2,125,"))
            bad.write_text(text.replace(row, row * 2), encoding="utf-8")  # the switch twice

            def patched(sources=None, upto=rr.LAYERS[-1]):
                return real((sources or rr.Sources.under()).but(switches=bad), upto=upto)

            with (
                mock.patch.object(rr, "Railroad", patched),
                self.assertRaisesRegex(
                    B.BuildError, r"^lower level switches: switches.csv lines \d+ and \d+: both are"
                ),
            ):
                self.lc.switch_idents()

    def test_a_bad_device_map_stops_with_a_build_error(self) -> None:
        from hartlib.layout import devices

        with tempfile.TemporaryDirectory() as tmp:
            rows = [r.cells() for r in devices.load(B.DEVICE_MAP)]
            block = next(r for r in rows if r["level"] == "2" and r["layer"] == "block")
            bad = devices.write_one_file(rows + [block], Path(tmp) / devices.ONE_FILE)  # a block row twice
            for read in (B.device_names,):
                with (
                    self.subTest(read=read.__name__),
                    self.assertRaisesRegex(B.BuildError, r"^the device map: devices.csv: .*the same level, layer"),
                ):
                    read(bad)


class DeviceNames(unittest.TestCase):
    """The main and upper rows' trial_name of devices.csv maps each drawn placeholder to a device-map name; anything
    else stops."""

    HEAD = ",".join(T_railroad.DEVICE_COLUMNS) + "\n"  # the fact columns (DEVICE_FACTS) left empty in each row

    LAYER_ROLES = {"turnout": "turnout", "fb": "fb", "block": "track"}

    def read(self, rows: str, roles: dict | None = None, reader=None) -> dict:
        """device_names of a master made of these device-map rows (old form, the fact columns left out), each with the
        role its writer gives it: `roles` ({user name: role}), else its layer's in LAYER_ROLES; `reader` (default
        device_names) reads the master's path."""
        import csv
        import io
        from hartlib.layout import devices

        text = self.HEAD + rows.replace("\n", "," * len(T_railroad.DEVICE_FACTS) + "\n")
        old = list(csv.DictReader(io.StringIO(text)))

        # each with an id, which check_rows wants on every row with a level: a turnout's names its switch
        # (switch:<n>, dcc:<n>: check_rows holds it to that), any other row's is a test id
        def ident(r):
            if r["layer"] != "turnout":
                return f"test:{r['layer']}:{r['user_name']}"
            n = r["user_name"].split()[-1]
            return device_ids.dcc_id(n) if r["user_name"].startswith("DCC ") else device_ids.switch_id(n)

        mine = [
            devices.master_row(
                dict(r, role=(roles or {}).get(r["user_name"]) or self.LAYER_ROLES[r["layer"]], id=ident(r)),
                "build_device_map.py",
            )
            for r in old
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / devices.ONE_FILE
            path.write_text(
                devices.master_text(devices.replace_rows([], "build_device_map.py", mine)), encoding="utf-8"
            )
            return (reader or B.device_names)(path)

    def test_block_roles_are_the_given_maps_main_and_upper_blocks(self) -> None:
        """named_bands' roles come from the map the names were made from: block_roles(path) reads that file's main
        and upper block rows (not the committed master's), with the role each row gives."""
        got = self.read(
            "2,,block,Track 1-2,,,,,,Track 1A-2B,\n2,,block,OS Switch 1,,,,,,Switch 1,\n1,,block,Track Barn,,,,,,,\n",
            roles={"OS Switch 1": "os"},
            reader=sys.modules["le_names"].block_roles,
        )
        self.assertEqual(got, {"Track 1-2": "track", "OS Switch 1": "os"})  # the lower level's Track Barn left out
        self.assertNotIn("Track 101-103", got)

    def test_an_owners_name_is_free_of_the_generated_form(self) -> None:
        """Naming-layers step 13: a main turnout the owner names "Switch Coal" in the field file reaches the drawing
        by its id; the name form holds only generated names, as hartlib.layout.railroad.check_virtual_names does."""
        import csv
        import shutil
        from hartlib.layout import devices

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            here = devices.Files.here()
            for src in (here.master, here.dictionary, here.field):
                shutil.copy(src, data / src.name)
            field = devices.field_path(data)
            rows = list(csv.DictReader(io.StringIO(field.read_text(encoding="utf-8"))))
            row = dict.fromkeys(rows[0], "")
            row.update(level="2", layer="turnout", id="switch:101", user_name="Switch Coal")
            at = next((i for i, r in enumerate(rows) if r["level"] == "2"), len(rows))
            field.write_text(devices.master_text([*rows[:at], row, *rows[at:]]), encoding="utf-8")
            got = B.device_names(devices.master_path(data))
        self.assertEqual(got["Switch 101"], "Switch Coal")

    def test_the_committed_map(self) -> None:
        got = B.device_names()
        self.assertEqual(got["Switch 101"], "Switch 101")
        self.assertEqual(got["Track 125B-helix"], "Track Helix Inner")  # one block with the lower level's track
        self.assertEqual(got["Track 113A-117C"], "Track 113-117")  # a part: a block of its own (step 5 part 2)
        self.assertEqual(len(got), 23 + LEVEL_SENSORS + 10)  # the turnouts, the block rows and the parts

    def test_rows_read_and_bad_rows_stop(self) -> None:
        got = self.read(
            "2,,turnout,DCC Switch 101,MTT120,,34,120,,,\n"
            '2,,turnout,Switch 101,M2T1,,34,120,,"Switch 101A, Switch 101B",\n'
            "2,,fb,FB Switch 101 N,M2S1,,34,,,,\n"
            "2,,block,Track 1-2,,,,,,Track 1A-2B,\n",
            roles={"DCC Switch 101": "lcc_alias"},
        )
        self.assertEqual(got, {"Switch 101A": "Switch 101", "Switch 101B": "Switch 101", "Track 1A-2B": "Track 1-2"})
        for rows, why in (
            ("2,,block,Track 1-2,,,,,,,\n", "has no trial_name"),
            (
                "2,,block,Track 1-2,,,,,,Track 1A-2B,\n2,,block,Track 3-4,,,,,,Track 1A-2B,\n",
                r"trial_name Track 1A-2B is given to Track 1-2 \(level 2, block\) and Track 3-4",
            ),
            ("2,,turnout,Turnout 5,,,,,,Switch 5,\n", "is not named"),
            ("2,,block,Siding,,,,,,Track 1A-2B,\n", "is not named"),
            ("2,,fb,FB 1,,,,,,,\n", "no turnout or block rows"),
        ):
            with self.subTest(why=why), self.assertRaisesRegex(B.BuildError, why):
                self.read(rows)
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(B.BuildError, "cannot read"):
            B.device_names(Path(tmp) / "none.csv")

    def test_an_unpaired_connector_stops_the_placeholders(self) -> None:
        """A track's placeholder is its switch-and-leg key, so a run to a connector the plugin's partners do not pair
        (nothing beyond it to key it by) stops the build, where it once took an empty label."""
        _sheet, le_mod, _core = B.plugin()
        bands = B.schematic()[0]
        unpaired = mock.Mock(wraps=le_mod)
        unpaired.partners = lambda _bands: {}
        unpaired.SchematicError = le_mod.SchematicError
        with self.assertRaisesRegex(B.BuildError, "Main level: connector .* is joined to no other band"):
            B.placeholder_names(bands, unpaired)

    def test_a_placeholder_with_no_name_or_a_name_with_no_placeholder_stops(self) -> None:
        _sheet, le_mod, _core = B.plugin()
        bands = B.schematic()[0]
        device = B.device_names()
        with self.assertRaisesRegex(B.BuildError, "names nowhere: \\['Track 101C-103C'\\]"):
            B.level_names(bands, le_mod, {k: v for k, v in device.items() if k != "Track 101C-103C"})
        with self.assertRaisesRegex(B.BuildError, "does not have: \\['Track 998A-999B'\\]"):
            B.level_names(bands, le_mod, dict(device, **{"Track 998A-999B": "Track 9-9"}))
        names, lengths = B.placeholder_names(bands, le_mod)  # a length with no device-map row: named, no KeyError
        with (
            mock.patch.object(
                sys.modules["le_names"],
                "placeholder_names",
                return_value=(names, dict(lengths, **{"Track 777A-778B": 1.0})),
            ),
            self.assertRaisesRegex(B.BuildError, "names nowhere: \\['Track 777A-778B'\\]"),
        ):
            B.level_names(bands, le_mod, device)

    def test_hidden_names_keeps_a_label_off_its_own_band_only(self) -> None:
        # a level's le_band_labels hidden_names marks that track so the plugin draws no Layout Editor name for it
        # (the main level's preferences hide none: set here in a copy)
        _sheet, le_mod, _core = B.plugin()
        bands, page = copy.deepcopy(B.schematic())
        names, _lengths = B.level_names(bands, le_mod)
        for prefs in [page] + [o for t, _b, o in bands if B.band_key(t) in ("Main", "Coke")]:
            prefs["le_band_labels"]["Main"]["hidden_names"] = ["101-103"]
        drawn = B.named_bands(bands, names)

        def hidden(marked) -> dict:
            return {
                B.band_key(t): sorted(s["name"] for s in b["strands"].values() if s.get(le_mod.le_labels.HIDDEN))
                for t, b, _o in marked
            }

        self.assertEqual(
            hidden(le_mod.le_labels.hide_names(drawn, page)), {"Lower": [], "Main": ["101-103"], "Coke": []}
        )

    def test_named_bands_join_a_crossovers_halves_and_name_one_track_per_block(self) -> None:
        _sheet, le_mod, _core = B.plugin()
        bands = B.schematic()[0]
        names, _lengths = B.level_names(bands, le_mod)
        B.shared_turnouts(names, B.base_keys(bands))
        self.assertEqual((names["Main"]["shared_turnouts"], names["Coke"]["shared_turnouts"]), ([], []))
        self.assertNotIn("normal", names["Main"])  # the plugin closes each half on its through leg
        drawn = B.named_bands(bands, names)
        self.assertIs(drawn[0][1], bands[0][1])  # the lower level as it is
        main = drawn[1][1]
        self.assertIn("101", {d.get("label") for d in main["nodes"].values()})
        for (_t, _b, o), (_t2, _b2, given) in zip(drawn, bands):
            self.assertIs(o, given)  # the preferences reach the plugin as they are
        named = [s["name"] for s in main["strands"].values() if s["name"]]
        self.assertEqual(len(named), len(set(named)))  # one track per block
        self.assertIn("Helix Outer", named)  # the helix track keeps its plan name
        # a part (a link inside an OS block, step 5 part 2) keeps its track name as a label, so no track moves
        self.assertLessEqual({"103-105", "113-117", "117-119"}, set(named))
        # the main level has no crossover: 101 and 103, joined C to C, labelled in a copy as one crossover's halves
        halved = copy.deepcopy(bands)
        nodes = halved[1][1]["nodes"]
        halves = {d["label"]: k for k, d in nodes.items() if d.get("label") in ("101", "103")}
        nodes[halves["101"]]["label"], nodes[halves["103"]]["label"] = "101A", "101B"
        one = copy.deepcopy(names)
        one["Main"]["turnouts"][halves["103"]] = "Switch 101"
        joined = B.named_bands(halved, one)[1][1]["nodes"]
        self.assertEqual({joined[k]["label"] for k in halves.values()}, {"101"})
        with self.assertRaisesRegex(B.BuildError, "joined as a crossover but the device map gives them two"):
            B.named_bands(halved, names)
        # a crossover with a half on each band is one turnout both bands share
        split = copy.deepcopy(names)
        split["Coke"]["turnouts"][next(iter(split["Coke"]["turnouts"]))] = "Switch 101"
        B.shared_turnouts(split, B.base_keys(bands))
        self.assertEqual(
            (split["Main"]["shared_turnouts"], split["Coke"]["shared_turnouts"]), (["Switch 101"], ["Switch 101"])
        )


class Pieces(unittest.TestCase):
    def test_runs_join_tracks_through_a_turnback(self) -> None:
        band = {
            "nodes": {"S": {"kind": "switch"}, "T": {"kind": "switch"}, "turn": {"kind": "turnL"}},
            "strands": {"a": {"src": ("turn", 0), "dst": ("S", "A")}, "b": {"src": ("turn", 1), "dst": ("T", "C")}},
        }
        ((start, chain, end),) = B.runs(band)
        self.assertEqual({start[0], end[0]}, {"S", "T"})
        self.assertEqual([sid for sid, _ in chain], ["a", "b"] if start[0] == "S" else ["b", "a"])
        self.assertEqual(dict(chain), {"a": start[0] == "S", "b": start[0] != "S"})


if __name__ == "__main__":
    unittest.main()
