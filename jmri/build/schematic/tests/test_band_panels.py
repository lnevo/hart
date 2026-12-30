"""band_panels.py: the "Lower Level", "Main Level" and "Coke Works" panels, copies of the built "HART Railroad"
panel trimmed to one band each and joined by edge connectors. The real-build tests run the Layout Editor build over
the repo's committed files under repo_read_only; the error tests use a small panel made here."""

from __future__ import annotations

import collections
import contextlib
import copy
import functools
import io
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")  # repo_read_only.py

import band_panels as bp  # noqa: E402
import build_layout_le as ble  # noqa: E402
import publish_draft as pd  # noqa: E402
from hartlib.layout import tables  # noqa: E402
from plugin_needed import skip_or_fail  # noqa: E402
from repo_read_only import repo_read_only  # noqa: E402


@functools.cache
def built():
    """(tables root before, tables root with the band panels, add()'s report) of the real build."""
    with repo_read_only(), pd.cache_on(), contextlib.redirect_stdout(io.StringIO()):
        data, P, _names, bands = ble.build(as_live=True)
    before = tables.loads(data).root
    after = copy.deepcopy(before)
    report = bp.add(after, P, bands, ble.plugin()[1].CHROME)
    return before, after, report


def text(el: ET.Element) -> bytes:
    el = copy.deepcopy(el)
    el.tail = None
    ET.indent(el, space="  ")
    return ET.tostring(el, encoding="utf-8")


def panel(root, name):
    return next(p for p in tables.layout_editors(root) if p.get("name") == name)


def marker(el) -> bool:
    return el.tag == "positionablelabel" and el.get("text") == tables.GENERATED_PANEL_MARKER


class RealBuild(unittest.TestCase):
    def setUp(self) -> None:
        try:
            ble.plugin()
        except ble.BuildError as exc:
            skip_or_fail(exc)
        self.before, self.after, self.report = built()
        self.full = panel(self.after, tables.MAIN_PANEL_NAME)
        self.bands = {r["name"]: panel(self.after, r["name"]) for r in self.report}

    def test_four_panels_full_first_then_the_bands(self) -> None:
        self.assertEqual(
            [tables.MAIN_PANEL_NAME, "Lower Level", "Main Level", "Coke Works"],
            [p.get("name") for p in tables.layout_editors(self.after)],
        )

    def test_the_full_panel_is_unchanged(self) -> None:
        self.assertEqual(text(panel(self.before, tables.MAIN_PANEL_NAME)), text(self.full))

    def _restored(self, el, dy):
        """`el` of a band panel as its source element: moved back, an edge connector made the anchor again."""
        el = copy.deepcopy(el)
        bp.shift(el, -dy)
        return el

    def test_each_kept_element_is_its_source_and_every_band_element_is_kept_once(self) -> None:
        source = collections.Counter(
            text(el) for el in tables.elements(self.full) if el.tag not in bp.EVERY_PANEL and not marker(el)
        )
        anchors = {el.get("ident"): el for el in self.full.findall("positionablepoint")}
        joins = {
            el.get("ident")
            for el in self.full.findall("tracksegment")
            if el.get("hidden") == "yes"
            and {anchors.get(el.get("connect1name")) is not None, anchors.get(el.get("connect2name")) is not None}
            == {True}
        }
        kept = collections.Counter()
        edges = 0
        for r in self.report:
            dy = r["translation"][1]
            for el in tables.elements(self.bands[r["name"]]):
                if el.tag in bp.EVERY_PANEL:
                    self.assertEqual(r["name"], el.get("name"))
                    src = self.full.find(el.tag)
                    self.assertEqual(
                        text(src),
                        text(copy.deepcopy(el)).replace(
                            f'name="{r["name"]}"'.encode(), f'name="{tables.MAIN_PANEL_NAME}"'.encode()
                        ),
                    )
                    continue
                if marker(el):
                    continue
                el = self._restored(el, dy)
                if el.get("type") == bp.EDGE:
                    edges += 1
                    src = anchors[el.get("ident")]
                    join = next(
                        c for c in (src.get("connect1name"), src.get("connect2name")) if c != el.get("connect1name")
                    )
                    self.assertIn(join, joins)
                    want = {k: v for k, v in src.attrib.items() if k not in ("type", "connect1name", "connect2name")}
                    got = {
                        k: v
                        for k, v in el.attrib.items()
                        if k not in ("type", "connect1name", "linkedpanel", "linkpointid")
                    }
                    self.assertEqual(want, got)
                    kept[text(src)] += 1
                    continue
                kept[text(el)] += 1
        dropped = collections.Counter(text(el) for el in self.full.findall("tracksegment") if el.get("ident") in joins)
        self.assertEqual(3, len(joins))  # the two helix tracks and 127-129
        self.assertEqual(6, edges)
        self.assertEqual(source - dropped, kept)

    def test_every_edge_connector_links_both_ways(self) -> None:
        for name, p in self.bands.items():
            idents = [el.get("ident") for el in tables.elements(p) if el.get("ident")]
            self.assertEqual(len(idents), len(set(idents)), name)
            for el in p.findall("positionablepoint"):
                if el.get("type") != bp.EDGE:
                    continue
                self.assertNotIn("connect2name", el.attrib)
                self.assertIn(el.get("connect1name"), idents)
                other = self.bands[el.get("linkedpanel")]
                partner = next(e for e in other.findall("positionablepoint") if e.get("ident") == el.get("linkpointid"))
                self.assertEqual(
                    (bp.EDGE, name, el.get("ident")),
                    (partner.get("type"), partner.get("linkedpanel"), partner.get("linkpointid")),
                )

    def test_each_band_opens_on_its_track_with_a_margin_above_and_below(self) -> None:
        """Every band panel's topmost element MARGIN px from the top, the panel its band plus
        MARGIN below."""
        moves = {r["name"]: r["translation"] for r in self.report}
        self.assertLess(moves["Main Level"][1], 0)
        self.assertLess(moves["Coke Works"][1], 0)
        for name in self.bands:
            p = self.bands[name]
            band = [el for el in p if el.tag not in bp.EVERY_PANEL and not marker(el)]  # the band's own
            ys = [float(e.get(a)) for el in band for e in el.iter() for a in bp.Y_ATTRS if e.get(a) is not None]
            self.assertEqual(round(min(ys)), bp.MARGIN, name)
            self.assertEqual(int(p.get("panelheight")), round(max(ys)) + bp.MARGIN, name)
            chrome = ble.plugin()[1].CHROME  # the frame built() passed to bp.add
            self.assertEqual(int(p.get("windowheight")), int(p.get("panelheight")) + chrome[1], name)
            self.assertEqual(p.get("windowwidth"), self.full.get("windowwidth"), name)


