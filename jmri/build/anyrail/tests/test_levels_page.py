"""jmri/build/anyrail/levels_page.py on the committed drawings (jmri/build/anyrail/levels/) and data (block_lengths.csv,
the helix tracks of the plan overrides): the article www/build/track-plan.html is what the generator builds, its numbers come from those
files, and a figure that disagrees with its source stops the build. None of this needs the owner's plan."""

import json
import math
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/anyrail")
import levels_page as LP  # noqa: E402

LEVELS = HERE.parent / "levels"
PAGE = LP.render(LEVELS)[0]


def text_of(html):
    body = html[html.index('<div class="feature-body lv">') :]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<svg.*?</svg>", "", body, flags=re.S)))


class TheArticleIsWhatTheGeneratorBuilds(unittest.TestCase):
    def test_check_without_the_article_to_compare_is_refused(self) -> None:
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            LP.main(["--check"])

    def test_the_plan_version_is_printed_and_nothing_is_left_to_fill(self) -> None:
        html = PAGE
        self.assertIn("plan version 5.6I", html)
        self.assertNotIn("@PLAN@", html)

    def test_the_levels_counts_in_the_text_are_the_drawings(self) -> None:
        meta = json.loads((LEVELS / "levels_meta.json").read_text())
        html = PAGE
        self.assertEqual(LP.drawn_levels(meta), ["lower", "main"])
        self.assertNotIn('id="upper"', html)
        for anchor, level in (("staging", "lower"), ("main", "main")):
            found = re.search(r'<section id="%s">(.*?)</section>' % anchor, html, re.S)
            assert found is not None, f"the article has no {level} section"
            sec = found.group(1)
            self.assertEqual(len(re.findall(r'<text class="tl"', sec)), meta["levels"][level]["switches"])
            self.assertIn("%d switch parts" % meta["levels"][level]["switches"], sec)

    def test_no_switch_label_or_scale_bar_touches_a_track_or_another_label(self) -> None:
        for level in ("staging", "main"):
            found = re.search(r'<section id="%s">.*?(<svg.*?</svg>)' % level, PAGE, re.S)
            assert found is not None, f"the article has no {level} drawing"
            svg = ElementTree.fromstring(found.group(1))
            boxes = [[float(r.get(k, 0)) for k in ("x", "y", "width", "height")] for r in svg.iter("rect")]
            lines: dict[str, list[list[tuple[float, float]]]] = {"track": [], "tk": [], "scale": []}
            for e in svg.iter("polyline"):
                pts = [(float(a), float(b)) for a, b in (q.split(",") for q in e.get("points", "").split())]
                lines["track"] += [[a, b] for a, b in zip(pts, pts[1:])]
            for e in svg.iter("line"):
                ends = [(float(e.get("x" + n, 0)), float(e.get("y" + n, 0))) for n in "12"]
                lines[{"to": "track"}.get(e.get("class", ""), e.get("class", ""))].append(ends)

            def inside(box: list[float], line: list[tuple[float, float]], by: float) -> bool:
                (x1, y1), (x2, y2) = line
                n = int(math.dist(*line) / 0.25) + 1
                return any(
                    box[0] - by < x1 + (x2 - x1) * k / n < box[0] + box[2] + by
                    and box[1] - by < y1 + (y2 - y1) * k / n < box[1] + box[3] + by
                    for k in range(n + 1)
                )

            with self.subTest(level):
                self.assertEqual(len(boxes), len(svg.findall("text")))
                self.assertGreater(len(lines["track"]), 500)
                self.assertEqual([b for b in boxes for s in lines["track"] if inside(b, s, 1.0)], [])
                self.assertEqual([b for b in boxes for s in lines["tk"] if inside(b, s, -0.2)], [])
                self.assertEqual([b for b in boxes[:-1] for s in lines["scale"] if inside(b, s, 1.0)], [])
                clash = [
                    (a, b)
                    for n, a in enumerate(boxes)
                    for b in boxes[:n]
                    if a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
                ]
                self.assertEqual(clash, [])

    def test_the_article_does_not_describe_the_5_3b_corrections(self) -> None:
        text = text_of(PAGE)
        for gone in ("placeholder", "T300", "T41", "not in the plan", "were filled in"):
            self.assertNotIn(gone, text)

    def test_the_artifact_copy_takes_a_panel_picture_only_there(self) -> None:
        _site, art = LP.render(LEVELS)
        self.assertIn("@PANEL@", art)
        self.assertNotIn("data:image", PAGE)


