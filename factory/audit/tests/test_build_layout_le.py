"""build_layout_le.py: the three-level build, drawn like the schematic, on the generator's
base (hartlib.layout.tables_build.base: the template and every level's beans of devices.csv; ADR-029, naming-layers step 11). The all-levels viewing trial these tests once read
(tables_layout.xml) is retired; its behaviour checks read the candidate, which test_le_cutover.py
and test_le_mast_parity.py share."""

from __future__ import annotations

import contextlib
import functools
import importlib
import importlib.util
import io
import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import level_devices  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402
from le_build_fixtures import (  # noqa: E402
    AUDIT,
    B,
    LEVEL_BLOCKS,
    LEVEL_HEADS,
    LEVEL_MASTS,
    LEVEL_SENSORS,
    RENDER,
    ROOT,
    anchor_panel,
)
from repo_template import load_module  # noqa: E402


def staging_key(bands) -> str:
    """The plugin's key of the staging band, found by its level (build_layout_le.base_band), as build() keys its
    names."""
    return B.band_key(bands[B.base_band(bands)][0])


LIVE_PANEL = "HART Railroad"
HELIX_BLOCKS = {"Track Helix Outer", "Track Helix Inner"}  # the helix tracks: staging's beans, bound by the build


@functools.cache
def _stripped_bytes() -> bytes:
    return B.base_tables()


def stripped() -> ET.Element:
    """A fresh copy of the tables the build draws on: the generator's base (B.base_tables)."""
    return tables.loads(_stripped_bytes()).root


LEVEL_NAMES = B.level_bean_names()  # the system names of the beans the main and upper rows give


def is_new(el) -> bool:
    """A main or upper bean (a bean a main or upper row of the device master gives: le_tables.level_bean_names), which
    the base holds since naming-layers step 11; the generated panel is never one."""
    return el.tag != "LayoutEditor" and B.is_level_bean(el, LEVEL_NAMES)


def is_new_name(name) -> bool:
    """A main or upper level turnout name (Switch 101 to 245)."""
    return bool(re.fullmatch(r"Switch [12]\d\d", name or ""))


def used_blocks(le) -> set:
    out = {s.get("blockname") for s in le.findall("tracksegment")}
    for t in le.findall("layoutturnout"):
        out |= {t.get(a) for a in ("blockname", "blockbname", "blockcname", "blockdname") if t.get(a)}
    return out


def closed_block(facts: dict) -> dict:
    """{turnout name: block of the track on its closed route} for each plain turnout (`facts`: turnout facts, from
    B.turnout_facts(panel))."""
    out = {}
    for t in facts.values():
        if "XOVER" not in t["type"]:
            out[t["name"]] = t["legs"]["B" if t["continuing"] == "2" else "C"]
    return out


def crossover_legs(facts: dict) -> dict:
    """{turnout name: (type, sorted (leg block, block of the track on that leg))} for each crossover."""
    out = {}
    for t in facts.values():
        if "XOVER" in t["type"] and t["type"] != "DOUBLE_XOVER":
            own = t["blocks"][0]
            pairs = sorted(((own if i == 0 else t["blocks"][i] or own), t["legs"][leg]) for i, leg in enumerate("ABCD"))
            out[t["name"]] = (t["type"], pairs)
    return out


@contextlib.contextmanager
def no_tables_file():  # why: tables.xml is an output (ADR-029); a build that opened it fails here
    gone = Path("/no/such/tables.xml")
    with mock.patch.object(B.paths, "TABLES_XML", gone), mock.patch.object(B.paths, "REPO_TABLES_XML", gone):
        yield


def plugin_cache():
    return importlib.import_module("le_common").plugin_module("cache")


@functools.cache
def built():
    """(tables bytes, Panel, names, bands) of the three-level build (as build_tables.py builds it; the approval
    fingerprint is its own test, test_le_cutover.py), once per process, with the plugin's cache on (KeyedPanels)."""
    cache = plugin_cache()
    with (
        no_tables_file(),
        B.pd.cache_on(),
        mock.patch.object(B.sdm, "load", wraps=B.sdm.load) as load,
        mock.patch.object(B.plugin()[1], "panel", wraps=B.plugin()[1].panel) as panel,
        mock.patch.object(cache, "memo", wraps=cache.memo) as memo,
        contextlib.redirect_stdout(io.StringIO()),
    ):
        CACHE_FOLDERS.append(cache.folder())
        out = B.build(as_live=True, base_data=_stripped_bytes())
    STAGING_MAP_LOADS.append(load.call_count)
    PANEL_DRAWS.append([(c.kwargs.get("gap"), c.kwargs.get("band_bottoms")) for c in panel.call_args_list])
    PANEL_KEYS.extend(c.args for c in memo.call_args_list if c.args[0] == "le-panel")
    return out


STAGING_MAP_LOADS: list = []  # sdm.load calls in the one cached build above
PANEL_DRAWS: list = []
CACHE_FOLDERS: list = []
PANEL_KEYS: list = []