# ---------------------------------------------------------------- a small panel


def point(ident, kind, c1, c2=None):
    at = {"ident": ident, "type": kind, "x": "0.0", "y": "20.0", "connect1name": c1}
    if c2:
        at["connect2name"] = c2
    return ET.Element("positionablepoint", at)


def seg(ident, a, b, hidden="no"):
    return ET.Element(
        "tracksegment",
        {
            "ident": ident,
            "blockname": "Track X",
            "connect1name": a,
            "type1": "POS_POINT",
            "connect2name": b,
            "type2": "POS_POINT",
            "hidden": hidden,
        },
    )


def small():
    """(root, P): two bands, each an end bumper, a track and an anchor, joined by hidden segment J."""
    full = ET.Element(
        "LayoutEditor",
        {"name": tables.MAIN_PANEL_NAME, "panelheight": "100", "windowheight": "1032", "windowwidth": "1920"},
    )
    full.append(ET.Element("layoutTrackDrawingOptions", {"name": tables.MAIN_PANEL_NAME}))
    for b, y in ((1, "20.0"), (2, "70.0")):
        e = point(f"E{b}", "END_BUMPER", f"T{b}")
        a = point(f"A{b}", "ANCHOR", f"T{b}", "J")
        e.set("y", y)
        a.set("y", y)
        full.extend([e, seg(f"T{b}", f"E{b}", f"A{b}"), a])
    full.append(seg("J", "A1", "A2", hidden="yes"))
    root = ET.Element("layout-config")
    root.append(full)
    P = SimpleNamespace(
        turnouts=[],
        shapes=[],
        masts=[],
        bcis=[],
        labels=[],
        segments=[{"ident": "T1", "band": 0}, {"ident": "T2", "band": 1}, {"ident": "J", "band": None}],
        points={"E1": {"band": 0}, "A1": {"band": 0}, "E2": {"band": 1}, "A2": {"band": 1}},
        joins=["J"],
        band_boxes=[(0, 10, 100, 40), (0, 60, 100, 90)],
        items={"bottom": 45},
        name=lambda i: i,
    )
    return root, P