class TheTablesComeFromTheData(unittest.TestCase):
    def test_the_loop_runs_from_switch_5_and_adds_up(self) -> None:
        blocks, notes = LP.block_rows()
        names = LP.loop_names()
        self.assertEqual(names[0], LP.LOOP_START)
        rows = LP.timed_rows(blocks, notes, names)
        html = LP.length_table(rows, "Loop total")
        self.assertIn("<b>%.1f</b>" % sum(r[1] for r in rows), html)
        self.assertIn("<b>%.1f</b>" % sum(r[2] for r in rows), html)

    def test_a_block_that_was_not_timed_stops_the_table(self) -> None:
        blocks, notes = LP.block_rows()
        with self.assertRaisesRegex(LP.LevelsPageError, "Track W-1 is not a timed block"):
            LP.timed_rows(blocks, notes, ["Track W-1"])

    def test_the_run_table_holds_the_timed_blocks_outside_the_loop_in_running_order(self) -> None:
        text = text_of(PAGE)
        at = [text.index(name) for name in ("Track Scale", "Track Barn", "OS Switch 13", "OS Switch 15")]
        self.assertEqual(at, sorted(at))

    def test_the_run_passes_come_from_the_block_notes(self) -> None:
        notes = {
            "Track Scale": "timed passes of 2026-11-13 (CSX 2121, Switch 5 to Switch 15, steps 24 and 48): ...",
            "Track Barn": "timed passes of 2026-11-13: ...",
        }
        rows = ["Track Scale", "Track Barn"]
        self.assertEqual(LP.run_passes(rows, notes), ("CSX 2121", "24", "48"))
        self.assertIn(
            "CSX 2121 timed the Switch 5 to Switch 15 run on two passes at different speeds (steps 24 and 48)",
            text_of(PAGE),
        )
        with self.assertRaisesRegex(LP.LevelsPageError, "name no timed passes"):
            LP.run_passes(rows[1:], notes)
        notes["Track Barn"] = "timed passes (CSX 2738, Switch 5 to Switch 15, steps 32 and 64)"
        with self.assertRaisesRegex(LP.LevelsPageError, "expected one"):
            LP.run_passes(rows, notes)
        notes["Track Barn"] = "timed passes (P&CV 2121, Switch 5 to 15, steps 32 and 64)"
        with self.assertRaisesRegex(LP.LevelsPageError, "Track Barn's note names passes as"):
            LP.run_passes(rows, notes)
        self.assertEqual(
            LP.run_passes(["x"], {"x": "(P&CV 2121, Switch 5 to Switch 15, steps 48 and 24)"}),
            ("P&CV 2121", "48", "24"),
        )
        with self.assertRaisesRegex(LP.LevelsPageError, "both at step 24"):
            LP.run_passes(["x"], {"x": "(CSX 2121, Switch 5 to Switch 15, steps 24 and 24)"})

    def test_a_timed_block_on_neither_route_stops(self) -> None:
        blocks, measured = LP.block_rows()
        stray = mock.Mock(note="")
        with (
            mock.patch.object(LP, "block_rows", return_value=(blocks, {**measured, "Track Helix Inner X": stray})),
            self.assertRaisesRegex(
                LP.LevelsPageError, "neither the test loop nor the Switch 5 to 15 run: Track Helix Inner X"
            ),
        ):
            LP.render(LEVELS)

    def test_main_exits_with_the_render_error(self) -> None:
        with (
            mock.patch.object(LP.levels_svg, "main", return_value=0),
            mock.patch.object(LP, "render", side_effect=LP.LevelsPageError("levels_meta.json has no 'x'")),
            self.assertRaises(SystemExit) as cm,
        ):
            LP.main(["--check", "--site", "x.html"])
        self.assertEqual(cm.exception.code, "levels_meta.json has no 'x'")

    def test_check_fails_first_on_stale_drawings_from_levels_svg(self) -> None:
        render = mock.Mock(side_effect=AssertionError("render ran after a failed drawing check"))
        with (
            mock.patch.object(LP.levels_svg, "main", return_value=1) as drawn,
            mock.patch.object(LP, "render", render),
            self.assertRaises(SystemExit) as cm,
        ):
            LP.main(["--check", "--site", "x.html"])
        drawn.assert_called_once_with(["--check"])
        self.assertEqual(cm.exception.code, 1)

    def test_check_of_another_levels_folder_leaves_the_plan_alone(self) -> None:
        with (
            mock.patch.object(LP.levels_svg, "main") as drawn,
            mock.patch.object(LP, "render", side_effect=LP.LevelsPageError("stop")),
            self.assertRaises(SystemExit),
        ):
            LP.main(["--check", "--levels", "/nowhere", "--site", "x.html"])
        drawn.assert_not_called()

    def test_main_with_no_output_points_to_site_views(self) -> None:
        with mock.patch("builtins.print") as shown:
            LP.main([])
        self.assertIn("site_views.py --tracked --only build/track-plan.html", shown.call_args.args[0])

    def test_a_panel_without_the_artifact_is_refused(self) -> None:
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            LP.main(["--panel", "x.png"])

    def test_the_staging_helix_figure_is_what_staging_draws(self) -> None:
        meta = json.loads((LEVELS / "levels_meta.json").read_text())
        self.assertIn("%.1f m of helix below its top layer" % meta["levels"]["lower"]["ramp_m"], text_of(PAGE))

    def test_switch_plates_are_all_drawn_before_any_switch_number(self) -> None:
        svg = '<text class="tl" x="10.0" y="20.0">1A</text><text class="tl" x="12.0" y="20.0">1B</text>'
        out = LP.figure(svg, [0, 0, 50, 50], "x")
        self.assertEqual(out.count('class="tp"'), 3)
        first, last = out.index('<text class="tl"'), out.rindex('<text class="tl"')
        self.assertNotIn("<rect", out[first:last])
        self.assertEqual(out.count('<text class="tl"'), 2)

    def test_the_loop_fit_plan_comes_from_the_notes(self) -> None:
        blocks, measured = LP.block_rows()
        names = [r.name for r in LP.timed_rows(blocks, measured, LP.loop_names())]
        notes = {name: m.note for name, m in measured.items()}
        self.assertEqual(LP.loop_fit_plan(names, notes), "5.3b")
        mixed = dict(notes, **{"Track K-1": notes["Track K-1"].replace("5.3b", "5.3c")})
        with self.assertRaisesRegex(LP.LevelsPageError, "expected one"):
            LP.loop_fit_plan(names, mixed)

    def test_laps_are_the_common_count_and_the_exceptions(self) -> None:
        rows = [
            LP.TimedRow("Track A", 1, 1, 0.5, 33),
            LP.TimedRow("Track East Ext", 1, 1, 0.5, 16),
            LP.TimedRow("OS B", 1, 1, 0.5, 33),
        ]
        self.assertEqual(LP.laps_note(rows), "33 laps (16 for East Ext)")
        with self.assertRaisesRegex(LP.LevelsPageError, "gives its laps"):
            LP.laps_note([LP.TimedRow("Track A", 1, 1, None, None)])

    def test_a_helix_run_that_differs_from_its_block_stops(self) -> None:
        meta = LP.read_meta(LEVELS)
        blocks, _ = LP.block_rows()
        rows = LP.helix_rows(meta, blocks)
        self.assertEqual(sorted(r.shown for r in rows), ["Helix Inner", "Helix Outer"])
        meta["helix"][0]["cm"] += 100
        with self.assertRaisesRegex(LP.LevelsPageError, "block_lengths.csv has"):
            LP.helix_rows(meta, blocks)

    def test_a_helix_track_nobody_named_stops(self) -> None:
        meta = LP.read_meta(LEVELS)
        meta["helix"][0]["foot"] = "99"
        blocks, _ = LP.block_rows()
        with self.assertRaisesRegex(LP.LevelsPageError, "no helix track from Switch 99"):
            LP.helix_rows(meta, blocks)


