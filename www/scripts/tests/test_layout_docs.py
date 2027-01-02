"""The layout documentation page follows its template, block_lengths.csv (one row per detector), the device
master's names and DCC addresses and the station names; drawing D2 states the same section count, plans P3 and P4 the
same lengths and the plans the live switch numbers; a rename in the field file renames the track or the switch on the
page, and a rename in the stations file the station (and stops on a drawing's station label until it is edited);
the siding's car count is in 50 ft cars at the plan's scale; the hand-edited drawings carry no SOQ wording."""

import builtins
import csv
import json
import io
import re
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "www/scripts"
hartlib.root.use("www/scripts", "jmri/build/site", "tools/hartlib/src/hartlib/layout/tests")
import build_layout_docs as ld  # noqa: E402
import layout_docs_facts as facts  # noqa: E402
from filled_copy import filled_rows  # noqa: E402

devices = facts.devices


def lower_level_row(layer: str, user_name: str, role: str, **cells: str) -> facts.DeviceRow:
    """A lower level row of the device master, as master_rows holds it."""
    return facts.DeviceRow(level=1, layer=layer, user_name=user_name, role=role, **cells)


class LayoutDocs(unittest.TestCase):
    def test_page_reads_nothing_from_the_soq(self):
        # The SOQ is submitted and frozen; the page is maintained on its own.
        page = ld.view()
        self.assertNotIn("docs/ap/electrical", page)
        opened: list[str] = []
        real_open = builtins.open

        def recording_open(file, *args, **kwargs):
            opened.append(str(file))
            return real_open(file, *args, **kwargs)

        with mock.patch.object(builtins, "open", recording_open), mock.patch.object(io, "open", recording_open):
            ld.view()
        self.assertTrue(opened)
        self.assertFalse([f for f in opened if "ap/electrical" in f or "build_soq" in f], opened)
        for rel in set(re.findall(r"\.\./(assets/behind/layout-docs/[\w./-]+)", page)):
            self.assertTrue((ld.PORTAL / rel).is_file(), rel)