class SmallPanel(unittest.TestCase):
    def membership(self, root, P):
        full = root.find("LayoutEditor")
        return full, bp.membership(full, P, bp.band_areas(P, full))

    def test_two_bands_become_two_panels_joined_by_edge_connectors(self) -> None:
        root, P = small()
        with mock.patch.object(bp, "band_places", return_value=[(1, None), (2, None)]):
            report = bp.add(root, P, bands=[("One", {}, {}), ("Two", {}, {})], chrome=(18, 60))
        self.assertEqual([("A1", "Two", "A2")], report[0]["edges"])
        self.assertEqual([("A2", "One", "A1")], report[1]["edges"])
        for name in ("One", "Two"):  # the window: the panel's height and the frame's, the full panel's width
            self.assertEqual(int(panel(root, name).get("windowheight")), int(panel(root, name).get("panelheight")) + 60)
            self.assertEqual(panel(root, name).get("windowwidth"), root.find("LayoutEditor").get("windowwidth"))
        one = panel(root, "One")
        self.assertEqual(
            ["layoutTrackDrawingOptions", "positionablepoint", "tracksegment", "positionablepoint"],
            [el.tag for el in one],
        )
        self.assertEqual("One", one.find("layoutTrackDrawingOptions").get("name"))
        self.assertEqual(
            {
                "ident": "A1",
                "type": "EDGE_CONNECTOR",
                "x": "0.0",
                "y": f"{float(bp.MARGIN):.1f}",
                "connect1name": "T1",
                "linkedpanel": "Two",
                "linkpointid": "A2",
            },
            one[3].attrib,
        )

    def test_an_element_in_no_band_stops(self) -> None:
        root, P = small()
        root.find("LayoutEditor").append(ET.Element("layoutturnout", {"ident": "TO9", "ycen": "20.0"}))
        with self.assertRaisesRegex(bp.BandPanelError, "in no band: layoutturnout TO9"):
            self.membership(root, P)

    def test_an_unknown_kind_of_element_stops(self) -> None:
        root, P = small()
        root.find("LayoutEditor").append(ET.Element("levelxing", {"ident": "X1"}))
        with self.assertRaisesRegex(bp.BandPanelError, "in no band: levelxing X1"):
            self.membership(root, P)

    def test_an_element_in_two_bands_stops(self) -> None:
        root, P = small()
        P.segments.append({"ident": "T1", "band": 1})
        with self.assertRaisesRegex(bp.BandPanelError, "in two bands: tracksegment T1"):
            self.membership(root, P)

    def test_a_join_with_no_partner_stops(self) -> None:
        root, P = small()
        full = root.find("LayoutEditor")
        full.find("tracksegment[@ident='J']").set("connect2name", "A9")
        full_, of = self.membership(root, P)
        with self.assertRaisesRegex(bp.BandPanelError, "J: an end is not a point of the panel"):
            bp.band_joins(full_, P, of)

    def test_a_join_inside_one_band_stops(self) -> None:
        root, P = small()
        P.points["A2"]["band"] = 0
        P.points["E2"]["band"] = 0
        P.segments[1]["band"] = 0
        root.find("LayoutEditor").find("positionablepoint[@ident='A2']").set("y", "20.0")
        root.find("LayoutEditor").find("positionablepoint[@ident='E2']").set("y", "20.0")
        full, of = self.membership(root, P)
        with self.assertRaisesRegex(bp.BandPanelError, "J: ends A1 and A2 are not on two bands"):
            bp.band_joins(full, P, of)

    def test_an_element_outside_its_bands_area_stops(self) -> None:
        root, P = small()
        root.find("LayoutEditor").find("positionablepoint[@ident='E2']").set("y", "20.0")
        with self.assertRaisesRegex(bp.BandPanelError, "outside their band's area: positionablepoint E2"):
            self.membership(root, P)


class EdgeConnectorAndMove(unittest.TestCase):
    def test_an_anchor_with_an_attribute_the_connector_would_drop_stops(self) -> None:
        point = ET.Element(
            "positionablepoint",
            {
                "ident": "A1",
                "type": "ANCHOR",
                "x": "0",
                "y": "0",
                "connect1name": "T1",
                "connect2name": "J1",
                "decoration": "x",
            },
        )
        with self.assertRaisesRegex(bp.BandPanelError, "anchor A1 has decoration, which an edge connector"):
            bp.edge_connector(point, "J1", "Two", "A2")
        point.attrib.pop("decoration")
        ET.SubElement(point, "something")
        with self.assertRaisesRegex(bp.BandPanelError, "anchor A1 has child elements"):
            bp.edge_connector(point, "J1", "Two", "A2")

    def test_a_band_moves_to_the_margin_and_one_too_tall_for_the_window_stops(self) -> None:
        root, P = small()
        full = root.find("LayoutEditor")
        _, of = SmallPanel().membership(root, P)
        self.assertEqual((bp.MARGIN - 70, bp.MARGIN * 2), bp.translation(full, of, 1, (18, 60)))
        full.set("windowheight", str(60 + bp.MARGIN * 2 - 1))
        with self.assertRaisesRegex(
            bp.BandPanelError,
            f"band 1 needs a {bp.MARGIN * 2} px panel with its margins, more than the window's {bp.MARGIN * 2 - 1} px",
        ):
            bp.translation(full, of, 1, (18, 60))


class PanelNames(unittest.TestCase):
    def names(self, *bands):
        """panel_names of (title, level, height) bands, as the solved sheet gives them."""
        with mock.patch.object(bp, "band_places", return_value=[(lv, h) for _t, lv, h in bands]):
            return bp.panel_names([(t, {}, {}) for t, _lv, _h in bands])

    def test_every_band_has_a_panel_from_the_lowest_up_whatever_the_levels(self):
        got = self.names(("Coke Works", 2, 99), ("Main level", 2, 15), ("Staging level", 1, None))
        self.assertEqual([(2, "Staging Level"), (1, "Main Level"), (0, "Coke Works")], list(got.items()))

    def test_two_bands_of_one_panel_name_stop(self):
        with self.assertRaisesRegex(bp.BandPanelError, "one panel name: Main Level, Main Level"):
            self.names(("Main level", 2, 15), ("Main Level", 3, 99))


if __name__ == "__main__":
    unittest.main()