class TheInputsAreChecked(unittest.TestCase):
    def test_a_meta_file_without_the_helix_stops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(LEVELS, tmp, dirs_exist_ok=True)
            meta = json.loads((Path(tmp) / "levels_meta.json").read_text())
            del meta["helix"]
            (Path(tmp) / "levels_meta.json").write_text(json.dumps(meta))
            with self.assertRaisesRegex(LP.LevelsPageError, "no 'helix'"):
                LP.read_meta(Path(tmp))

    def test_a_missing_or_broken_meta_file_stops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(LP.LevelsPageError, "cannot read .*levels_meta.json"):
                LP.read_meta(Path(tmp))
            (Path(tmp) / "levels_meta.json").write_text("{")
            with self.assertRaisesRegex(LP.LevelsPageError, "is not JSON"):
                LP.read_meta(Path(tmp))
            (Path(tmp) / "levels_meta.json").write_text("[]")
            with self.assertRaisesRegex(LP.LevelsPageError, "is not an object"):
                LP.read_meta(Path(tmp))

    def test_a_level_without_its_counts_stops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(LEVELS, tmp, dirs_exist_ok=True)
            meta = json.loads((Path(tmp) / "levels_meta.json").read_text())
            del meta["levels"]["upper"]["ramp_m"]
            del meta["levels"]["main"]
            (Path(tmp) / "levels_meta.json").write_text(json.dumps(meta))
            with self.assertRaisesRegex(LP.LevelsPageError, "no main level"):
                LP.read_meta(Path(tmp))
            meta["levels"]["main"] = meta["levels"]["lower"]
            (Path(tmp) / "levels_meta.json").write_text(json.dumps(meta))
            with self.assertRaisesRegex(LP.LevelsPageError, "the upper level has no ramp_m"):
                LP.read_meta(Path(tmp))

    def _meta_with(self, edit: object) -> Path:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        meta = json.loads((LEVELS / "levels_meta.json").read_text())
        edit(meta)  # type: ignore[operator]
        (tmp / "levels_meta.json").write_text(json.dumps(meta))
        return tmp

    def test_a_meta_value_of_the_wrong_type_names_the_file_and_the_key(self) -> None:
        cases = [
            (lambda m: m.update(plan=5.3), "plan is float, expected str"),
            (lambda m: m.update(cut_cm="12"), "cut_cm is str, expected int or float"),
            (lambda m: m["levels"]["main"].update(switches="22"), "main level 'switches' is str, expected int"),
            (lambda m: m["levels"]["main"].update(bbox=[1, "x"]), "main level 'bbox'\\[1\\] is str"),
            (lambda m: m["levels"]["main"].update(bbox=[0, 0]), "main level 'bbox' has 2 values, expected 4"),
            (lambda m: m["levels"]["upper"].update(height_cm=True), "upper level 'height_cm' is bool"),
            (lambda m: m.update(helix={}), "helix is dict, expected list"),
            (lambda m: m["helix"][0].update(cm="far"), "helix\\[0\\] 'cm' is str"),
            (lambda m: m["ramps"].__setitem__(0, "x"), "ramps\\[0\\] is str, expected dict"),
        ]
        for edit, message in cases:
            with self.subTest(message):
                tmp = self._meta_with(edit)
                with self.assertRaisesRegex(LP.LevelsPageError, r"levels_meta\.json: " + message):
                    LP.read_meta(tmp)

    def test_a_helix_row_without_a_key_names_the_key(self) -> None:
        tmp = self._meta_with(lambda m: m["helix"][0].pop("below_cut_cm"))
        with self.assertRaisesRegex(LP.LevelsPageError, r"helix\[0\] has no 'below_cut_cm'"):
            LP.read_meta(tmp)

    def test_a_missing_drawing_stops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(LEVELS, tmp, dirs_exist_ok=True)
            (Path(tmp) / "main.svg").unlink()
            with self.assertRaisesRegex(LP.LevelsPageError, "cannot read .*main.svg"):
                LP.render(Path(tmp))

    def test_a_timed_or_helix_block_without_a_plan_length_stops(self) -> None:
        blocks, measured = LP.block_rows()
        name = LP.loop_names()[0]
        fewer = {k: v for k, v in blocks.items() if k != name}
        with self.assertRaisesRegex(LP.LevelsPageError, f"no plan length for the timed block {name}"):
            LP.timed_rows(fewer, measured, [name])
        helix = {r.block for r in LP.railroad.read_helix_tracks(LP.HELIX_SOURCE).values()}
        with self.assertRaisesRegex(LP.LevelsPageError, "no plan length for the helix block"):
            LP.helix_rows(LP.read_meta(LEVELS), {k: v for k, v in blocks.items() if k not in helix})

    def test_the_artifact_copy_embeds_the_panel_picture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png, site, art = Path(tmp) / "p.png", Path(tmp) / "site.html", Path(tmp) / "art.html"
            png.write_bytes(b"\x89PNG")
            LP.main(["--site", str(site), "--artifact", str(art), "--panel", str(png)])
            self.assertEqual(site.read_text(), PAGE)
            self.assertIn('src="data:image/png;base64,iVBORw=="', art.read_text())
            self.assertNotIn("@PANEL@", art.read_text())
            site.unlink()
            art.unlink()
            with self.assertRaises(SystemExit) as cm:
                LP.main(["--site", str(site), "--artifact", str(art), "--panel", str(Path(tmp) / "none.png")])
            self.assertIn("cannot read the panel picture", str(cm.exception))
            self.assertEqual(site.read_text(), PAGE)  # the site article is written all the same
            self.assertFalse(art.exists())

    def test_a_plan_version_that_is_not_one_stops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(LEVELS, tmp, dirs_exist_ok=True)
            meta = json.loads((Path(tmp) / "levels_meta.json").read_text())
            meta["plan"] = "x"
            (Path(tmp) / "levels_meta.json").write_text(json.dumps(meta))
            with self.assertRaisesRegex(LP.LevelsPageError, "not 'x'"):
                LP.render(Path(tmp))

    def test_a_staging_drawing_without_the_terminal_switches_stops(self) -> None:
        meta = LP.read_meta(LEVELS)
        real = LP.read_meta

        def without(levels):
            m = real(levels)
            m["levels"]["lower"]["labels"] = [s for s in m["levels"]["lower"]["labels"] if s != "13"]
            return m

        with mock.patch.object(LP, "read_meta", without):
            with self.assertRaisesRegex(LP.LevelsPageError, "no Switch 7, 9, 11 and 13"):
                LP.render(LEVELS)
        self.assertIn("13", meta["levels"]["lower"]["labels"])

    def test_a_plan_with_other_ramps_stops(self) -> None:
        real = LP.read_meta

        def one_ramp(levels):
            m = real(levels)
            m["ramps"] = m["ramps"][1:]
            return m

        with mock.patch.object(LP, "read_meta", one_ramp):
            with self.assertRaisesRegex(LP.LevelsPageError, "two helix tracks and climbs within main"):
                LP.render(LEVELS)


if __name__ == "__main__":
    unittest.main()