class Labels(unittest.TestCase):
    """layout_docs_labels.csv: its reader and the checks on its numbers."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / ld.LABELS_CSV.name

    def write(self, text: str) -> Path:
        self.path.write_text(text, encoding="utf-8")
        return self.path

    def test_reads_labels_by_number_in_file_order(self):
        got = ld.read_labels(self.write('id,label\nN0105,Passing siding\nN0099,"Main line (west), RS-1"\n'))
        self.assertEqual(list(got.items()), [("N0105", "Passing siding"), ("N0099", "Main line (west), RS-1")])

    def test_a_missing_file_stops_naming_it(self):
        with self.assertRaisesRegex(ld.LayoutDocsError, "cannot read the section labels"):
            ld.read_labels(self.path)

    def test_a_wrong_header_stops(self):
        with self.assertRaisesRegex(ld.LayoutDocsError, "header id,label"):
            ld.read_labels(self.write("block,label\nblock:5C-7B,Passing siding\n"))
        with self.assertRaisesRegex(ld.LayoutDocsError, "header id,label"):
            ld.read_labels(self.write(""))

    def test_an_empty_cell_a_short_row_or_a_repeated_id_stops(self):
        for text, line in (
            ("id,label\nblock:1,\n", "line 2"),
            ("id,label\nblock:1\n", "line 2"),
            ("id,label\na,b\na,c\n", "line 3"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ld.LayoutDocsError, line):
                ld.read_labels(self.write(text))

    def test_an_unknown_number_stops_the_build(self):
        text = ld.LABELS_CSV.read_text(encoding="utf-8") + "N9999,Gone track\n"
        with self.assertRaisesRegex(ld.LayoutDocsError, r"labels N9999, no detected section"):
            ld.page_text(facts.gather(), labels=self.write(text))

    def test_a_section_without_a_label_stops_the_build(self):
        lines = ld.LABELS_CSV.read_text(encoding="utf-8").splitlines(keepends=True)
        dropped = [ln for ln in lines if not ln.startswith(ld.SIDING + ",")]
        self.assertEqual(len(dropped), len(lines) - 1)
        with self.assertRaisesRegex(ld.LayoutDocsError, f"no label for section {ld.SIDING}"):
            ld.page_text(facts.gather(), labels=self.write("".join(dropped)))

    def test_parts_fold_into_their_detector(self):
        def length(bid, sensor, plan, measured=None):
            return facts.block_lengths.Block(2, "1", bid, bid, sensor, plan, "")

        timed = {"os:1": facts.block_lengths.Measured(2, "os:1", 22.6, "loop1 laps", "2026-11-08", "")}
        lengths = [
            length("os:1", "Block 4-2", 9.2, 22.6),
            length("block:1B-3A:1/2", "Block 4-2", 5.0),
            length("os:9", "Block 13-8", 9.2),
            length("block:9A-11C", "Block 13-8", 10.3),
            length("block:109-111", "BS Switch 109", 5.4),
        ]
        master = {
            ("1", "os:1"): lower_level_row("block", "OS Switch 1", "os"),
            ("1", "block:1B-3A:1/2"): lower_level_row("block", "Track 1-3 at 1", "part", part_of="OS Switch 1"),
            ("1", "os:9"): lower_level_row("block", "OS Switch 9", "os"),
            ("1", "block:9A-11C"): lower_level_row("block", "Track 9-11", "part", part_of="OS Switch 9"),
        }
        got = facts.detected_sections({r.id: r for r in lengths}, master, {"OS Switch 1": timed["os:1"]})
        self.assertEqual(
            [(s["id"], s["name"], s["inches"], s["estimate"]) for s in got],
            [("os:1", "OS Switch 1", 22.6, False), ("os:9", "OS Switch 9", 19.5, True)],
        )
        master[("1", "block:9A-11C")] = replace(master[("1", "block:9A-11C")], part_of="OS Switch 1")  # wrong block
        with self.assertRaises(facts.PageError):
            facts.detected_sections({r.id: r for r in lengths}, master, {"OS Switch 1": timed["os:1"]})

    def test_plans_label_the_live_switches(self):
        values = facts.gather()
        ld.check_switch_labels(values)
        values["switches"]["switch:5"]["number"] = "6"
        with self.assertRaises(ld.LayoutDocsError):
            ld.check_switch_labels(values)
        values["switches"]["switch:5"]["number"] = ""
        with self.assertRaisesRegex(ld.LayoutDocsError, "not Switch <n>"):
            ld.check_switch_labels(values)

    def test_only_switch_labels_count(self):
        svg = (
            '<text x="1" font-weight="bold" fill="#5f6e7a">5</text><text class="lb">Sw 3</text>'
            '<text font-size="9">100</text><text font-weight="bold" fill="#5f6e7a">WEST</text>'
        )
        self.assertEqual(ld.drawn_switches(svg), ["3", "5"])  # a plain number (a dimension) is no label

    def test_the_dcc_address_is_the_turnouts(self):
        # "DCC Switch N" follows switch number N, not DCC address N: the page states both, from the turnout's row
        row = facts.master_rows()[(facts.LEVEL, "switch:3")]
        self.assertIn(f"{row.user_name} (DCC address {row.dcc}) set normal", ld.view())

    def test_the_station_at_a_switch_is_the_smallest_holding_it(self):
        st = facts.railroad.Station
        places = [
            st(2, 1, "Brick", ("1", "3"), "", "BK"),
            st(3, 1, "West Yard", ("3",), "", "BK"),
            st(4, 2, "Upper", ("3",), "", "UP"),
        ]
        self.assertEqual(facts.station_at(places, "switch:3"), "West Yard")
        self.assertEqual(facts.station_at(places, "switch:1"), "Brick")
        self.assertEqual(facts.station_at(places, "switch:5"), "")
        self.assertEqual(facts.station_at(places + [st(5, 1, "Other", ("3",), "", "OT")], "switch:3"), "")
        values = facts.gather()
        values["switches"]["switch:5"]["station"] = ""
        with self.assertRaisesRegex(ld.LayoutDocsError, "no one station"):
            ld.page_text(values)

    def test_the_siding_counts_50_ft_cars_at_the_plans_scale(self):
        self.assertAlmostEqual(ld.car_inches(87.1), 55 * 12 / 87.1)
        self.assertAlmostEqual(ld.car_inches(87.1) - 7.58, 0, places=2)  # 6.9 in of body plus the couplers
        values = facts.gather()
        siding = next(s for s in values["sections"] if s["number"] == ld.SIDING)
        cars = str(round(float(f"{siding['inches']:.0f}") / ld.car_inches(values["scale_ratio"])))
        self.assertEqual(ld.facts(values)["SIDING_CARS"], cars)
        self.assertIn(f"about {cars} cars of 50 ft", ld.view())

    def test_a_missing_scale_stops_by_name(self):
        with mock.patch.object(facts.layer_files, "merged_section", return_value={}):
            with self.assertRaisesRegex(facts.PageError, "lower level scale_ratio") as cm:
                facts.gather()
        self.assertIsInstance(cm.exception.__cause__, KeyError)

    def test_a_detector_needs_one_section(self):
        def length(bid, sensor):
            return facts.block_lengths.Block(2, "1", bid, bid, sensor, 5.0, "")

        lengths = {b.id: b for b in (length("block:1A-3A", "Block 4-2"), length("block:3A-5A", "Block 4-2"))}
        master = {
            ("1", "block:1A-3A"): lower_level_row("block", "Track 1-3", "track"),
            ("1", "block:3A-5A"): lower_level_row("block", "Track 3-5", "track"),
        }
        with self.assertRaisesRegex(facts.PageError, "Block 4-2 has two sections, Track 1-3 and Track 3-5"):
            facts.detected_sections(lengths, master, {})
        master = {k: replace(r, role="part", part_of="OS Switch 1") for k, r in master.items()}
        with self.assertRaisesRegex(facts.PageError, "Block 4-2 has only parts"):
            facts.detected_sections(lengths, master, {})
        with self.assertRaisesRegex(facts.PageError, "block:1A-3A is no level 1 device"):
            facts.detected_sections(lengths, {}, {})

    def test_station_names_in_drawings_are_labels(self):
        values = facts.gather()
        ld.check_station_labels(values)  # the drawings today
        with tempfile.TemporaryDirectory() as tmp:
            svg = Path(tmp) / "P9.svg"
            svg.write_text('<svg><text x="1">Plane</text></svg>')
            with self.assertRaises(ld.LayoutDocsError):  # a typed name, untagged
                ld.check_station_labels(values, [svg])
            svg.write_text('<svg><text x="1" data-station="switch:5">Plane</text><text>siding</text></svg>')
            ld.check_station_labels(values, [svg])
            svg.write_text('<svg><text data-station="switch:5">Barn</text></svg>')
            with self.assertRaises(ld.LayoutDocsError):  # the wrong station for the switch
                ld.check_station_labels(values, [svg])
            svg.write_text('<svg><text data-station="switch:5"><tspan x="1">Plane</tspan></text></svg>')
            ld.check_station_labels(values, [svg])  # Inkscape puts the text in a tspan
            svg.write_text('<svg><text data-station="switch:5"><tspan x="1">Barn</tspan></text></svg>')
            with self.assertRaises(ld.LayoutDocsError):
                ld.check_station_labels(values, [svg])
            for typed in (
                "<text>PLANE</text>",
                "<text><tspan>Plane</tspan><tspan>West</tspan></text>",
                '<text data-station="switch:5">Plane</text><text>plane</text>',
            ):
                svg.write_text(f"<svg>{typed}</svg>")
                with self.assertRaises(ld.LayoutDocsError, msg=typed):  # untagged, in any case
                    ld.check_station_labels(values, [svg])
            values["stations"].append("Yard")
            svg.write_text("<svg><text>Yard lead</text><desc>The yard of five tracks</desc></svg>")
            ld.check_station_labels(values, [svg])  # a word in a longer label is no name

    def test_d2_must_state_the_live_count(self):
        count = len(facts.detected_sections())
        ld.check_d2(count)
        with self.assertRaises(ld.LayoutDocsError):
            ld.check_d2(count + 1)

    def test_plans_must_state_the_live_lengths(self):
        fact = ld.facts(facts.gather())
        ld.check_plans(fact)
        with self.assertRaises(ld.LayoutDocsError):
            ld.check_plans({**fact, "SIDING_IN": str(int(fact["SIDING_IN"]) + 1)})

    def facts_of(self, os_ids, estimate=False):
        return ld.facts(self.values_of(os_ids, facts.gather()["switches"], estimate))

    def values_of(self, os_ids, switches, estimate=False):
        rows = [{"id": "", "number": n, "inches": 100.0, "estimate": estimate} for n in (ld.RS1, ld.SIDING, *ld.YARD)]
        rows += [{"id": i, "number": i, "inches": 9.0, "estimate": True} for i in os_ids]
        return {"sections": rows, "switches": switches, "scale_ratio": 87.1}

    def test_crossovers_are_in_switch_number_order(self):
        switches = {f"switch:{n}": {"name": f"Switch {u}", "number": str(u)} for n, u in ((7, 107), (23, 9), (35, 35))}
        values = self.values_of(("os:7:A-5B", "os:23:A-1A", "os:35:A-33A"), switches)
        self.assertEqual(ld.facts(values)["CROSSOVERS"], "crossovers at Switches 9, 35 and 107")

    def test_crossovers_come_from_the_os_halves(self):
        self.assertEqual(
            self.facts_of(("os:35:A-33A", "os:7:A-5B", "os:23:A-1A", "os:23:A-31B", "os:3"))["CROSSOVERS"],
            "crossovers at Switches 7, 23 and 35",
        )
        self.assertEqual(self.facts_of(("os:7:A-5B", "os:7:A-13C"))["CROSSOVERS"], "a crossover at Switch 7")

    def test_an_estimated_length_is_said_as_about(self):
        self.assertEqual(self.facts_of(("os:7:A-5B",))["YARD_IN"], "100 to 100")
        self.assertEqual(self.facts_of(("os:7:A-5B",), estimate=True)["YARD_IN"], "about 100 to 100")


class RenameReachesThePage(unittest.TestCase):
    """A copy of the device master whose field file renames a lower level track and an OS block, as the owner would;
    nothing else changes (block_lengths.csv keeps its labels, as before the length-labels step runs)."""

    RENAMES = {
        ("1", "block:17C-29C"): "Track Renamed Yard Two",
        ("1", "os:19"): "OS Renamed Nineteen",
        ("1", "switch:5"): "Switch 105",
    }

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        here = devices.Files.here()
        for src in (here.master, here.dictionary, here.field):
            shutil.copy(src, Path(cls.tmp.name) / src.name)
        cls.files = devices.Files.under(Path(cls.tmp.name))
        rows = filled_rows(cls.files.field)
        hit = 0
        for r in rows:
            if (r["level"], r["id"]) in cls.RENAMES:
                r["user_name"] = cls.RENAMES[(r["level"], r["id"])]
                hit += 1
        assert hit == len(cls.RENAMES), hit
        cls.files.field.write_text(devices.master_text(rows), encoding="utf-8")
        try:  # the plans unedited: the renamed switch stops
            ld.page_text(facts.gather(cls.files))
            cls.stopped = ""
        except ld.LayoutDocsError as exc:
            cls.stopped = str(exc)
        cls.plans = []  # the plans with Switch 5 relabelled, as the owner would
        for svg in ld.PLANS:
            copy = Path(cls.tmp.name) / svg.name
            copy.write_text(re.sub(r"(<text\b[^>]*>)(Sw )?5<", r"\g<1>\g<2>105<", svg.read_text()))
            cls.plans.append(copy)
        cls.page = ld.page_text(facts.gather(cls.files), plans=cls.plans)
        cls.live = json.loads(ld.view())["reader"]  # the same build on the real device master
        master = facts.master_rows()
        cls.old = {k: facts.bare(master[k].user_name) for k in cls.RENAMES}
        cls.new = {k: facts.bare(v) for k, v in cls.RENAMES.items()}
        now = facts.permanent_numbers.read()
        cls.yard = [cls.new.get(("1", now[n].id)) or facts.bare(master[("1", now[n].id)].user_name) for n in ld.YARD]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_renamed_track_is_on_the_page(self):
        track = ("1", "block:17C-29C")
        self.assertIn(f"<td>Yard track</td><td>{self.new[track]}</td>", self.page)  # the section list
        self.assertIn("South Yard " + ", ".join(self.yard), self.page)  # the overview's label table
        self.assertNotIn(f"<td>Yard track</td><td>{self.old[track]}</td>", self.page)

    def test_the_renamed_os_block_keeps_its_parts(self):
        os19 = ("1", "os:19")
        self.assertIn(f"<td>Turnout 19</td><td>{self.new[os19]}</td>", self.page)
        self.assertNotIn(f"<td>{self.old[os19]}</td>", self.page)

    def test_the_renamed_switch_is_on_the_page(self):
        self.assertIn("The siding beside the main line, Switch 105 to Switch 7", self.page)  # the label table
        self.assertIn("<td>Turnout 105</td>", self.page)  # the section list
        self.assertNotIn("Switch 5 ", self.page)

    def test_unedited_plans_stop_the_build(self):
        self.assertIn("labels switches", self.stopped)

    def test_nothing_else_changes(self):
        page = self.page.replace("Turnout 105", "Turnout 5")
        for key, name in self.new.items():
            page = page.replace(name, self.old[key])
        self.assertEqual(page, self.live)


class StationRenameReachesThePage(unittest.TestCase):
    """A copy of the stations file with two stations renamed, as the owner would; nothing else changes."""

    RENAMES = {"Plane": "Renamed Plane", "South Yard": "Renamed South Yard"}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        src = facts.railroad.Sources.under().stations
        copy = Path(cls.tmp.name) / src.name
        with src.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fields, rows = reader.fieldnames, list(reader)
        assert {r["station"] for r in rows} >= set(cls.RENAMES)
        for r in rows:
            r["station"] = cls.RENAMES.get(r["station"], r["station"])
        with copy.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fields)
            w.writeheader()
            w.writerows(rows)
        cls.copy = copy
        cls.page = ld.page_text(facts.gather(stations=copy))
        cls.live = json.loads(ld.view())["reader"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_renamed_stations_are_on_the_page(self):
        self.assertRegex(self.page, r"<td>[^<]*, at Renamed Plane</td>")  # the passing siding
        self.assertIn("<td>Renamed South Yard ", self.page)  # the yard tracks

    def test_a_renamed_station_stops_on_a_drawing_label(self):
        # a drawing labelling the station at Switch 5 holds the old name: the build stops until it is edited
        renamed = facts.gather(stations=self.copy)
        with tempfile.TemporaryDirectory() as tmp:
            label = '<text x="1" data-station="switch:5">{}</text>'
            plans = []
            for svg in ld.PLANS:
                copy = Path(tmp) / svg.name
                copy.write_text(svg.read_text().replace("</svg>", label.format("Plane") + "</svg>"))
                plans.append(copy)
            ld.page_text(facts.gather(), drawings=plans)  # the live names: it builds
            with self.assertRaisesRegex(ld.LayoutDocsError, "Renamed Plane"):
                ld.page_text(renamed, drawings=plans)
            plans[0].write_text(plans[0].read_text().replace(label.format("Plane"), label.format("Renamed Plane")))
            with self.assertRaisesRegex(ld.LayoutDocsError, "Renamed Plane"):  # one drawing still has the old name
                ld.page_text(renamed, drawings=plans)
            for p in plans:
                p.write_text(p.read_text().replace(label.format("Plane"), label.format("Renamed Plane")))
            self.assertEqual(ld.page_text(renamed, drawings=plans), self.page)

    def test_nothing_else_changes(self):
        page = self.page
        for old, new in self.RENAMES.items():
            page = page.replace(new, old)
        self.assertEqual(page, self.live)


class MainExitTest(unittest.TestCase):
    def test_main_exits_with_the_error(self) -> None:
        with (
            mock.patch.object(ld, "view", side_effect=ld.LayoutDocsError("build_layout_docs: stop")),
            mock.patch.object(sys, "argv", ["build_layout_docs.py"]),
            self.assertRaises(SystemExit) as cm,
        ):
            ld.main()
        self.assertEqual(cm.exception.code, "build_layout_docs: stop")


if __name__ == "__main__":
    unittest.main()
