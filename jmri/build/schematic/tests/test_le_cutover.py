"""build_layout_le.build: the three-level "HART Railroad" panel build_tables.py writes into tables.xml, built from
the device maps and panel_items.json (the device-map switch-over), at the grid of the page's preferences.

The lower level on it: every lower level turnout as the live panel in tables.xml has it (ident, name, type, continuing
route and leg blocks), every lower level mast resolving to the blocks and kind of slot masts.csv gives it, the panel's
own items (panel_items.json) each once, no Entry/Exit sensor (parked), and the audits passing on it.
"""

from __future__ import annotations

import contextlib
import copy
import importlib
import io
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "factory/audit/tests")
import test_build_layout_le as T  # noqa: E402  loads the builder and the audit once
from le_build_fixtures import AUDIT, B  # noqa: E402
from repo_template import load_module  # noqa: E402

lower_level_key = T.lower_level_key


def page_prefs() -> dict:
    """The page's preferences (preferences.json's main_upper section, the last input's), as the build reads them."""
    return B.schematic()[1]


def optional_lower_level() -> set:
    """The lower level's optional block contents icons (preferences.json's lower section, le_labels): its parts, named
    as the plugin reads them (the hand file gives their block IDs; hartlib.layout.layer_files.merged names them)."""
    from hartlib.layout import layer_files

    prefs = layer_files.merged(B.pd.DATA, "preferences")
    return set(prefs["lower"]["le_labels"].get("optional_block_contents", []))


def stretch() -> tuple:
    """(factor, tolerance) of the page's le_stretch, read by the plugin."""
    return B.plugin()[1].le_prefs.stretch(page_prefs())


def turnout_facts(le: ET.Element) -> dict:
    """{ident: facts} of a panel's turnouts: its turnout name, type, continuing route (not a crossover's), the four
    leg blocks and the block of the track on each leg."""
    segs = {s.get("ident"): s.get("blockname") for s in le.findall("tracksegment")}
    out = {}
    for t in le.findall("layoutturnout"):
        legs = {L: segs.get(t.get(f"connect{L.lower()}name")) for L in "ABCD" if t.get(f"connect{L.lower()}name")}
        out[t.get("ident")] = dict(
            name=t.get("turnoutname"),
            type=t.get("type"),
            continuing=t.get("continuing") if "XOVER" not in t.get("type") else None,
            blocks=tuple(t.get(a) for a in ("blockname", "blockbname", "blockcname", "blockdname")),
            legs=legs,
        )
    return out


tables, paths = T.tables, T.paths
LIVE = "HART Railroad"
SIZE_ATTRS = {"panelwidth", "panelheight", "windowwidth", "windowheight", "x", "y"}
STATUS = {"sensoricon": {"Bridge HBLOOP", "SML Mode", "Track Power"}, "signalheadicon": {"IH9990"}}
PARKED_LAMPS = B.parked.FOLDER / "lower_panel_lamps.json"


def item_elements(data: dict) -> list[ET.Element]:
    """The elements of a panel items file (panel_items.json), in order."""
    return [ET.fromstring(m["xml"]) for it in data["items"] for m in (it.get("members") or [it])]


# South Yard's tracks, whose names stand on one centre x (preferences.json[lower] le_labels name_columns)
SOUTH_YARD = ("S-R", "S-1", "S-2", "S-3", "S-4")