@functools.cache
def le_window() -> tuple:
    """(width, height): the window the panels open in, the page's le_window (derived from preferences.json[main_upper]
    host_screen by publish_draft.solved_sheet), read by the plugin as the build reads it."""
    return B.plugin()[1].window(B.schematic()[1])


class Built(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data, cls.P, cls.names, cls.bands = built()
        cls.root = tables.loads(cls.data).root
        cls.live = stripped()  # the tables the build draws on
        cls.le = tables.layout_editor(cls.root, LIVE_PANEL)  # the generated panel, under the live name
        cls.live_le = tables.layout_editor(tables.read(paths.REPO_TABLES_XML), LIVE_PANEL)  # the live generated one
        cls.items = {el.get("ident"): el for el in tables.elements(cls.le) if el.get("ident")}

    def test_the_build_returns_its_parts_by_name(self) -> None:
        out = built()
        self.assertIsInstance(out, B.LeBuild)
        data, P, names, bands = out
        self.assertIsInstance(out.data, bytes)
        self.assertIs(out.panel, P)
        self.assertEqual(set(out.names), {B.band_key(t) for t, _b, _o in bands})
        self.assertEqual((out.data, out.names, out.bands), (data, names, bands))

    def test_the_staging_device_map_is_read_once_and_staging_is_not_drawn_alone(self) -> None:
        self.assertEqual(STAGING_MAP_LOADS, [1])
        self.assertFalse(hasattr(self.P, "staging_fit"))

    def test_the_panel_is_drawn_once_at_the_pinned_gaps(self) -> None:
        # why: preferences.json's le_gaps fix the gaps between the levels, so one drawing at them holds
        (draws,) = PANEL_DRAWS
        prefs = json.loads((paths.LAYOUT_DATA / "schematic/preferences.json").read_text(encoding="utf-8"))
        self.assertEqual(len(draws), 1)
        gap, band_bottoms = draws[0]
        self.assertEqual(gap, prefs["main_upper"][B.GAPS_KEY])
        self.assertIsNone(band_bottoms)

    # ---- staging is the live railroad
    def test_every_staging_switch_and_block_is_on_the_new_panel(self) -> None:
        staging = B.staging_switches()
        new_idents = {t.get("ident") for t in self.le.findall("layoutturnout")}
        self.assertEqual(len(staging), 20)
        self.assertLessEqual({sw.le_ident for sw in staging.values()}, new_idents)
        blocks = set(self.names[staging_key(self.bands)]["os"].values()) | {
            b for v in self.names[staging_key(self.bands)]["blocks"].values() for b in v
        }
        self.assertLessEqual(blocks, used_blocks(self.le))

    def test_closed_routes_and_crossovers_match_the_live_panel(self) -> None:
        # staging's turnouts as the live generated panel in tables.xml has them (switches.csv decides the closed
        # leg when the build draws them: staging_device_map.normal_legs)
        facts, live_facts = B.turnout_facts(self.le), B.turnout_facts(self.live_le)
        live = {n: b for n, b in closed_block(live_facts).items() if not is_new_name(n)}
        self.assertEqual(len(live), 17)
        new = closed_block(facts)
        for name, block in live.items():
            self.assertEqual(new[name], block, name)
        live_x = {n: v for n, v in crossover_legs(live_facts).items() if not is_new_name(n)}
        new_x = crossover_legs(facts)
        self.assertEqual(sorted(live_x), ["Switch 23", "Switch 35", "Switch 7"])
        for name, legs in live_x.items():
            self.assertEqual(new_x[name], legs, name)

    def test_no_staging_object_is_created(self) -> None:
        for t in tables.turnouts(self.root):
            if is_new(t):
                self.assertTrue(re.fullmatch(r"Switch [12]\d\d", tables.user_name(t)), tables.user_name(t))
        live_lb = {tables.user_name(b) for b in tables.layout_blocks(self.live)}
        staging = set(self.names[staging_key(self.bands)]["os"].values()) | {
            b for v in self.names[staging_key(self.bands)]["blocks"].values() for b in v
        }
        self.assertLessEqual(staging, live_lb)

    # ---- main and upper: the device map's names (the main and upper rows of devices.csv)
    def test_main_and_upper_device_map_names(self) -> None:
        device = B.device_names()
        new_t = [tables.user_name(t) for t in tables.turnouts(self.root) if is_new(t)]
        self.assertEqual(len(new_t), 39)  # one turnout per crossover (101A and 101B are Switch 101)
        self.assertEqual(set(new_t), {v for k, v in device.items() if k.startswith("Switch ")})
        self.assertIn("Switch 223", new_t)  # its trial name's mark dropped
        self.assertIn("Switch 225", new_t)  # the double crossover
        new_lb = {tables.user_name(b) for b in tables.layout_blocks(self.root) if is_new(b)}
        self.assertEqual(len(new_lb), LEVEL_BLOCKS)  # the 107 Loop's two halves and 225's four corners
        self.assertEqual(new_lb, {v for k, v in device.items() if not k.startswith("Switch ")} - HELIX_BLOCKS)
        self.assertIn("OS Switch 131", new_lb)  # connector A joins 131A and 131B: their OS block
        self.assertNotIn(
            "Track Helix Inner", new_lb
        )  # the placeholder Track 131BB-helix: staging's block, not a new one
        self.assertFalse({b for b in new_lb if re.search(r"\be\d+", b)})
        dx = [t for t in self.le.findall("layoutturnout") if t.get("type") == "DOUBLE_XOVER"]
        self.assertEqual([t.get("turnoutname") for t in dx], ["Switch 225"])
        # a crossover's halves on one level are one single crossover; the helix-top 127 and 131 stand on two
        # levels, so each is two Layout Editor turnouts on one turnout, 101 and 103 (one three-way part in the
        # plan, drawn tight and split by the plugin's rule) are each two plain turnouts on one turnout, and so are
        # 121 and 125, whose halves the plan joins leg C to leg B (2026-11-19)
        xo = Counter(
            t.get("turnoutname")
            for t in self.le.findall("layoutturnout")
            if t.get("type") in ("RH_XOVER", "LH_XOVER") and is_new_name(t.get("turnoutname"))
        )
        self.assertEqual(set(xo), {f"Switch {n}" for n in (119, 211, 217, 221, 243, 245)})
        twice = Counter(t.get("turnoutname") for t in self.le.findall("layoutturnout"))
        self.assertEqual(
            {n for n, c in twice.items() if c > 1},
            {"Switch 101", "Switch 103", "Switch 121", "Switch 125", "Switch 127", "Switch 131"},
        )
        # 121 and 125: the half the plan joins by its leg B is closed on its leg C, so the one turnout closed puts
        # both halves on their through tracks and thrown on the diagonal between them
        for name in ("Switch 121", "Switch 125"):
            with self.subTest(turnout=name):
                halves = [t for t in self.le.findall("layoutturnout") if t.get("turnoutname") == name]
                self.assertEqual(len(halves), 2)
                legs = [{t.get(f"connect{p}name"): p for p in "bc"} for t in halves]
                diagonal = set(legs[0]) & set(legs[1])
                self.assertEqual(len(diagonal), 1)
                for t, by_track in zip(halves, legs):
                    thrown = "c" if t.get("continuing") == "2" else "b"
                    self.assertEqual(by_track[next(iter(diagonal))], thrown, t.get("ident"))

    def test_every_main_and_upper_block_reports_its_virtual_sensor(self) -> None:
        """Each main and upper block, and its layout block, is bound by user name to its virtual occupancy sensor
        IS:HART:C3:B:<block key> (the device map's jmri_name), stored in the internal sensor section as staging's
        internal sensors are."""
        internal = next(s for s in self.root.findall("sensors") if "InternalSensorManager" in s.get("class"))
        sensors = {tables.user_name(s): tables.system_name(s) for s in internal.findall("sensor") if is_new(s)}
        self.assertEqual(len(sensors), LEVEL_SENSORS)  # the helix blocks' sensors too
        self.assertFalse([s for s in tables.sensors(self.root) if is_new(s) and s not in list(internal)])
        bd = level_devices
        from hartlib.layout import devices

        part_of = {r["user_name"]: r["part_of"] for _n, r in devices.part_lines(("2", "3"), B.DEVICE_MAP)}
        self.assertEqual(len(part_of), 25)  # the links: blocks of their own on their OS block's sensor
        for b in [b for b in tables.blocks(self.root) if is_new(b)]:
            name = part_of.get(tables.user_name(b), tables.user_name(b))
            with self.subTest(block=tables.user_name(b)):
                self.assertEqual(b.findtext("occupancysensor"), bd.occupancy_user(name))
                self.assertEqual(sensors[bd.occupancy_user(name)], bd.block_sensor(name))
                kids = [c.tag for c in b]
                self.assertEqual(kids[kids.index("permissive") + 1], "occupancysensor")
        for lb in [b for b in tables.layout_blocks(self.root) if is_new(b)]:
            name = part_of.get(tables.user_name(lb), tables.user_name(lb))
            self.assertEqual(lb.get("occupancysensor"), bd.occupancy_user(name))
            self.assertEqual(list(lb.attrib)[:2], ["systemName", "occupancysensor"])  # as staging's
        self.assertEqual(sensors["BS Switch 225b"], "IS:HART:C3:B:OS225b")
        self.assertEqual(sensors["BS 107 Loop 2"], "IS:HART:C3:B:107_Loop_2")
        self.assertNotIn("BS Switch 225", sensors)  # the middle of 225's X is a CATS desk block only

    def test_the_virtual_sensors_start_clear_and_only_they(self) -> None:
        """A LogixNG in the tables sets every main and upper virtual block sensor INACTIVE when they load, and no
        other sensor: in the candidate and in the released tables."""
        for label, root in (("candidate", self.root), ("released", tables.read(paths.TABLES_XML))):
            with self.subTest(tables=label):
                level = sorted(tables.system_name(s) for s in tables.sensors(root) if is_new(s))
                self.assertEqual(len(level), LEVEL_SENSORS)
                self.assertEqual(sorted(level_devices.clear_sensors(root)), level)
                acts = {e.findtext("systemName"): e for e in root.find("LogixNGDigitalActions")}
                for name in level_devices.clear_sensors(root):
                    a = acts[level_devices.clear_action(name)]
                    self.assertEqual((a.tag, a.findtext("state/enum")), ("ActionSensor", "Inactive"))
                lx = next(e for e in root.find("LogixNGs") if e.findtext("systemName") == level_devices.CLEAR_LOGIXNG)
                self.assertEqual(lx.get("enabled"), "yes")
                self.assertEqual(lx.findtext("ConditionalNGs/systemName"), level_devices.CLEAR_CONDITIONAL)
                cn = next(
                    e
                    for e in root.find("LogixNGConditionalNGs")
                    if e.findtext("systemName") == level_devices.CLEAR_CONDITIONAL
                )
                self.assertEqual((cn.get("enabled"), cn.get("executeAtStartup")), ("yes", None))  # runs at load
                self.assertEqual(cn.findtext("Socket/systemName"), level_devices.CLEAR_MANY)
                internal = next(s for s in root.findall("sensors") if "InternalSensorManager" in s.get("class"))
                self.assertEqual(internal.findtext("defaultInitialState"), "unknown")  # the other lamps unchanged

    def test_the_clear_logixng_reader_names_a_broken_action(self) -> None:
        root = tables.read(paths.TABLES_XML)
        acts = root.find("LogixNGDigitalActions")
        first = level_devices.clear_action(level_devices.clear_sensors(root)[0])
        acts.remove(next(e for e in acts if e.findtext("systemName") == first))
        with self.assertRaisesRegex(ValueError, f"socket A1 names {re.escape(first)}, which is not an ActionSensor"):
            level_devices.clear_sensors(root)

    def test_blocks_match_track(self) -> None:
        new_lb = {tables.user_name(b) for b in tables.layout_blocks(self.root) if is_new(b)}
        new_b = {tables.user_name(b) for b in tables.blocks(self.root, full=False) if is_new(b)}
        full_b = {tables.user_name(b) for b in tables.blocks(self.root) if is_new(b)}
        staging_lb = {tables.user_name(b) for b in tables.layout_blocks(self.live) if not is_new(b)}
        self.assertEqual(new_b, new_lb)
        self.assertEqual(full_b, new_lb)
        self.assertEqual(used_blocks(self.le) - staging_lb, new_lb)

    # ---- the panel
    def test_no_dangling_connection_names(self) -> None:
        for el in tables.elements(self.le):
            for attr in (
                "connect1name",
                "connect2name",
                "connectaname",
                "connectbname",
                "connectcname",
                "connectdname",
            ):
                name = el.get(attr)
                if name:
                    self.assertIn(name, self.items, f"{el.get('ident')} {attr}")
        for p in self.le.findall("positionablepoint"):
            if p.get("type") == "ANCHOR":
                self.assertTrue(p.get("connect1name") and p.get("connect2name"), p.get("ident"))
            else:
                self.assertEqual(p.get("type"), "END_BUMPER")

    def test_the_look(self) -> None:
        arcs = [s for s in self.le.findall("tracksegment") if s.get("arc") == "yes"]
        self.assertGreater(len(arcs), 30)
        self.assertTrue(all(s.get("circle") == "yes" and float(s.get("angle")) > 0 for s in arcs))
        # the two main-upper connector joins (Switches 127 and 131); and the two helix joins
        self.assertEqual(sum(1 for s in self.le.findall("tracksegment") if s.get("hidden") == "yes"), 4)
        self.assertEqual({s.get("mainline") for s in self.le.findall("tracksegment")}, {"yes", "no"})
        texts = {lb.get("text") for lb in self.le.findall("positionablelabel")}
        prefix = B.schematic()[1]["le_labels"]["switch_prefix"]  # the page's: as the label layer writes them
        self.assertTrue({"STAGING LEVEL", "MAIN LEVEL", "Main West", prefix + "39", prefix + "131A"} <= texts, texts)
        self.assertEqual(len(self.le.findall("layoutShape")), 8)  # four helix ends, four connector ends

    def test_no_track_sensors_and_every_mast_placed(self) -> None:
        # no Entry/Exit sensor (parked) and no track sensor icon: the only sensor icons are the status cluster's
        # (panel_items.json)
        for el in self.le.iter():
            self.assertNotIn(el.tag, ("sensorA", "sensorB", "sensorC", "sensorD"))
            for a in ("eastboundsensor", "westboundsensor"):
                self.assertIsNone(el.get(a))
        items = B.panel_items.load(B.PANEL_ITEMS)["items"]
        status = {
            ET.fromstring(m["xml"]).get("sensor")
            for it in items
            for m in (it.get("members") or [it])
            if ET.fromstring(m["xml"]).tag == "sensoricon"
        }
        self.assertTrue(status)
        self.assertEqual({el.get("sensor") for el in self.le.iter("sensoricon")}, status)
        self.assertEqual(B.base_band(self.bands), 0)  # staging, found by its level, is drawn first
        self.assertTrue(self.P.masts)
        # main and upper: their control-point masts (masts.csv), every one placed
        level = {m["mast"] for m in self.P.masts if m["band"] != 0}
        self.assertEqual(level, {r["mast"] for r in B.read_level_masts()})
        self.assertEqual(len(level), LEVEL_MASTS)

    # ---- size: the panel holds what it draws (the window: test_le_cutover.py, the panel scrolls)
    def test_everything_drawn_lies_on_the_panel(self) -> None:
        w, h = int(self.le.get("panelwidth")), int(self.le.get("panelheight"))
        self.assertEqual(le_window(), (1920, 1032))  # host_screen: the layout hosts' 1920 x 1080 less the taskbar
        # everything drawn lies on the panel: track, turnout legs, labels (at the width JMRI draws) and icons
        xs, ys = [], []
        for p in self.le.findall("positionablepoint"):
            xs.append(float(p.get("x")))
            ys.append(float(p.get("y")))
        for t in self.le.findall("layoutturnout"):
            for leg in "abcd":
                xs.append(float(t.get(f"x{leg}")))
                ys.append(float(t.get(f"y{leg}")))
        B.plugin()
        jt = importlib.import_module("schematic.jmri_text")
        for lb in self.le.findall("positionablelabel"):
            if lb.get("text") is None:  # an icon label (the backdrop): its corner on the panel
                xs.append(float(lb.get("x")))
                ys.append(float(lb.get("y")))
                continue
            x, y, size, bold = float(lb.get("x")), float(lb.get("y")), int(lb.get("size")), lb.get("style") == "1"
            xs += [x, x + jt.width(lb.get("text"), size, bold)]
            ys += [y, y + jt.height(size, bold)]
        for m in self.P.masts:
            x, y, bw, bh = m["box"]
            xs += [x, x + bw]
            ys += [y, y + bh]
        self.assertGreaterEqual(min(xs), 0)
        self.assertGreaterEqual(min(ys), 0)
        self.assertLessEqual(max(xs), w)
        self.assertLessEqual(max(ys), h)

    def test_the_grid_scale_keeps_label_fonts(self) -> None:
        _sheet, le_mod, _core = B.plugin()
        # the labels the plugin draws (the panel items, panel_items.json, carry their own sizes), as the panel has them
        sizes = {lb["size"] for lb in self.P.labels}
        drawn = {
            (lb.get("text"), int(lb.get("size")))
            for lb in self.le.findall("positionablelabel")
            if lb.get("text") is not None
        }
        self.assertLessEqual({(lb["text"], lb["size"]) for lb in self.P.labels}, drawn)
        # station names at the page's station_size (14), the rest at the drawing's own sizes
        station = B.schematic()[1]["le_labels"]["station_size"]
        number = B.schematic()[1]["le_labels"]["switch_size"]  # switch numbers at the page's size (C1: 12)
        unscaled = {
            le_mod.LABEL_SIZE,
            le_mod.LABEL_SIZE - 1,
            le_mod.LABEL_SIZE - 2,
            le_mod.NUMBER_SIZE,
            le_mod.TITLE_SIZE,
            station,
            number,
        }
        self.assertLessEqual(sizes, unscaled)
        self.assertEqual({lb["size"] for lb in self.P.labels if lb["kind"] == "station"}, {station})
        self.assertIn(le_mod.TITLE_SIZE, sizes)
        self.assertNotEqual(self.P.scale, (1.0, 1.0))  # the grid is scaled (le_stretch's factor across)

    # ---- the live file
    def test_the_build_adds_no_bean(self) -> None:
        """Every level's beans are the base's (naming-layers step 11): the three-level build is the base, parked and
        its yard ladder retired as the build does, but for the panel."""

        def no_panel(doc):
            """The tables without the panel, layout whitespace dropped (what is taken out leaves its own)."""
            panel = tables.layout_editor(doc.root, LIVE_PANEL)
            if panel is not None:
                doc.root.remove(panel)
            for el in doc.root.iter():
                el.text = None if el.text is not None and not el.text.strip() else el.text
                el.tail = None if el.tail is not None and not el.tail.strip() else el.tail
            return ET.tostring(doc.root)

        doc = tables.loads(self.data)
        # turnouts, blocks (2 passes) and layout blocks, their sensors, the startup LogixNG (LogixNG, ConditionalNG,
        # DigitalMany, an ActionSensor per block, an ActionTurnout per turnout), heads and masts
        objects = 39 + 3 * LEVEL_BLOCKS + LEVEL_SENSORS + 3 + LEVEL_SENSORS + 39 + LEVEL_HEADS + LEVEL_MASTS
        self.assertEqual(
            objects, sum(1 for sec in tables.elements(doc.root) for el in tables.elements(sec) if is_new(el))
        )
        base = tables.loads(_stripped_bytes())
        B.parked.split(base.root, B.PARKED)
        B.retire_yard_ladder(base.root)
        self.assertEqual(no_panel(doc), no_panel(base))

    def test_no_name_collisions(self) -> None:
        beans = tables.turnouts(self.root) + tables.blocks(self.root, full=False) + tables.layout_blocks(self.root)
        live_users = {tables.user_name(b) for b in beans if not is_new(b)}
        live_sys = {tables.system_name(b) for b in beans if not is_new(b)}
        new = [b for b in beans if is_new(b)]
        self.assertFalse({tables.user_name(b) for b in new} & live_users)
        self.assertFalse({tables.system_name(b) for b in new} & live_sys)
        for t in tables.turnouts(self.root):
            if is_new(t):
                self.assertTrue(tables.system_name(t).startswith("IT:"))  # never field hardware
        idents = [el.get("ident") for el in tables.elements(self.le) if el.get("ident")]
        self.assertEqual(len(idents), len(set(idents)))
        # the generated panel replaces the live one in place, under its name: no panel beside it
        names = [le.get("name") for le in tables.layout_editors(self.root)]
        self.assertEqual(names.count(LIVE_PANEL), 1)
        self.assertNotIn("Layout (generated)", names)  # the retired viewing trials' panel

    def test_audit_passes_on_the_cut_over_candidate(self) -> None:
        # the audit reads the candidate, whose "HART Railroad" panel is the generated one
        staging = AUDIT.load_staging_masts()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tables_cutover.xml"
            path.write_bytes(self.data)
            audit = AUDIT.audit_source("candidate", path, staging, generated=True)
        self.assertEqual(audit.errors, [])
        self.assertEqual(audit.facts["panel"], LIVE_PANEL)

    def test_renderer_draws_arcs_and_labels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.xml"
            path.write_bytes(self.data)
            _pp, _legs, turnouts, segs, signals, _st = RENDER.load_geometry(path, LIVE_PANEL, curves=True)
            self.assertEqual(len(turnouts), 65)  # 101 and 103 drawn as two plain turnouts each
            self.assertEqual(len(signals), len(self.P.masts))
            self.assertEqual({s["hidden"] for s in signals}, {True, False})
            shown = [s for s in self.le.findall("tracksegment") if s.get("hidden") != "yes"]
            self.assertGreater(len(segs), len(shown))  # arcs drawn as pieces
            labels, shapes = RENDER.load_decor(path, LIVE_PANEL)
            self.assertEqual(len(shapes), 8)
            self.assertIn("MAIN LEVEL", {lb[0] for lb in labels})


class ReviewFixes(unittest.TestCase):
    def test_a_split_row_on_a_moved_edge_stops_the_loop_halves(self) -> None:
        bands = built()[3]
        bdm = sys.modules.get("build_device_map") or load_module(
            "build_device_map", ROOT / "jmri/build/schematic/build_device_map.py"
        )
        upper = next(b for t, b, _ in bands if t.startswith("Upper"))
        halves = bdm.loop_halves(upper, B.runs, {"e63": "Track 227-241"})
        self.assertEqual(sorted(halves.values()), [1, 2])
        with self.assertRaisesRegex(bdm.MapError, "Track 227-241"):  # e64 is 241's spur since 5.3c
            bdm.loop_halves(upper, B.runs, {"e64": "Track 227-241"})

    def test_split_connector_track_counts_both_pieces(self) -> None:
        bands = built()[3]
        _sheet, le_mod, _core = B.plugin()
        _names, lengths = B.placeholder_names(bands, le_mod)
        cm = {k: s["cm"] for _, b, _ in bands for k, s in b["strands"].items()}
        self.assertGreater(cm["e35x"], 0)
        # e35 (19.7 cm) is cut at connector A into a piece on each level: both count (the plugin rounds each piece)
        self.assertAlmostEqual(lengths["OS Switch 131"], (cm["e35x"] + cm["e35y"]) * 10)
        self.assertAlmostEqual(lengths["OS Switch 127"], (cm["e36x"] + cm["e36y"]) * 10)
        self.assertGreater(lengths["OS Switch 131"], 190)
        # the balloon loop's turnback tracks each carry the whole edge: each half block takes half of it once
        half = next(s["cm"] for _, b, _ in bands for k, s in b["strands"].items() if k == "e33.0") * 10 / 2
        self.assertAlmostEqual(lengths["Track 107B-107C #1"], half)
        self.assertAlmostEqual(lengths["Track 107B-107C #2"], half)

    def test_runs_stop_on_a_broken_or_closed_turnback(self) -> None:
        lone = {
            "nodes": {"S": {"kind": "switch"}, "turn": {"kind": "turnL"}},
            "strands": {"a": {"src": ("turn", 0), "dst": ("S", "A")}},
        }
        with self.assertRaises(B.BuildError):
            B.runs(lone)
        ring = {
            "nodes": {"t1": {"kind": "turnL"}, "t2": {"kind": "turnR"}},
            "strands": {"a": {"src": ("t1", 0), "dst": ("t2", 0)}, "b": {"src": ("t2", 1), "dst": ("t1", 1)}},
        }
        with self.assertRaises(B.BuildError):
            B.runs(ring)


class BaseNames(unittest.TestCase):
    """The build binds staging's turnouts, blocks and masts to the base's beans and adds none: one the base lacks
    stops the build, naming it (the bean count is test_the_build_adds_no_bean)."""

    def test_one_build_without_a_staging_turnout_block_and_mast_names_each(self) -> None:
        _data, _P, all_names, bands = built()
        names = all_names[staging_key(bands)]
        lacking = {
            "turnouts": ("turnouts", sorted(names["turnouts"].values())[0]),
            "blocks": ("layoutblocks", sorted(names["os"].values())[0]),
            "masts": ("signalmasts", sorted(m["mast"] for m in names["masts"])[0]),
        }
        doc = tables.loads(B.base_tables())
        for section, name in lacking.values():
            sec = next(
                s
                for s in doc.root.findall(section)
                if any(name in (tables.system_name(e), tables.user_name(e)) for e in tables.elements(s))
            )
            sec.remove(next(e for e in tables.elements(sec) if name in (tables.system_name(e), tables.user_name(e))))
        with contextlib.redirect_stdout(io.StringIO()), B.pd.cache_on(), self.assertRaises(B.BuildError) as stop:
            B.build(as_live=True, base_data=doc.tobytes())
        for kind, (_section, name) in lacking.items():
            with self.subTest(name=name):
                self.assertRegex(str(stop.exception), rf"{kind} \[{re.escape(repr(name))}\]")


class KeyedPanels(unittest.TestCase):
    def test_the_build_runs_with_the_cache_on(self) -> None:
        built()
        want = B.pd.cache_env()["SCHEMATIC_CACHE"].strip()
        self.assertEqual(CACHE_FOLDERS, [Path(want).expanduser() if want else None])

    def test_every_panel_is_keyed_on_the_plugin_code_and_each_argument(self) -> None:
        cache = plugin_cache()
        built()
        self.assertEqual(len(PANEL_KEYS), 1)
        self.assertIn(Path(B.plugin()[1].__file__).resolve(), cache.modules("le"))
        for _name, roots, args, _compute in PANEL_KEYS:
            self.assertEqual(roots, ("le",))
            key = cache.digest(args)
            for arg in args:
                with self.subTest(arg=arg):
                    self.assertNotEqual(cache.digest(dict(args, **{arg: ["changed", args[arg]]})), key)

    def test_a_changed_input_graph_is_a_new_sheet_key(self) -> None:
        cache = plugin_cache()
        data = str(B.pd.layer_files.view(B.pd.DATA))
        with tempfile.TemporaryDirectory() as tmp:
            inputs = []
            for graph, layer in B.pd.INPUTS:
                (Path(tmp) / graph).write_bytes((B.pd.GRAPHS / graph).read_bytes())
                inputs.append((str(Path(tmp) / graph), layer))
            key = cache.key(inputs, data, True, False)
            self.assertEqual(cache.key(inputs, data, True, False), key)
            graph = Path(inputs[-1][0])
            graph.write_bytes(graph.read_bytes() + b"\n")
            self.assertNotEqual(cache.key(inputs, data, True, False), key)


class SecondReview(unittest.TestCase):
    def fake(self, n_anchors):
        el = ET.fromstring(anchor_panel(*["M"] + [""] * (n_anchors - 1)))
        P = mock.Mock(
            turnouts=[],
            points={p.get("ident"): {"band": 0} for p in el.findall("positionablepoint")},
            masts=[dict(mast="M", kind="anchor", ident="A1", slot="east", band=0)],
        )
        P.name = lambda i: i  # Mock's own name= argument is not an attribute: set it after
        P.moved = []
        le_mod = mock.Mock(to_xml=lambda *_a: el)
        return P, el, le_mod

    def test_a_mast_two_slots_would_fit_stops_the_build(self) -> None:
        P, el, le_mod = self.fake(1)
        f, pr = B.slots_module().Index(el).blocks("anchor", "A1", "east")
        want = {"Staging": [{"mast": "M", "kind": "anchor", "facing": f, "protects": pr}]}
        B.check_masts(P, want, le_mod, {})  # one W|E boundary: certain
        P, el, le_mod = self.fake(2)
        with self.assertRaisesRegex(B.BuildError, "fits 2 slots"):
            B.check_masts(P, want, le_mod, {})
        P, el, le_mod = self.fake(1)
        with self.assertRaisesRegex(B.BuildError, "N \\(Staging\\) is not on the panel"):
            B.check_masts(P, {"Staging": [dict(want["Staging"][0], mast="N")]}, le_mod, {})
        with self.assertRaisesRegex(B.BuildError, "M was not asked for"):  # a mast no band lists
            B.check_masts(P, {"Staging": []}, le_mod, {})

    def test_renderer_sizes_icons_by_mast_type(self) -> None:
        data = built()[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.xml"
            path.write_bytes(data)
            signals = RENDER.load_geometry(path, LIVE_PANEL, curves=True)[4]
        sizes = {s["name"]: s["size"] for s in signals}
        self.assertEqual(sizes["Mast 2L"], tables.MAST_ICON_HIGH)  # two-searchlight
        self.assertEqual(sizes["Mast 6LA"], tables.MAST_ICON_HIGH)  # one-searchlight (visible, 2026-11-19)
        self.assertEqual(sizes["Mast 32R"], tables.MAST_ICON_DWARF)  # one-low
        bw, bh = RENDER.icon_box({"size": tables.MAST_ICON_HIGH, "degrees": 90})
        self.assertAlmostEqual(bw, 40)
        self.assertAlmostEqual(bh, 12)
        for bad in ("0", "-1", "x", "inf"):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                RENDER.positive(bad)
        self.assertEqual(RENDER.positive("1"), 1.0)


class Throats(unittest.TestCase):
    """A staging track of several blocks is drawn in block order at their plan shares, a short block (OS Switch 7 on
    Scale) at its own end, not cut into equal parts. The hidden yard throats are gone."""

    @classmethod
    def setUpClass(cls) -> None:
        _data, cls.P, cls.names, cls.bands = built()
        _sheet, cls.le_mod, _core = B.plugin()
        cls.turnouts = {t["ident"]: t for t in cls.P.turnouts}
        cls.segs = {s["ident"]: s for s in cls.P.segments}

    def xy(self, end):
        ident, typ = end
        return tuple(self.P.points[ident]["xy"]) if typ == "POS_POINT" else tuple(self.turnouts[ident]["pts"][typ[-1]])

    def drawn(self, sid, bent=False):
        """[(block, px)] along a staging track from its first end, runs of one block folded; with `bent`, only the
        px of its arcs and slopes."""
        out = []
        for ident in self.P.strand_segments[(0, sid)]:
            s = self.segs[ident]
            a, b = (self.xy(e) for e in s["ends"])
            L = (
                self.le_mod.piece_len(dict(kind="arc", a=a, b=b, angle=s["arc"]["angle"]))
                if s["arc"]
                else self.le_mod.math.dist(a, b)
            )
            if bent and not s["arc"] and abs(a[1] - b[1]) < 0.5:
                L = 0.0
            if out and out[-1][0] == s["block"]:
                out[-1] = (s["block"], out[-1][1] + L)
            else:
                out.append((s["block"], L))
        return out

    def measured(self):
        lengths = self.names[staging_key(self.bands)]["lengths"]
        return {
            sid: bl
            for sid, bl in self.names[staging_key(self.bands)]["blocks"].items()
            if len(bl) > 1 and all(b in lengths for b in bl)
        }

    def test_the_tracks_of_several_blocks_are_measured(self) -> None:
        tracks = {self.bands[0][1]["strands"][sid]["name"] for sid in self.measured()}
        # every drawn block has its plan length; a track of several blocks is cut at their plan
        # shares: the Switch 1-3 and 35-39 links of OS blocks only (Scale is one block since step 5 part 2,
        # 2026-11-20). Each yard track is one block since its throats went.
        self.assertEqual(tracks, {""})

    def test_staging_lengths_are_the_plan_lengths_of_every_drawn_block(self) -> None:
        from le_names import staging_lengths

        names = {"blocks": {"a": ["Track Scale", "OS Switch 7"], "b": ["OS Switch 3", "OS Switch 1"]}}
        plan = {"Track Scale": 158.0, "OS Switch 7": 9.2, "OS Switch 3": 9.2, "OS Switch 1": 9.2, "Track X": 5.0}
        self.assertEqual(
            staging_lengths(names, plan),
            {"Track Scale": 158.0, "OS Switch 7": 9.2, "OS Switch 3": 9.2, "OS Switch 1": 9.2},
        )
        del plan["OS Switch 1"]
        with self.assertRaisesRegex(B.BuildError, r"no plan length for drawn staging blocks \['OS Switch 1'\]"):
            staging_lengths(names, plan)

    def test_throats_sit_at_their_own_ends_in_block_order(self) -> None:
        lengths = self.names[staging_key(self.bands)]["lengths"]
        moved = {}
        for _mast, ident, px in self.P.anchors_moved:
            moved[ident] = max(moved.get(ident, 0.0), px)
        for sid, blocks in sorted(self.measured().items()):
            on_track = {e[0] for i in self.P.strand_segments[(0, sid)] for e in self.segs[i]["ends"]}
            stretch = max([0.0] + [px for ident, px in moved.items() if ident in on_track])
            with self.subTest(track=self.bands[0][1]["strands"][sid]["name"]):
                got = self.drawn(sid)
                bent = dict(self.drawn(sid, bent=True))
                self.assertEqual([b for b, _ in got], blocks)  # the order along the run
                total, real = sum(L for _, L in got), sum(lengths[b] for b in blocks)
                for b, L in got:
                    if lengths[b] * 4 < real:  # a throat: at an end, short
                        self.assertIn(b, (blocks[0], blocks[-1]))
                        share = total * lengths[b] / real
                        self.assertGreaterEqual(L, min(self.le_mod.MIN_BLOCK, share) - 0.5)
                        # its share, or the floor, or the room for the icon of a mast facing it (a high mast needs
                        # more), plus what the gantry moved its boundary and the arcs and slopes it takes in (a
                        # boundary stands on straight track)
                        room = [
                            8 + m["icon"][1] for m in self.names[staging_key(self.bands)]["masts"] if m["facing"] == b
                        ]
                        least = max([self.le_mod.MIN_BLOCK] + room)
                        self.assertLessEqual(L, max(share, least) + stretch + bent[b] + 0.5)
                        self.assertLess(L, total / 2)


if __name__ == "__main__":
    unittest.main()
