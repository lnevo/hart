"""publish_draft.py: what counts as a drawing change, and the date and revision it sets."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")

hartlib.root.use("factory/audit/tests")
import publish_draft_case  # noqa: E402
from publish_draft_case import PD, ROOT, TODAY, page_prefs, sheet  # noqa: E402
from hartlib.layout import track_names  # noqa: E402

setUpModule = publish_draft_case.setUpModule


class PageSheet(unittest.TestCase):
    def test_the_last_input_sets_the_page_that_map_revision_names(self) -> None:
        from hartops import map_revision

        self.assertEqual(map_revision.PAGE_SHEET, PD.INPUTS[-1][1])


class DrawingChange(unittest.TestCase):
    def test_title_block_is_not_a_drawing_change(self) -> None:
        self.assertEqual(PD.drawing_only(sheet(rev=1)), PD.drawing_only(sheet(rev=2, col_w=140)))

    def test_track_is(self) -> None:
        self.assertNotEqual(PD.drawing_only(sheet()), PD.drawing_only(sheet(track="M1,0")))

    def test_no_draft_mark(self) -> None:
        # the mark came off when the owner approved the helix-join release (2026-11-17)
        self.assertFalse(hasattr(PD, "mark") or hasattr(PD, "DRAFT"))
        for f in [ROOT / "docs/ops/schematic-system-draft.svg", *sorted((ROOT / "docs/ops/stations").glob("*.svg"))]:
            with self.subTest(sheet=f.name):
                self.assertNotIn(">DRAFT<", f.read_text())


class Fields(unittest.TestCase):
    def test_counts_from_main(self) -> None:
        self.assertEqual(PD.next_fields({"revision": 1}, TODAY), ("2026-12-01", 2))
        self.assertEqual(PD.next_fields({"revision": "3"}, TODAY), ("2026-12-01", 4))
        self.assertEqual(PD.next_fields({}, TODAY), ("2026-12-01", 1))
        self.assertEqual(PD.next_fields(None, TODAY), ("2026-12-01", 1))

    def test_lettered_revision_is_left_alone(self) -> None:
        for rev in ("A", "2b", True):
            self.assertIsNone(PD.next_fields({"revision": rev}, TODAY))

    def test_set_fields_keeps_the_rest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = page_prefs(Path(tmp), {"title": ["x"], "date": "2026-11-14", "revision": 1})
            PD.set_fields(p, "2026-12-01", 2)
            self.assertEqual(
                json.loads(p.path.read_text()),
                {
                    "_sections": True,
                    "staging": {"s": 1},
                    "main_upper": {"title": ["x"], "date": "2026-12-01", "revision": 2},
                },
            )

    def test_the_page_is_main_uppers_section(self) -> None:
        self.assertEqual(
            (PD.page_prefs().path, PD.page_prefs().sheet), (PD.DATA / "preferences.json", PD.INPUTS[-1][1])
        )
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sheet.preferences.json").write_text("{}")
            with mock.patch.object(PD, "DATA", Path(tmp)), self.assertRaisesRegex(ValueError, "move its keys there"):
                PD.page_prefs()

    def test_publishing_stops_when_main_has_no_preferences_file(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(PD, "REPO", Path(tmp)),
            mock.patch.object(PD, "on_main", return_value=None),
            self.assertRaisesRegex(PD.PublishError, "is not on main, so the revision cannot be counted"),
        ):
            PD.prefs_on_main(page_prefs(Path(tmp), {"revision": 1}))

    def test_publishing_stops_with_one_line_when_main_has_no_page_section(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(PD, "REPO", Path(tmp)),
            mock.patch.object(PD, "on_main", return_value='{"_sections": true, "staging": {}}'),
            self.assertRaisesRegex(PD.PublishError, "no section 'main_upper'.*nothing written"),
        ):
            PD.prefs_on_main(page_prefs(Path(tmp), {"revision": 1}))


class Preview(unittest.TestCase):
    def test_writes_only_into_the_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            prefs = PD.page_prefs().path.read_text()
            target = (PD.OUT / "schematic-system-draft.svg").read_text()
            printed = []
            real_pdf, PD.pdf = PD.pdf, lambda svg, out: printed.append(out)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(PD.preview(sheet(), Path(tmp) / "out"), 0)
            finally:
                PD.pdf = real_pdf
            self.assertEqual((Path(tmp) / "out/schematic-system-draft.svg").read_text(), sheet())
            self.assertEqual(printed, [Path(tmp) / "out/schematic-system-draft.pdf"])
            self.assertEqual(PD.page_prefs().path.read_text(), prefs)
            self.assertEqual((PD.OUT / "schematic-system-draft.svg").read_text(), target)

    def test_graphs_are_in_the_repo(self) -> None:
        for graph, _ in PD.INPUTS:
            self.assertTrue((PD.GRAPHS / graph).is_file(), graph)
        self.assertTrue(PD.GRAPHS.is_relative_to(PD.REPO))


class Calls(unittest.TestCase):
    def test_an_unknown_option_publishes_nothing(self) -> None:
        for argv in (["--help"], ["--chek"], ["--check", "--preview", "/tmp/x"]):
            with (
                self.subTest(argv=argv),
                mock.patch.object(PD, "draw", side_effect=AssertionError("drew")),
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                self.assertEqual(PD.main(argv), 2)
            self.assertIn("--check | --preview DIR", out.getvalue())

    def test_a_current_drawing_prints_no_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target, pdf_file = Path(tmp) / "schematic-system-draft.svg", Path(tmp) / "schematic-system-draft.pdf"
            target.write_text("<svg>same</svg>\n")
            pdf_file.write_bytes(b"%PDF old")
            with (
                mock.patch.object(PD, "OUT", Path(tmp)),
                mock.patch.object(PD, "REPO", Path(tmp)),
                mock.patch.object(PD, "on_main", return_value=None),
                mock.patch.object(PD, "pdf", side_effect=AssertionError("printed")),
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                PD.publish("<svg>same</svg>\n", target, None, "{}")
            self.assertIn("left as they are", out.getvalue())
            self.assertEqual(pdf_file.read_bytes(), b"%PDF old")
            pdf_file.unlink()  # no PDF yet: printed although the SVG is current
            printed = []
            with (
                mock.patch.object(PD, "OUT", Path(tmp)),
                mock.patch.object(PD, "on_main", return_value=None),
                mock.patch.object(PD, "pdf", lambda svg, out: (printed.append(out), out.write_bytes(b"%PDF"))),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                PD.publish("<svg>same</svg>\n", target, None, "{}")
            self.assertEqual(len(printed), 1)
            self.assertEqual(pdf_file.read_bytes(), b"%PDF")


class SignalsCheck(unittest.TestCase):
    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location("build_signals", ROOT / "jmri/build/schematic/build_signals.py")
        self.bs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bs)
        self.env = {k: os.environ.pop(k) for k in ("SCHEMATIC_PLUGIN", "SCHEMATIC_REQUIRED") if k in os.environ}

    def tearDown(self) -> None:
        os.environ.update(self.env)

    def without_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            real, self.bs.pd.REPO = self.bs.pd.REPO, Path(tmp)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    return self.bs.main(["--check"])
            finally:
                self.bs.pd.REPO = real

    def test_a_loop_mast_names_the_leg_of_its_half(self) -> None:
        """The 107 Loop's halves: Loop 1 leaves from leg B, Loop 2 from leg C (mast_rule.LOOP_HALF); a loop edge's
        rows must name one of its legs, other rows none."""
        self.assertEqual((self.bs.loop_leg("Track 107 Loop 1"), self.bs.loop_leg("Track 107 Loop 2")), ("B", "C"))
        with self.assertRaisesRegex(self.bs.SignalsError, "not one of its halves"):
            self.bs.loop_leg("Track 107 Loop")
        loop = dict(u="S", up="B", v="S", vp="C")
        row = dict(mast="108LB", _edge="e33")
        self.assertEqual(self.bs.leg_problems(dict(row, leg="C"), loop), [])
        for bad in ({}, {"leg": "A"}):
            self.assertRegex(self.bs.leg_problems(dict(row, **bad), loop)[0], "is a loop at legs B and C")
        plain = dict(u="S", up="B", v="T", vp="A")
        self.assertEqual(self.bs.leg_problems(row, plain), [])
        self.assertRegex(self.bs.leg_problems(dict(row, leg="B"), plain)[0], "is no loop")

    def test_the_committed_loop_masts_name_their_legs(self) -> None:
        rows = PD.layer_files.read("signals", "main_upper")["signals"]
        legs = {r["mast"]: r.get("leg") for r in rows if r["_edge"] == "e33"}
        self.assertEqual(legs, {"A83": "C", "A84": "B", "108LA": "B", "108LB": "C"})

    def test_skips_without_the_plugin(self) -> None:
        self.assertEqual(self.without_plugin(), 0)

    def refused(self, argv):
        """main(argv) for arguments that must stop before the plugin is loaded and write no signals file."""
        with tempfile.TemporaryDirectory() as tmp:
            out, err = io.StringIO(), io.StringIO()
            with (
                mock.patch.object(self.bs.pd, "DATA", Path(tmp)),
                mock.patch.object(self.bs, "generate") as generate,
                mock.patch.object(self.bs.pd, "plugin") as plugin,
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                status = self.bs.main(argv)
            generate.assert_not_called()
            plugin.assert_not_called()
            self.assertEqual(os.listdir(tmp), [])
        return status, out.getvalue(), err.getvalue()

    def test_unknown_argument_is_refused(self) -> None:
        for argv in (["--chek"], ["--check", "--verbose"], ["staging"]):
            status, out, err = self.refused(argv)
            self.assertEqual(status, 2, argv)
            self.assertIn(repr(argv[-1]), err)
            self.assertEqual(out, "")

    def test_help_prints_the_usage(self) -> None:
        for argv in (["--help"], ["-h"], ["--check", "--help"], ["--help", "--check"], ["--chek", "-h"]):
            status, out, err = self.refused(argv)
            self.assertEqual(status, 0, argv)
            self.assertIn("build_signals.py [--check]", out)
            self.assertEqual(err, "")

    def test_help_without_a_docstring(self) -> None:
        """python -OO strips the docstring; --help still prints the usage line, not 'None'."""
        with mock.patch.object(self.bs, "__doc__", None):
            status, out, err = self.refused(["--check", "--help"])
        self.assertEqual((status, out, err), (0, "build_signals.py [--check]\n", ""))

    def test_skips_off_the_pin(self) -> None:
        def off_pin():
            raise self.bs.pd.PluginMissing("submodule is at aaaaaaaa, pinned bbbbbbbb")

        real, self.bs.pd.plugin = self.bs.pd.plugin, off_pin
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(self.bs.main(["--check"]), 0)
        finally:
            self.bs.pd.plugin = real
        self.assertIn("SKIPPED", out.getvalue())

    def test_skip_fails_when_required(self) -> None:
        os.environ["SCHEMATIC_REQUIRED"] = "1"
        self.assertEqual(self.without_plugin(), 1)

    def run_with(self, committed, masts=None):
        """main(["--check"]) against `committed` as signals.json's staging section, from the staging device map's masts (or `masts`
        rows, in staging_device_map.load_signal_masts' shape, with the device map's tracks)."""
        with tempfile.TemporaryDirectory() as root:
            tmp = Path(root) / "schematic"
            tmp.mkdir()
            real_data, real_facts = self.bs.pd.DATA, self.bs.staging_facts
            for f in real_data.iterdir():  # both levels (staging, main_upper) solve from these
                if f.is_file():
                    (tmp / f.name).write_bytes(f.read_bytes())
            track_names.repo_inputs(tmp)  # the name store's plan graphs and owner rows: the repo's, by opt-in
            PD.layer_files.write({("signals", "staging"): committed}, tmp)
            if masts is not None:
                chains = real_facts()[1]
                self.bs.staging_facts = lambda: (masts, chains)
            self.bs.pd.DATA = tmp
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    return self.bs.main(["--check"])
            finally:
                self.bs.pd.DATA, self.bs.staging_facts = real_data, real_facts

    def test_current_passes(self) -> None:
        committed = PD.layer_files.read("signals", "staging", self.bs.pd.DATA)
        self.assertEqual(self.run_with(committed), 0)

    def test_stale_fails(self) -> None:
        self.assertEqual(self.run_with({"signals": [], "unplaced": []}), 1)  # layers.load reads it too

    def test_stale_then_current_in_a_fresh_interpreter(self) -> None:
        # why: only a fresh interpreter first imports the schematic modules inside run_with's patched folder
        import subprocess

        if not (self.bs.pd.REPO / "external/model-railroad-skills/plugins/schematic-maps/bin/schematic").exists():
            self.skipTest("no schematic plugin")
        cls = f"{Path(__file__).stem}.SignalsCheck"
        run = subprocess.run(
            [sys.executable, "-m", "unittest", "-q", f"{cls}.test_stale_fails", f"{cls}.test_current_passes"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])

    def test_a_solve_that_cannot_read_its_own_output_stops_clearly(self) -> None:
        # the staging band is solved, and the solve reads signals.json, which build_signals writes
        with mock.patch.object(self.bs.sdm, "staging_band", side_effect=ValueError("Expecting value: line 1")):
            with self.assertRaises(self.bs.SignalsError) as e:
                self.bs.staging_facts()
        self.assertIn("signals.json, which this script writes", str(e.exception))
        self.assertIn("git checkout --", str(e.exception))
        self.assertIsInstance(e.exception.__cause__, ValueError)

    def test_written_from_the_staging_masts(self) -> None:
        masts = self.bs.sdm.load_signal_masts()
        self.assertEqual(len(masts), 30)
        got = PD.layer_files.read("signals", "staging", self.bs.pd.DATA)
        self.assertEqual(got["signals"], self.bs.sdm.signal_rows(masts))
        self.assertEqual((got["source"], got["unplaced"]), (self.bs.sdm.SIGNALS_SOURCE, []))

    def test_a_run_not_in_the_plan_fails(self) -> None:
        masts = self.bs.sdm.load_signal_masts()
        first = next(i for i, m in enumerate(masts) if m["signal"] == "2L")  # a turnout mast, switch 1 to 23
        anchor = next(i for i, m in enumerate(masts) if m["signal"] == "67")  # an anchor at the K-1/K-2 turnback
        self.assertEqual((masts[first]["kind"], masts[anchor]["kind"]), ("turnout", "anchor"))
        for i, field, value, why in (
            (first, "schematic_edge", "e9999", "not in the plan graph"),
            (first, "names", ["Nowhere"], "carries"),
            (first, "run", ["1", "99"], "runs"),
            (first, "toward", "23", "toward '23'"),
            (first, "edge_cm", 560.0, "edge_cm 560.0 is not the length"),
            (first, "cm_from_toward", 5.0, "cm_from_toward 5.0"),
            (anchor, "cm_from_toward", 41.0, "cm_from_toward 41.0"),
        ):
            bad = [dict(m) for m in masts]
            bad[i][field] = value
            with self.subTest(field=field, mast=bad[i]["signal"]):
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(self.run_with({"signals": []}, bad), 1)
                self.assertIn(why, err.getvalue())


class NamedErrors(unittest.TestCase):
    """The library functions raise PublishError and its kinds; only main() turns them into an exit."""

    def test_no_submodule_is_plugin_missing(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(PD, "REPO", Path(tmp)),
            mock.patch.dict(os.environ, {}, clear=False) as env,
        ):
            env.pop("SCHEMATIC_PLUGIN", None)
            with self.assertRaisesRegex(PD.PluginMissing, "git submodule update --init"):
                PD.plugin()
        self.assertTrue(issubclass(PD.PluginMissing, PD.PublishError))
        self.assertFalse(issubclass(PD.PublishError, SystemExit))

    def test_main_exits_with_the_message(self) -> None:
        with (
            mock.patch.object(PD, "run", side_effect=PD.PublishError("nothing written")),
            self.assertRaises(SystemExit) as stop,
        ):
            PD.main([])
        self.assertEqual(stop.exception.code, "nothing written")

    def test_a_failed_drawing_exits_with_the_plugins_status(self) -> None:
        with mock.patch.object(PD, "run", side_effect=PD.DrawFailed(3)):
            self.assertEqual(PD.main(["--check"]), 3)

    def test_a_failed_draw_is_draw_failed(self) -> None:
        failed = mock.Mock(returncode=4, stdout="", stderr="bad sheet\n")
        with (
            mock.patch.object(PD, "plugin", return_value=Path("plugin")),
            mock.patch.object(PD.subprocess, "run", return_value=failed),
            contextlib.redirect_stdout(io.StringIO()) as out,
            self.assertRaises(PD.DrawFailed) as stop,
        ):
            PD.draw()
        self.assertEqual(stop.exception.returncode, 4)
        self.assertIn("bad sheet", out.getvalue())

    def test_no_chrome_is_a_publish_error(self) -> None:
        screenshot = sys.modules["screenshot"]
        with mock.patch.object(screenshot.shutil, "which", return_value=None):
            with self.assertRaises(screenshot.ChromeMissing):
                screenshot.find_chrome()
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(PD.PublishError) as stop:
                PD.pdf(Path(tmp) / "a.svg", Path(tmp) / "a.pdf")
        self.assertEqual(str(stop.exception), "Google Chrome not found")
        self.assertIsInstance(stop.exception.__cause__, screenshot.ChromeMissing)


class PreviewFolder(unittest.TestCase):
    def test_refuses_a_folder_in_the_repo(self) -> None:
        with self.assertRaises(SystemExit):
            PD.main(["--preview", str(PD.OUT)])


class Inputs(unittest.TestCase):
    def test_parts_hold_track_positions_only(self) -> None:
        parts = json.loads((PD.GRAPHS / "parts.json").read_text())
        self.assertTrue(parts)
        for p in parts:
            self.assertEqual(set(p), {"name", "eps"})
            for e in p["eps"]:
                self.assertEqual(set(e), {"x", "y", "z"})
                self.assertLess(max(abs(e[k]) for k in "xyz"), 5000)
                self.assertTrue(abs(e["x"]) > 1e-6 or abs(e["y"]) > 1e-6, "endpoint at the origin: corrupt read")

    def test_no_turnout_is_short(self) -> None:
        """The plan reader (the schematic-maps plugin's `schematic anyplan`) reads every turnout's three end points
        (the old reader lost part 0's in 5.3b): a turnout part with fewer is a misread."""
        parts = json.loads((PD.GRAPHS / "parts.json").read_text())
        turnouts = {p["name"] for p in parts if len(p["eps"]) >= 3}
        self.assertEqual([i for i, p in enumerate(parts) if p["name"] in turnouts and len(p["eps"]) < 3], [])


class StationSheets(unittest.TestCase):
    """docs/ops/stations follows the drawn station sheets exactly: changed, missing and dropped sheets all differ."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old, PD.STATIONS = PD.STATIONS, Path(self.tmp.name) / "stations"
        self.addCleanup(setattr, PD, "STATIONS", self.old)

    def test_written_sheets_are_current(self) -> None:
        sheets = {"a.svg": "<svg>a</svg>", "b.svg": "<svg>b</svg>"}
        PD.write_stations(sheets, PD.STATIONS)
        self.assertEqual(PD.stations_differ(sheets), [])

    def test_changed_new_and_dropped_differ(self) -> None:
        PD.write_stations({"a.svg": "<svg>a</svg>", "gone.svg": "<svg>g</svg>"}, PD.STATIONS)
        self.assertEqual(
            PD.stations_differ({"a.svg": "<svg>A</svg>", "new.svg": "<svg>n</svg>"}), ["a.svg", "gone.svg", "new.svg"]
        )

    def test_writing_removes_dropped_sheets(self) -> None:
        PD.write_stations({"gone.svg": "x"}, PD.STATIONS)
        PD.write_stations({"a.svg": "y"}, PD.STATIONS)
        self.assertEqual(sorted(f.name for f in PD.STATIONS.iterdir()), ["a.svg"])


class StationMapRevision(unittest.TestCase):
    """The station maps carry the schematic's revision: a station-only drawing change moves it, and the site pages
    are checked and written with it (map_revision)."""

    def test_a_station_sheets_drawing_change_counts_but_its_title_block_does_not(self) -> None:
        main = {"a.svg": sheet(rev=1), "b.svg": sheet(rev=1)}
        with mock.patch.object(PD, "on_main", side_effect=lambda p: main.get(p.name)):
            self.assertEqual(
                PD.stations_changed({"a.svg": sheet(rev=2), "b.svg": sheet(track="M1,0", rev=1), "new.svg": sheet()}),
                ["b.svg", "new.svg"],
            )

    def test_a_station_change_alone_moves_the_revision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "schematic-system-draft.svg"
            target.write_text(sheet())
            prefs = page_prefs(Path(tmp), {"date": "2026-11-14", "revision": 1})
            on_main = lambda p: (
                sheet() if p == target else json.dumps({"_sections": True, "main_upper": {"revision": 1}})
            )
            with (
                mock.patch.object(PD, "OUT", Path(tmp)),
                mock.patch.object(PD, "on_main", side_effect=on_main),
                mock.patch.object(PD, "draw", return_value=sheet()),
                mock.patch.object(PD, "pdf", lambda svg, out: out.write_bytes(b"%PDF")),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                PD.publish(sheet(), target, prefs, prefs.path.read_text(), stations=["barn.svg"])
            self.assertEqual(prefs.read()["revision"], 2)

    def test_check_reports_bad_map_data_as_a_difference(self) -> None:
        with (
            mock.patch.object(PD, "draw", return_value="<svg/>"),
            mock.patch.object(PD, "draw_stations", return_value={}),
            mock.patch.object(PD, "stations_differ", return_value=[]),
            mock.patch.object(PD.map_revision, "drift", side_effect=ValueError("no entry for x")),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(PD.main(["--check"]), 1)
        self.assertIn("no entry for x", out.getvalue())

    def test_bad_map_data_stops_publishing_before_any_write(self) -> None:
        with (
            mock.patch.object(PD, "draw", side_effect=AssertionError("drew")),
            mock.patch.object(PD.map_revision, "planned", side_effect=ValueError("no entry for x")),
            self.assertRaisesRegex(SystemExit, "nothing written"),
        ):
            PD.main([])


class StationMapWrite(unittest.TestCase):
    def test_the_site_writes_the_station_map_files_and_names_the_changed_ones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "www/crew/maps/barn/index.html"
            page.parent.mkdir(parents=True)
            page.write_text("old")

            def write_tracked(only):
                self.assertEqual(only, ["data/publications.json", "crew/maps", "data/crew.json"])
                page.write_text("new")
                return []

            views = mock.Mock(write_tracked=write_tracked)
            with mock.patch.object(PD, "REPO", Path(tmp)), contextlib.redirect_stdout(io.StringIO()) as out:
                PD.write_station_map_pages(views)
            self.assertEqual(
                out.getvalue(), "set www/crew/maps/barn/index.html to the title block's revision and date\n"
            )
            with mock.patch.object(PD, "REPO", Path(tmp)), contextlib.redirect_stdout(io.StringIO()) as out:
                PD.write_station_map_pages(views)
            self.assertIn("already carry", out.getvalue())

    def test_a_file_the_site_cannot_build_stops_publishing(self) -> None:
        views = mock.Mock(write_tracked=mock.Mock(return_value=["Cannot build crew/maps:\nno page"]))
        with self.assertRaisesRegex(PD.PublishError, "not all written:\nCannot build crew/maps"):
            PD.write_station_map_pages(views)

    def test_a_crew_master_that_does_not_build_stops_before_any_write(self) -> None:
        views = PD._site_views()
        broken = mock.Mock(side_effect=SystemExit("build_crew_json: the crew master has problems"))
        with (
            mock.patch.object(PD, "_site_views", return_value=views),
            mock.patch.dict(views.TRACKED, {"data/crew.json": lambda: views._crew_json()}),
            mock.patch.object(views, "_load_tool", return_value=mock.Mock(build=broken)),
            self.assertRaisesRegex(PD.PublishError, "the crew master has problems; nothing written"),
        ):
            PD.site_views_that_build()

    def test_a_site_views_that_does_not_load_stops_before_any_write(self) -> None:
        with (
            mock.patch.object(PD, "_site_views", side_effect=ImportError("no module x")),
            self.assertRaisesRegex(
                PD.PublishError, "cannot load www/scripts/site_views.py: no module x; nothing written"
            ),
        ):
            PD.site_views_that_build()

    def test_the_site_views_it_loads_are_the_sites(self) -> None:
        self.assertTrue({"data/publications.json", "crew/maps", "data/crew.json"} <= set(PD._site_views().TRACKED))


class PublishDrawsOnce(unittest.TestCase):
    """A publish draws the station sheets once, and nothing while the fingerprint matches (the published sheets are
    the drawing); a title block it moves redraws the station sheets, which carry it."""

    def run_publish(self, same, publish=lambda *a: None):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "stations").mkdir()
            (out / "stations/barn.svg").write_text("<barn/>")
            target = out / "schematic-system-draft.svg"
            target.write_text("<sheet/>")
            (out / "schematic-system-draft.pdf").write_bytes(b"%PDF")
            prefs = page_prefs(out, {"revision": 1})
            calls = mock.Mock()
            calls.draw_stations.return_value = {"barn.svg": "<drawn/>"}
            calls.draw.return_value = "<drawn sheet/>"
            fp = {"version": 1, "inputs": {}, "sheets": {}}
            with (
                mock.patch.object(PD, "REPO", out),
                mock.patch.object(PD, "OUT", out),
                mock.patch.object(PD, "STATIONS", out / "stations"),
                mock.patch.object(PD, "page_prefs", return_value=prefs),
                mock.patch.object(PD.map_revision, "planned"),
                mock.patch.object(PD, "main_base"),
                mock.patch.object(PD, "site_views_that_build"),
                mock.patch.object(PD, "fingerprints", return_value=(fp, fp if same else None)),
                mock.patch.object(PD, "draw", calls.draw),
                mock.patch.object(PD, "draw_stations", calls.draw_stations),
                mock.patch.object(PD, "publish", side_effect=lambda *a: publish(prefs, *a)) as pub,
                mock.patch.object(PD, "stations_changed", return_value=[]),
                mock.patch.object(PD, "write_stations") as write,
                mock.patch.object(PD, "write_station_map_pages") as pages,
                mock.patch.object(PD, "write_fingerprint"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(PD.run_publish(target), 0)
            pages.assert_called_once()
            return calls, pub.call_args.args[0], write.call_args.args[0]

    def test_a_matching_fingerprint_draws_nothing(self) -> None:
        calls, sheet_, sheets = self.run_publish(same=True)
        self.assertEqual((calls.draw.call_count, calls.draw_stations.call_count), (0, 0))
        self.assertEqual((sheet_, sheets), ("<sheet/>", {"barn.svg": "<barn/>"}))

    def test_the_station_sheets_draw_once(self) -> None:
        calls, sheet_, sheets = self.run_publish(same=False)
        self.assertEqual((calls.draw.call_count, calls.draw_stations.call_count), (1, 1))
        self.assertEqual((sheet_, sheets), ("<drawn sheet/>", {"barn.svg": "<drawn/>"}))

    def test_a_moved_title_block_draws_the_station_sheets_again(self) -> None:
        def publish(prefs, *_a):
            PD.set_fields(prefs, "2026-12-21", 2)

        calls, _sheet, _sheets = self.run_publish(same=True, publish=publish)
        self.assertEqual(calls.draw_stations.call_count, 1)


class OnMainBatch(unittest.TestCase):
    def test_a_folder_is_read_in_two_git_calls_with_the_text_git_show_gives(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git = lambda *a: subprocess.run(["git", "-C", tmp, *a], capture_output=True, text=True, check=True)
            git("init", "-q")
            (repo / "s").mkdir()
            (repo / "s/a.svg").write_bytes(b"<a>\r\n</a>\n")
            (repo / "s/b.svg").write_text("<b/>\n")
            (repo / "s/c.txt").write_text("c\n")
            git("add", ".")
            git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
            base = git("rev-parse", "HEAD").stdout.strip()
            run = mock.Mock(wraps=subprocess.run)
            with (
                mock.patch.object(PD, "REPO", repo),
                mock.patch.object(PD, "main_base", return_value=base),
                mock.patch.dict(PD._MAIN_BLOBS, clear=True),
                mock.patch.object(PD, "_MAIN_FOLDERS", set()),
                mock.patch.object(PD.subprocess, "run", run),
            ):
                got = [PD.on_main(repo / "s" / n) for n in ("a.svg", "b.svg", "none.svg")]
            self.assertEqual(got, ["<a>\n</a>\n", "<b/>\n", None])
            self.assertEqual(run.call_count, 2)