class Cutover(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data, cls.P, cls.names, cls.bands = T.built()
        cls.root = tables.loads(cls.data).root
        cls.live = T.stripped()  # the tables the build draws on
        cls.le = tables.layout_editor(cls.root, LIVE)
        cls.live_le = tables.layout_editor(tables.read(paths.REPO_TABLES_XML), LIVE)  # the live generated panel
        cls.items = B.panel_items.load(B.PANEL_ITEMS)
        cls.lower_level = set(cls.names[lower_level_key(cls.bands)]["os"].values()) | {
            b for v in cls.names[lower_level_key(cls.bands)]["blocks"].values() for b in v
        }

    # ---- the one panel, after the base's last section
    def test_one_panel_added_last(self) -> None:
        self.assertEqual([], tables.layout_editors(self.live))
        self.assertEqual([LIVE], [le.get("name") for le in tables.layout_editors(self.root)])
        self.assertEqual(list(tables.elements(self.root))[-1], self.le)

    def test_live_panel_attributes_fit_sizing(self) -> None:
        got = {k: v for k, v in self.le.attrib.items() if k not in SIZE_ATTRS | {"scrollable", "name", "class"}}
        want = {k: v for k, v in self.items["attributes"].items() if k not in SIZE_ATTRS | {"scrollable"}}
        self.assertEqual(got, want)
        # larger than its window, so it scrolls both ways (the file's attribute, for a panel that fits, is "none")
        self.assertEqual((self.le.get("editable"), self.le.get("scrollable")), ("no", "both"))
        self.assertEqual(self.items["attributes"]["scrollable"], "none")
        w, h = int(self.le.get("panelwidth")), int(self.le.get("panelheight"))
        self.assertGreater(h, T.le_window()[1])
        self.assertGreaterEqual(w, self.P.size[0])
        # the window is the panel and its frame, at most the le_window; the stretched panel (le_stretch) is wider than it
        self.assertEqual(
            (int(self.le.get("windowwidth")), int(self.le.get("windowheight"))),
            (min(w + 18, T.le_window()[0]), min(h + 60, T.le_window()[1])),
        )
        # the grid is the page's: le_stretch's factor across the plugin's cell, rows at le_row
        self.assertEqual(self.P.scale, (stretch()[0], 1.0))
        self.assertEqual(B.grid(page_prefs(), B.plugin()[1]), ((stretch()[0], 1.0), stretch()[0]))

    def test_staging_binds_only_the_staging_device_maps_blocks(self) -> None:
        lower_level_le = {b for b in T.used_blocks(self.le) if b in self.lower_level}
        self.assertEqual(lower_level_le, self.lower_level)  # the lower level device map's blocks, all drawn

    # ---- turnouts and masts as the live panel and the lower level facts have them
    def test_turnouts_keep_their_live_facts(self) -> None:
        idents = {sw.le_ident for sw in B.lower_level_switches().values()}
        self.assertLessEqual(idents, {t.get("ident") for t in self.le.findall("layoutturnout")})
        live = {i: f for i, f in turnout_facts(self.live_le).items() if i in idents}
        self.assertEqual(len(live), 20)
        here = {i: f for i, f in turnout_facts(self.le).items() if i in idents}
        self.assertEqual(here, live)  # ident, name, type, continuing, leg blocks

    def test_audit_passes_strict_on_the_candidate(self) -> None:
        lower_level = AUDIT.load_lower_level_masts()  # the mast rule's file
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tables_cutover.xml"
            path.write_bytes(self.data)
            audit = AUDIT.audit_source("deployment", path, lower_level, generated=True, band_panels=False)
            drift = AUDIT.report_drift([audit])
            with contextlib.redirect_stdout(io.StringIO()):
                cli = AUDIT.main(["--strict", "--tables", str(path), "--generated"])
        self.assertEqual(audit.errors, [])
        # the candidate holds no logic (the generator adds the discovered file), the rest waits for Stage 1
        self.assertTrue(
            all("run Stage 1" in w or "adds the discovered logic" in w for w in audit.warnings), audit.warnings
        )
        self.assertEqual(drift, [])
        self.assertEqual(audit.facts["panel"], LIVE)
        self.assertEqual(cli, 1)

    # ---- the scripts that run on tables.xml
    def test_the_candidate_carries_one_generated_panel_marker(self) -> None:
        self.assertTrue(tables.generated_panel(self.le))
        self.assertFalse([el for el in item_elements(self.items) if el.get("text") == tables.GENERATED_PANEL_MARKER])
        self.assertEqual(
            1, sum(lb.get("text") == tables.GENERATED_PANEL_MARKER for lb in self.root.iter("positionablelabel"))
        )

    # ---- the panel's own items (panel_items.json)
    def test_every_panel_item_once(self) -> None:
        want = Counter(B.canon(el) for el in item_elements(self.items))
        got = Counter()
        for el in self.le:
            if el.tag in B.panel_items.TAGS and el.get("x") is not None:
                c = copy.deepcopy(el)
                c.attrib.pop("x")
                c.attrib.pop("y")
                c.tail = None
                got[B.canon(c)] += 1
        self.assertEqual(want - got, Counter())  # each item there, attributes as the file has them
        self.assertEqual(len(item_elements(self.items)), 13)  # West Yard in, the helix and Neville Island West out
        self.assertEqual(self.P.items["count"], 13)

    def test_what_panel_status_and_signal_coordinator_look_up(self) -> None:
        for tag, names in STATUS.items():
            attr = "sensor" if tag == "sensoricon" else "signalhead"
            got = Counter(i.get(attr) for i in self.le.findall(tag) if i.get(attr) in names)
            self.assertEqual(set(got), names)
            self.assertEqual(set(got.values()), {1})
        texts = {lb.get("text") for lb in self.le.findall("positionablelabel")}
        self.assertLessEqual({"LCOS", "Turnouts", "Signals", "Track Power", "HART RAILROAD"}, texts)
        self.assertNotIn("Neville Island", texts)
        bcis = Counter(i.get("blockcontents") for i in self.le.findall("BlockContentsIcon"))
        self.assertEqual(set(bcis.values()), {1})  # one block contents icon per block
        # but the optional ones with no clean spot (logged): the lower level's Track 31-33 with the fold on Main West
        # (2026-12-28; Track 29-31 at candidate C1's grid, 2026-11-21; Track 27-29 and 31-33 at the 1920 x 1032
        # window's grid before it, 11-13 and 13-15 at 1900 x 1140)
        self.assertEqual(self.lower_level - set(bcis), {"Track 31-33"})
        self.assertLessEqual(self.lower_level - set(bcis), optional_lower_level())
        # the lamps and station clusters are parked: only the status cluster's sensor icons are on the panel
        self.assertEqual({i.get("sensor") for i in self.le.findall("sensoricon")}, STATUS["sensoricon"])

    def test_generated_labels(self) -> None:
        texts = Counter(lb.get("text") for lb in self.le.findall("positionablelabel"))
        prefix = page_prefs()["le_labels"]["switch_prefix"]
        for n in B.lower_level_switches():
            self.assertEqual(texts[f"{prefix}{n}"], 1, f"switch {n}: one number")
        self.assertIn("S-R", texts)
        self.assertNotIn("Track S-R", texts)
        lower = Counter(t.lower() for t in texts if t)
        for caption in ("Brick", "Plane", "South Yard", "Princess"):
            with self.subTest(caption=caption):
                self.assertGreaterEqual(lower[caption.lower()], 1)  # the plugin's station caption

    def test_the_run_reports_the_panel_items(self) -> None:
        with mock.patch.object(B, "build", return_value=(self.data, self.P, self.names, self.bands)) as built:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(B.main([]), 0)
        built.assert_called_with(as_live=True)  # on the generator's base, never a tables file
        self.assertIn("nothing written", out.getvalue())
        self.assertIn("  panel items: 13 elements from", out.getvalue())
        self.assertIn("panel 'HART Railroad'", out.getvalue())

    def test_the_viewing_trials_are_retired(self) -> None:
        """build() without as_live (the retired viewing trials) stops; the trial cut-over copies, their options, the
        staging guard and the lower level drawn alone (LEVELS, --levels) are retired too."""
        with self.assertRaisesRegex(B.BuildError, "retired.*as_live"):
            B.build()
        for name in (
            "LEVELS",
            "TRIAL",
            "TRIAL_STAGING",
            "TRIAL_LE_LABELS",
            "PANEL_NAME",
            "CUTOVER",
            "CUTOVER_STAGING",
            "default_out",
            "staging_out",
            "live_target",
            "APPROVED",
            "check_approved",
            "check_staging_unchanged",
        ):
            self.assertFalse(hasattr(B, name), name)
        for argv in (
            ["--as-live"],
            ["--check"],
            ["--out", "x.xml"],
            ["--approve-staging"],
            ["--review"],
            ["--levels", "staging"],
        ):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                B.main(argv)


def three_levels():
    """(tables bytes, Panel, names, bands) of the three-level build (levels all), built once for every test module
    (test_build_layout_le.built)."""
    return T.built()


class ThreeLevels(unittest.TestCase):
    """The lower level at the page's grid, with main and upper drawn below it, on internal turnouts and blocks under
    the device map's names."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.data, cls.P, cls.names, cls.bands = three_levels()
        cls.root = tables.loads(cls.data).root
        cls.le = tables.layout_editor(cls.root, LIVE)
        cls.device = B.device_names()

    def test_staging_is_joined_at_the_helix(self) -> None:
        # The helix-join release: the helix bumpers become anchors, their tracks run on
        self.assertTrue([j for (b, j) in self.P.join_ends if b == 0])  # the helix joins reach the lower level
        self.assertEqual(self.names[lower_level_key(self.bands)]["joins"], "other")  # the build joins the helix
        self.assertEqual(sum(1 for s in self.le.findall("tracksegment") if s.get("hidden") == "yes"), 3)
        self.assertEqual(self.P.scale, B.grid(page_prefs(), B.plugin()[1])[0])

    def test_the_panel_has_the_windows_shape(self) -> None:
        w, h = int(self.le.get("panelwidth")), int(self.le.get("panelheight"))
        want = (T.le_window()[0] - 18) / (T.le_window()[1] - 60)
        self.assertLessEqual(abs(w / h / want - 1), stretch()[1])
        self.assertEqual((self.le.get("windowwidth"), self.le.get("windowheight")), tuple(map(str, T.le_window())))
        with self.assertRaisesRegex(B.plugin()[2].SchematicError, r"set le_stretch's factor to about \d\.\d+"):
            B.plugin()[1].check_stretch((1984, 1505), T.le_window(), page_prefs())

    def test_the_compass_rose_beside_the_status_cluster_and_the_plain_backdrop(self) -> None:
        urls = [el.find("icon").get("url") for el in self.le.iter("positionablelabel") if el.find("icon") is not None]
        self.assertEqual(
            sorted(u for u in urls if "hart_panel" in u),
            ["preference:resources/misc/hart_panel_bg_plain.jpg", "preference:resources/misc/hart_panel_compass.png"],
        )
        for name in ("hart_panel_bg_plain.jpg", "hart_panel_compass.png"):
            self.assertTrue((T.ROOT / "jmri/resources/misc" / name).exists(), name)
        rose = next(
            el
            for el in self.le.iter("positionablelabel")
            if el.find("icon") is not None and el.find("icon").get("url").endswith("hart_panel_compass.png")
        )
        caption = next(el for el in self.le.iter("positionablelabel") if el.get("text") == "Track Power")
        compass = next(it for it in B.panel_items.load(B.PANEL_ITEMS)["items"] if it["id"] == "compass")
        self.assertEqual(int(rose.get("x")) + compass["size"][0] + 10, int(caption.get("x")))  # 10 px left of them
        # the backdrop is panel_items.json's: the plain picture, at the panel's corner
        backdrop = next(it for it in B.panel_items.load(B.PANEL_ITEMS)["items"] if it["id"] == "backdrop")
        self.assertIn("hart_panel_bg_plain.jpg", backdrop["xml"])
        self.assertEqual(backdrop["anchor"]["to"], "origin")

    def test_the_status_cluster_stands_between_staging_and_main(self) -> None:
        def box(el):
            return int(el.get("x")), int(el.get("y"))

        status = {"LCOS", "Turnouts", "Signals", "Track Power", "Bridge HBLOOP", "SML Mode", "IH9990"}
        rows = {}
        for el in self.le:
            name = el.get("text") if el.tag == "positionablelabel" else (el.get("sensor") or el.get("signalhead"))
            if el.get("level") == "10" and name in status:
                rows.setdefault(el.tag == "positionablelabel", []).append(el)
        captions, lamps = rows[True], rows[False]
        self.assertEqual((len(captions), len(lamps)), (4, 4))
        # right edges in one line as JMRI draws Dialog on the Pi (pi_dialog), 4 px left of the lamps
        rights = {box(c)[0] + B.panel_items.pi_dialog.width(c.get("text"), 12) for c in captions}
        self.assertEqual(len(rights), 1)  # right-justified ...
        self.assertTrue(all(c.get("justification") == "right" for c in captions))
        self.assertEqual(len({box(l)[0] for l in lamps}), 1)  # ... lamps in a column beside them
        self.assertEqual(min(box(l)[0] for l in lamps) - rights.pop(), 4)
        right = max(box(l)[0] + 21 for l in lamps)  # the lamps' right edge: by the lower level's drawn right edge
        frame = {self.P.name(o["ident"]) for o in self.P.segments + self.P.turnouts if o["band"] == 0}
        whole, _blocks = B.panel_items.drawn_boxes(self.le, B.plugin()[1], B.slots_module(), frame_idents=frame)
        self.assertGreater(right, whole[2])
        self.assertLessEqual(right, whole[2] + 80)
        lower_level_low = self.P.band_boxes[0][3]
        main_title = next(lb for lb in self.P.labels if lb["text"] == "MAIN LEVEL")
        for el in captions + lamps:
            self.assertGreater(box(el)[1], lower_level_low - 40)  # in the gap ...
            self.assertLess(box(el)[1] + 20, main_title["box"][1])  # ... above the main level

    def test_the_gaps_between_levels_are_as_small_as_is_clean(self) -> None:
        self.assertEqual(len(self.P.gaps), 2)
        boxes = self.P.band_boxes
        for i, gap in enumerate(self.P.gaps):
            self.assertAlmostEqual(boxes[i + 1][1] - boxes[i][3], gap)
        titles = [lb for lb in self.P.labels if lb.get("kind") == "title"][1:]
        extent = B.plugin()[1].extent
        lows = [max(extent(self.P, 0)[3], self.P.items["bottom"]), extent(self.P, 1)[3]]
        room = page_prefs().get(
            "le_title_room", {}
        )  # a band's title that much lower again (preferences.json, le_title_room)
        for (title, low), below in zip(zip(titles, lows), ("Main", "Coke")):
            self.assertAlmostEqual(
                title["box"][1] - low, page_prefs()["le_title_clear"] + room.get(below, 0), delta=1.0
            )

    def test_owner_layout_rules_of_2026_11_16(self) -> None:
        import math

        angles = [a for _t, _b, o in B.schematic()[0] for a in (o.get("le_crossover_angle") or {}).values()]
        self.assertEqual(set(angles), {45})
        # every crossover at its level's angle, or as near as its track allows (the plugin logs those: no room, or
        # its crossover rounded to whole pixels past its room, 243 since schematic-maps 0.1.42)
        limited = {
            re.search(r"switch (\d+)", line).group(1)
            for line in self.P.log
            if "crossover" in line and ("no room for" in line or "rounded to whole pixels" in line)
        }
        for t in self.le.findall("layoutturnout"):
            if "XOVER" not in t.get("type"):
                continue
            p = {L: (float(t.get("x" + L.lower())), float(t.get("y" + L.lower()))) for L in "ABCD"}
            if t.get("type") == "DOUBLE_XOVER":  # JMRI draws from 5/8 of the way from A to A-B's middle
                am = [p["A"][k] + 5 / 8 * ((p["A"][k] + p["B"][k]) / 2 - p["A"][k]) for k in (0, 1)]
                dx, dy = float(t.get("xcen")) - am[0], float(t.get("ycen")) - am[1]
            else:
                dx = (p["D"][0] + p["C"][0] - p["A"][0] - p["B"][0]) / 2
                dy = (p["D"][1] + p["C"][1] - p["A"][1] - p["B"][1]) / 2
            angle = math.degrees(math.atan2(abs(dy), abs(dx)))
            number = re.sub(r"\D", "", t.get("turnoutname") or "")
            with self.subTest(crossover=t.get("turnoutname")):
                if number in limited:
                    self.assertGreater(angle, min(angles) - 0.5)
                else:
                    # whole pixels (JMRI rebuilds the points exactly): within half a degree of its level's angle
                    self.assertTrue(any(abs(angle - a) <= 0.5 for a in angles), angle)
        # South Yard's names on one centre x
        jt = importlib.import_module("schematic.jmri_text")
        yard = [el for el in self.le.iter("positionablelabel") if el.get("text") in SOUTH_YARD]
        self.assertEqual(sorted(el.get("text") for el in yard), sorted(SOUTH_YARD))  # every name drawn, once
        centres = {round(int(el.get("x")) + jt.width(el.get("text"), int(el.get("size")), False) / 2) for el in yard}
        self.assertLessEqual(max(centres) - min(centres), 1, centres)
        # the engine house's buttons step alike; West Yard opens the other way since the fold on Main West
        # (2026-12-28), so W-2's button stands east of W-1's: read from the parked station clusters (the
        # lower level's le_labels extra_steps and extra_follow place them again when the Dispatcher System is
        # unparked and its clusters go back to the plugin as extras)
        parked_items = B.panel_items.load(PARKED_LAMPS)
        frame = {self.P.name(o["ident"]) for o in self.P.segments + self.P.turnouts if o["band"] == 0}
        whole, blocks = B.panel_items.drawn_boxes(self.le, B.plugin()[1], B.slots_module(), frame_idents=frame)
        at = {}
        for it in parked_items["items"]:
            el = ET.fromstring(it["xml"])
            if (el.get("sensor") or "").startswith("MoveToTrack_"):
                at[el.get("sensor")] = B.panel_items.anchor_point(it["anchor"], whole, blocks, it["id"])
        button = lambda n: at[f"MoveToTrack_{n}_stored"]  # noqa: E731
        # (EH-1 is 36 in since 2026-11-18, longer than EH-2 and EH-3, so its button stands just west of its own
        # track's end, east of EH-2's; EH-2 and EH-3 still step one row apart)
        xs = [round(button(f"EH-{n}")[0]) for n in (1, 2, 3)]
        self.assertGreater(xs[0], xs[1])
        self.assertGreater(xs[1], xs[2])
        w1, w2 = button("W-1"), button("W-2")
        self.assertGreater(w2[0], w1[0])
        # the title is HART RAILROAD (panel_items.json), not the hand-drawn panel's Neville Island
        texts = {el.get("text") for el in self.le.iter("positionablelabel")}
        self.assertIn("HART RAILROAD", texts)
        self.assertNotIn("Neville Island", texts)
        self.assertEqual(self.P.extra_x, {})  # no caller's items: the station clusters are parked

    def test_owner_layout_rules_of_2026_11_16_second_round(self) -> None:
        xo = {t.get("turnoutname"): t for t in self.le.findall("layoutturnout") if "XOVER" in t.get("type")}
        # SW-101 once: a switch's number is drawn once
        self.assertEqual(sum(el.get("text") == "SW-101" for el in self.le.iter("positionablelabel")), 1)
        # the OS lamps are parked with the Dispatcher System: none on the panel, and the parked
        # file keeps one for every half of a single crossover, each anchored to its half's own OS block
        self.assertFalse([el for el in self.le.iter("sensoricon") if (el.get("sensor") or "").startswith("BS ")])
        lamps = {
            it["anchor"]["block"] for it in B.panel_items.load(PARKED_LAMPS)["items"] if it["id"].startswith("lamp ")
        }
        for name in ("Switch 7", "Switch 23", "Switch 35"):
            t = xo[name]
            self.assertLessEqual({t.get("blockname"), t.get("blockcname")}, lamps, name)
        # the lower level from Plane to East End drawn two columns west (its le_shift): on the Layout Editor bands only,
        # applied by the plugin; every other track keeps its length
        raw = B.schematic()[0]
        drawn = B.plugin()[1].drawn_bands(raw, page_prefs())
        shift = raw[0][2]["le_shift"]["Lower"]
        self.assertEqual([(e["from"], e["to"], e["columns"]) for e in shift], [("5", "33", -2)])
        moved = {n for n in raw[0][1]["x"] if drawn[0][1]["x"][n] != raw[0][1]["x"][n]}
        self.assertTrue(moved)
        self.assertEqual({drawn[0][1]["x"][n] - raw[0][1]["x"][n] for n in moved}, {-2})
        changed = [
            (i, sid)
            for i, ((_t, b0, _o), (_u, b1, _p)) in enumerate(zip(raw, drawn))
            for sid in b0["need"]
            if b0["need"][sid] != b1["need"][sid]
        ]
        self.assertEqual(changed, [])

    def test_station_buttons_show_no_track_word(self) -> None:
        # parked with the Dispatcher System: none on the candidate, all 12 in the parked lamps file
        self.assertIn("dispatcher", B.PARKED)
        self.assertFalse([el for el in self.le.iter("sensoricon") if (el.get("sensor") or "").startswith("Move")])
        buttons = [
            ET.fromstring(it["xml"]) for it in B.panel_items.load(PARKED_LAMPS)["items"] if "MoveTo" in it["xml"]
        ]
        self.assertEqual(len(buttons), 12)
        for el in buttons:
            for e in [el] + [c for c in el if c.tag.endswith("Text")]:
                self.assertFalse((e.get("text") or "").startswith("Track "), el.get("sensor"))
        self.assertIn("EH-1", {el.get("text") for el in buttons})
        self.assertIn("MoveToTrack_EH-1_stored", {el.get("sensor") for el in buttons})  # the names keep it

    def test_main_and_upper_masts_and_no_sensors(self) -> None:
        """Main and upper: their masts (masts.csv), each in the slot JMRI resolves to its
        facing track and protected OS block (110LA and 110LB on Switch 109's normal and diverging legs), on virtual heads
        and masts signal_coordinator.py never enrols; no sensors."""
        level = {t["ident"] for t in self.P.turnouts if t["band"]} | {k for k, p in self.P.points.items() if p["band"]}
        rows = {r["mast"]: r for r in B.read_level_masts()}
        on_level = [m for m in self.P.masts if m["ident"] in level]
        self.assertEqual({m["mast"] for m in on_level}, set(rows))
        ix = B.slots_module().Index(self.le)
        turnouts = {self.P.name(t["ident"]): t for t in self.P.turnouts}
        for m in on_level:
            ident = self.P.name(m["ident"])
            f, pr = ix.blocks(m["kind"], ident, m["slot"])
            want = [rows[m["mast"]]["protects"]] if rows[m["mast"]]["protects"] else []  # a virtual mast: a bumper
            self.assertEqual((f, pr), (rows[m["mast"]]["facing"], want), m["mast"])
            if rows[m["mast"]]["leg"]:
                normal = "B" if turnouts[ident]["continuing"] == "2" else "C"
                self.assertEqual(m["slot"] == normal, rows[m["mast"]]["leg"] == "normal", m["mast"])
        slot = {m["mast"]: (self.P.name(m["ident"]), m["slot"]) for m in on_level}
        normal = "B" if turnouts[slot["Mast 110LA"][0]]["continuing"] == "2" else "C"
        self.assertEqual((slot["Mast 110LA"][1], slot["Mast 110LB"][1]), (normal, "BC".replace(normal, "")))
        self.assertEqual(
            {m: (rows[m]["facing"], rows[m]["protects"]) for m in ("Mast 110LA", "Mast 110LB")},
            {"Mast 110LA": ("Track 109-115", "OS Switch 109"), "Mast 110LB": ("Track 109-111", "OS Switch 109")},
        )
        heads = [h for h in self.root.find("signalheads") if T.is_new(h)]
        masts = [m for m in self.root.find("signalmasts") if T.is_new(m)]
        self.assertEqual((len(heads), len(masts)), (T.LEVEL_HEADS, T.LEVEL_MASTS))
        self.assertEqual({m.findtext("userName") for m in masts}, set(rows))

    def test_each_helix_track_is_one_block_through_its_join(self) -> None:
        # one block from the lower level up the helix: the join anchor is no block boundary, no mast stands
        # there, and the lower level block is bound to the device map's virtual sensor
        ix = B.slots_module().Index(self.le)
        for anchor, block in (("AGE1", "Track Helix Outer"), ("AGE2", "Track Helix Inner")):
            with self.subTest(anchor=anchor):
                pp = next(p for p in self.le.findall("positionablepoint") if p.get("ident") == anchor)
                self.assertFalse([k for k in pp.attrib if k.endswith("signalmast")])
                segs = {
                    s.get("blockname")
                    for s in self.le.findall("tracksegment")
                    if anchor in (s.get("connect1name"), s.get("connect2name"))
                }
                self.assertEqual(segs, {block})
        self.assertFalse([m for m in self.P.masts if m["mast"] in ("Mast 38RA", "Mast 40RA")])
        self.assertEqual(self.P.moved, [])
        lbs = {tables.user_name(lb): lb.get("occupancysensor") for lb in tables.layout_blocks(self.root)}
        self.assertEqual((lbs["Track Helix Outer"], lbs["Track Helix Inner"]), ("BS Helix Outer", "BS Helix Inner"))
        del ix

    def test_one_block_contents_icon_per_block_on_every_level(self) -> None:
        icons = Counter(el.get("blockcontents") for el in self.le.iter("BlockContentsIcon"))
        # every block but those the levels' optional_block_contents let go when no clean spot is left (logged)
        optional = {b for v in page_prefs()["le_band_labels"].values() for b in v.get("optional_block_contents", [])}
        optional |= optional_lower_level()
        left_out = optional - set(icons)
        skipped = {re.search(r"block contents of (.+?): no clean spot", m).group(1) for m in self.P.bcis_skipped}
        self.assertEqual(skipped, left_out)
        self.assertEqual(len(skipped), len(self.P.bcis_skipped))
        self.assertEqual(set(icons) | left_out, T.used_blocks(self.le))
        self.assertEqual(set(icons.values()), {1})
        lower_level = {b["block"] for b in self.P.bcis if b["band"] == 0}
        self.assertEqual(len(lower_level), 58)  # 45 blocks and 14 parts, less 29-31 (C1)
        size = {el.get("blockcontents"): el.get("size") for el in self.le.iter("BlockContentsIcon")}
        self.assertEqual({size[b] for b in lower_level}, {"11"})  # candidate C1
        # each level's icons at that level's own size (a level with the wrong size must not hide behind another's)
        per_level = defaultdict(set)
        for b in self.P.bcis:
            per_level[B.band_key(self.bands[b["band"]][0])].add(b["block"])
        wanted = page_prefs()["le_band_labels"]
        for key, entry in wanted.items():
            self.assertTrue(per_level[key], key)
            self.assertEqual({size[b] for b in per_level[key]}, {str(entry["block_contents_size"])}, key)
        self.assertEqual(set(per_level) - set(wanted), {"Lower"})
        self.assertEqual(per_level["Lower"], lower_level)  # no block's icon moved between the levels
        self.assertEqual(set().union(*per_level.values()) - lower_level, set(size) - lower_level)

    def test_switch_numbers_and_track_names(self) -> None:
        labels = [el for el in self.le.iter("positionablelabel") if el.get("text")]
        numbers = {el.get("text"): el.get("size") for el in labels if el.get("text").startswith("SW-")}
        # a single crossover reads by its number, as a plain turnout does
        self.assertLessEqual({"SW-7", "SW-35", "SW-101", "SW-127", "SW-145"}, set(numbers))
        self.assertEqual([t for t in numbers if not re.fullmatch(r"SW-\d+", t)], [])  # no half's letter
        self.assertEqual(set(numbers.values()), {"12"})  # candidate C1: SW- kept, 12 px (2026-11-21)
        names = {lb["text"] for lb in self.P.labels if lb.get("kind") == "name" and lb["band"]}
        tracks = {v.removeprefix("Track ") for v in self.device.values() if v.startswith("Track ")}
        self.assertTrue(names)
        self.assertLessEqual(names, tracks)
        self.assertEqual(len(self.P.names_skipped), len([x for x in self.P.log if "names_last: left out" in x]))

    def test_audit_and_facts_on_the_candidate(self) -> None:
        facts = load_module("check_layout_facts", T.ROOT / "jmri/build/schematic/check_layout_facts.py")
        # the tables as build_tables.py writes them: the build with its band panels (band_panels.add)
        bands_mod = importlib.import_module("band_panels")
        doc = tables.loads(self.data)
        bands_mod.add(doc.root, self.P, self.bands, B.plugin()[1].CHROME)
        data = doc.tobytes()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tables.xml"
            path.write_bytes(data)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(AUDIT.main(["--tables", str(path)]), 0)  # --strict waits for Stage 1
                self.assertEqual(facts.main(["--tables", str(path)]), 0)
            self.assertEqual(path.read_bytes(), data)


class Rebuilt(unittest.TestCase):
    """The build is on the generator's base (hartlib.layout.tables_build.base: the template and the lower level beans of
    devices.csv, ADR-029), never on tables.xml, which is an output: the same base gives the same tables byte for
    byte, whose panel is the owner-approved one (le-panel)."""

    def test_built_on_the_generated_base(self) -> None:
        # why: T.built() is built on the base passed in, so the base must be the same bytes on each call
        self.assertEqual(B.base_tables(), T._stripped_bytes())
        data = three_levels()[0]
        approval = importlib.import_module("approval")  # the fingerprints (jmri/build/schematic is on the path)
        out = next(o for o in approval.OUTPUTS if o.key == "le-panel")
        want = approval.parse_fingerprint(out.approved.read_text(encoding="utf-8"), out.key, out.kind)
        got = approval.fingerprint(tables.layout_editor(tables.loads(data).root, LIVE), out.kind, out.drop_attrs)
        self.assertIsNone(approval.compare(want, got))
        # the cached build ran with tables.xml out of reach
        with T.no_tables_file(), self.assertRaises(OSError):
            tables.read(paths.REPO_TABLES_XML)

    def test_a_base_with_a_panel_is_refused(self) -> None:
        doc = tables.loads(B.base_tables())
        ET.SubElement(doc.root, "LayoutEditor", {"name": LIVE})
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(B.BuildError, "holds a Layout Editor"):
            B.build(as_live=True, base_data=doc.tobytes())

    def test_a_bad_base_stops_naming_the_file(self) -> None:
        err = B.tables_build.TablesBuildError("the device master: x")
        with mock.patch.object(B.tables_build, "base", side_effect=err):
            with self.assertRaisesRegex(B.BuildError, "tables base: the device master: x"):
                B.base_tables()


class BuilderErrors(unittest.TestCase):
    """The cut-over helpers stop with BuildError, naming what is at fault."""

    def test_generated_audit_needs_a_candidate(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(AUDIT.main(["--generated"]), 2)
        self.assertIn("--tables", out.getvalue())


class RetiredYardLadder(unittest.TestCase):
    TABLES = """<layout-config>
  <turnouts class="t">
    <turnout><systemName>IT:HART:YL:L1</systemName></turnout>
    <turnout><systemName>M2T308</systemName></turnout>
  </turnouts>
  <routes class="r">
    <route controlTurnout="IT:HART:YL:L1"><systemName>IO:AUTO:0201</systemName>
      <routeOutputTurnout systemName="M2T308" state="CLOSED" /></route>
    <route controlTurnout="IT:OTHER"><systemName>IO:AUTO:0300</systemName>
      <routeOutputTurnout systemName="IT:HART:YL:L2" state="CLOSED" /></route>
    <route controlTurnout="IT:KEEP"><systemName>IO:AUTO:0400</systemName></route>
  </routes>
</layout-config>"""

    def test_the_yard_ladder_turnouts_and_their_routes_go(self) -> None:
        root = ET.fromstring(self.TABLES)
        self.assertEqual(B.retire_yard_ladder(root), 3)
        self.assertEqual([t.findtext("systemName") for t in root.iter("turnout")], ["M2T308"])
        self.assertEqual([r.findtext("systemName") for r in root.iter("route")], ["IO:AUTO:0400"])

    def test_another_reference_left_stops(self) -> None:
        root = ET.fromstring(self.TABLES.replace("IT:KEEP", 'IT:KEEP" comment="IT:HART:YL:L3'))
        root.find("routes/route[3]").set("note", "IT:HART:YL:L3")
        with self.assertRaisesRegex(B.BuildError, "yard ladder"):
            B.retire_yard_ladder(root)

    def test_the_released_tables_hold_none(self) -> None:
        self.assertNotIn(B.RETIRED_TURNOUT_PREFIX, Path(B.paths.REPO_TABLES_XML).read_text(encoding="utf-8"))

    def test_a_reference_by_user_name_stops(self) -> None:
        root = ET.fromstring(
            self.TABLES.replace(
                "<systemName>IT:HART:YL:L1</systemName>",
                "<systemName>IT:HART:YL:L1</systemName><userName>Ladder L1</userName>",
            )
        )
        root.find("routes/route[3]").set("note", "Ladder L1")
        with self.assertRaisesRegex(B.BuildError, "yard ladder"):
            B.retire_yard_ladder(root)


if __name__ == "__main__":
    unittest.main()
