from __future__ import annotations

import json
import subprocess
import unittest

from pipeline_map_fixtures import DOMAINS, MAP, NODE, LayoutCase, js_layout, node


@unittest.skipUnless(NODE, "node is not installed")
class LayoutTest(LayoutCase):
    def test_flow_runs_left_to_right_and_cycles_are_marked(self) -> None:
        lay = js_layout(self.graph())
        x = {n["id"]: n["x"] for n in lay["nodes"]}
        self.assertLess(x["src"], x["gen"])
        back = [e for e in lay["edges"] if e["back"]]
        self.assertEqual([(e["from"], e["to"]) for e in back], [("out", "gen")])

    def test_lanes_grow_to_fill_a_tall_screen(self) -> None:
        """layout with an aspect: a short drawing is stretched, its lanes sharing the spare height evenly, so the drawing's height over
        its page width (width + 240) matches the screen; boxes stay inside their lanes; a tall drawing is unchanged."""
        plain, tall = js_layout(self.graph()), js_layout(self.graph(), 2.0)
        page_w = tall["width"] + 240  # LEFT + 60 either side of the boxes, as drawSvg sets W
        self.assertAlmostEqual(tall["height"] / page_w, 2.0, places=6)
        grow = [t["h"] - p["h"] for p, t in zip(plain["bands"], tall["bands"])]
        self.assertAlmostEqual(grow[0], grow[1], places=6)
        self.assertGreater(grow[0], 0)
        bands = {b["id"]: b for b in tall["bands"]}
        for n in tall["nodes"]:
            b = bands[n["domain"]]
            self.assertTrue(b["y"] <= n["y"] and n["y"] + n["h"] <= b["y"] + b["h"], n["id"])
        self.assertEqual(js_layout(self.graph(), 0.0001)["height"], plain["height"])
        # stretched, not pushed to one edge: each box's centre keeps its share of the way down its lane
        pb, pn = {b["id"]: b for b in plain["bands"]}, {n["id"]: n for n in plain["nodes"]}
        for n in tall["nodes"]:
            p, bp, bt = pn[n["id"]], pb[n["domain"]], bands[n["domain"]]
            self.assertAlmostEqual(
                (n["y"] + n["h"] / 2 - bt["y"]) / bt["h"], (p["y"] + p["h"] / 2 - bp["y"]) / bp["h"], places=6
            )

    def test_highlighted_only_keeps_the_lit_chain(self) -> None:
        """chainOf: both sides of the clicked box, stopping at a stop box, and only links inside one side."""
        edges = [
            {"from": "a", "to": "x"},
            {"from": "x", "to": "b"},
            {"from": "a", "to": "b"},
            {"from": "c", "to": "b"},
            {"from": "b", "to": "host"},
            {"from": "host", "to": "d"},
        ]
        script = (
            "const m = require(process.argv[1]); const c = m.chainOf(JSON.parse(process.argv[2]), 'x', v => v === 'host');"
            "process.stdout.write(JSON.stringify({up: [...c.up].sort(), down: [...c.down].sort(),"
            "lit: JSON.parse(process.argv[2]).filter(c.lit).map(e => e.from + e.to)}));"
        )
        out = json.loads(
            subprocess.run(
                [NODE, "-e", script, str(MAP.LAYOUT_JS), json.dumps(edges)], capture_output=True, text=True, check=True
            ).stdout
        )
        self.assertEqual(out["up"], ["a", "x"])
        self.assertEqual(out["down"], ["b", "host", "x"])  # c feeds b but is not on x's chain; d is past the host
        self.assertEqual(out["lit"], ["ax", "xb", "bhost"])  # a -> b bypasses x, so it stays dim and is left out

    def test_overview_hides_only_when_everything_is_in_view(self) -> None:
        """showsAll: the corner overview hides at Fit, and shows once part of the drawing is off screen or under the
        toolbar (the top tenth of the screen here)."""
        cases = {
            "fit": ({"x": -200, "y": -150, "width": 1400, "height": 1300}, True),
            "zoomed": ({"x": 0, "y": 0, "width": 500, "height": 400}, False),
            "under toolbar": ({"x": -200, "y": -50, "width": 1400, "height": 1100}, False),
        }
        script = (
            "const m = require(process.argv[1]); const c = JSON.parse(process.argv[2]); const o = {};"
            "for (const k in c) o[k] = m.showsAll(c[k][0], 1100, 1000, 100, {top: 0.1, right: 1, bottom: 1});"
            "process.stdout.write(JSON.stringify(o));"
        )
        out = json.loads(
            subprocess.run(
                [NODE, "-e", script, str(MAP.LAYOUT_JS), json.dumps(cases)], capture_output=True, text=True, check=True
            ).stdout
        )
        self.assertEqual(out, {k: want for k, (_, want) in cases.items()})

    def test_step_headers_thin_out_when_zoomed_out(self) -> None:
        """stepTicks: every column named when columns are wide on screen, every 20th at a whole-map zoom (step 0 always
        among them), and only the columns near the part in view."""
        wide = self.run_js("m.stepTicks(65, 0, 1200, 1)", None)
        self.assertEqual(wide["every"], 1)
        self.assertEqual(
            [c["r"] for c in wide["cols"]], [0, 1, 2, 3]
        )  # 400 units a column; up to one column past each edge
        far = self.run_js("m.stepTicks(65, 0, 26000, 0.01)", None)
        self.assertEqual((far["every"], [c["r"] for c in far["cols"]]), (20, [0, 20, 40, 60]))
        self.assertEqual(far["cols"][1]["x"], 20 * 400 + 125)  # the middle of the column's boxes

    def test_compact_geometry_is_narrower_and_the_headers_follow_it(self) -> None:
        """layout with NARROW (compact boxes): the same columns at 260 units a column instead of 400, and stepTicks
        given the same geometry puts each header over the middle of its column's boxes."""
        g = self.graph()
        wide = self.run_js("m.layout(a.nodes, a.edges, a.domains, 0, m.WIDE)", g)
        narrow = self.run_js("m.layout(a.nodes, a.edges, a.domains, 0, m.NARROW)", g)
        self.assertEqual(narrow["columns"], wide["columns"])
        self.assertEqual(narrow["width"], wide["columns"] * 260 - 80)
        self.assertTrue(all(n["w"] == 180 and n["x"] % 260 == 0 for n in narrow["nodes"]))
        ticks = self.run_js("m.stepTicks(10, 0, 2600, 1, m.NARROW)", None)
        self.assertEqual(ticks["cols"][1]["x"], 260 + 90)

    def test_click_picks_box_then_card_then_line(self) -> None:
        """clickTarget: a box wins; a grown card over a line wins for a mouse, the line's box for a tap; a line alone
        opens its box; nothing under the pointer clears."""
        cases = [
            ["b", "c", "l", False],
            [None, "c", "l", False],
            [None, "c", "l", True],
            [None, None, "l", False],
            [None, None, None, False],
        ]
        got = self.run_js("a.map(c => m.clickTarget(...c))", cases)
        self.assertEqual(
            got,
            [{"pick": "b"}, {"pick": "c"}, {"pick": "l", "line": True}, {"pick": "l", "line": True}, {"clear": True}],
        )

    def test_line_click_opens_its_end_or_with_alt_its_start(self) -> None:
        """lineEnd: a click opens where the line leads, Alt where it comes from, nothing when that box is not drawn."""
        edge = {"from": "a", "to": "b"}
        got = self.run_js(
            "[m.lineEnd(a, false, () => true), m.lineEnd(a, true, () => true), m.lineEnd(a, true, id => id === 'b')]",
            edge,
        )
        self.assertEqual(got, ["b", "a", None])

    def test_grown_box_moves_in_to_stay_on_screen(self) -> None:
        """growRect: a box grown past the screen's right edge or above the free area moves in, the hovered one too."""
        area = {"left": 0, "top": 100, "right": 1000, "bottom": 800}
        mid = self.run_js("m.growRect(500, 400, 80, 20, a)", area)
        self.assertEqual((mid["dx"], mid["dy"], mid["x0"], mid["y1"]), (0, 0, 418, 422))
        edge = self.run_js("m.growRect(980, 110, 80, 20, a)", area)
        self.assertEqual((edge["dx"], edge["dy"]), (1000 - 84 - 980, 124 - 110))
        corner = self.run_js("m.growRect(5, 795, 80, 20, a)", area)  # bottom left: in from both edges
        self.assertEqual((corner["dx"], corner["dy"], corner["x0"], corner["y1"]), (79, -19, 2, 798))

    def test_hovered_card_moves_clear_of_lane_names(self) -> None:
        """clearOf: a grown rect under a lane name moves the least way clear of it inside the area; one already clear
        stays."""
        area = {"left": 0, "top": 100, "right": 1000, "bottom": 800}
        tag = {"x0": 0, "y0": 200, "x1": 150, "y1": 220}
        b = {"x0": 20, "y0": 190, "x1": 180, "y1": 240, "dx": 5, "dy": 0}  # down 31 beats up 41 and right 131
        got = self.run_js("m.clearOf(a.b, [a.tag], a.area)", {"b": b, "tag": tag, "area": area})
        self.assertEqual((got["y0"], got["dx"], got["dy"]), (221, 5, 31))
        tall = {"x0": 20, "y0": 110, "x1": 180, "y1": 790, "dx": 0, "dy": 0}  # no room above or below: right
        got = self.run_js("m.clearOf(a.b, [a.tag], a.area)", {"b": tall, "tag": tag, "area": area})
        self.assertEqual((got["x0"], got["dx"]), (151, 131))
        clear = {"x0": 300, "y0": 300, "x1": 400, "y1": 340, "dx": 0, "dy": 0}
        self.assertEqual(self.run_js("m.clearOf(a.b, [a.tag], a.area)", {"b": clear, "tag": tag, "area": area}), clear)

    def test_long_link_runs_level_across_the_columns_it_skips(self) -> None:
        """layout: a link that skips three columns runs through each at one height, so it is drawn as a straight run,
        not a bend at every step; the other boxes in those columns keep their lane."""
        nodes = [node(f"c{i}") for i in range(5)] + [node("x1"), node("x2", domain="b"), node("x3")]
        edges = [{"from": f"c{i}", "to": f"c{i + 1}"} for i in range(4)] + [{"from": "c0", "to": "c4"}]
        edges += [{"from": "x1", "to": "c2"}, {"from": "x2", "to": "c3"}, {"from": "c1", "to": "x3"}]
        lay = self.run_js(
            "m.layout(a.nodes, a.edges, a.domains, 0, m.NARROW)", {"domains": DOMAINS, "nodes": nodes, "edges": edges}
        )
        long = next(e for e in lay["edges"] if (e["from"], e["to"]) == ("c0", "c4"))
        way = long["pts"][1:-1]
        self.assertEqual([x for x, _ in way], [260, 440, 520, 700, 780, 960])  # in and out of each skipped column
        self.assertEqual(len({round(y, 3) for _, y in way}), 1)
        bands = {b["id"]: (b["y"], b["y"] + b["h"]) for b in lay["bands"]}
        for n in lay["nodes"]:
            lo, hi = bands[n["domain"]]
            self.assertTrue(lo <= n["y"] and n["y"] + n["h"] <= hi, n["id"])

    def test_hidden_extras_give_the_strip_room_back(self) -> None:
        """stripRoom: the step strip takes 28 px over a drawing with boxes, none with the extras hidden or no boxes."""
        self.assertEqual(self.run_js("a.map(c => m.stripRoom(...c))", [[False, 5], [True, 5], [False, 0]]), [28, 0, 0])

    def test_lane_names_lighten_for_dark_mode(self) -> None:
        """lighten: a lane colour goes halfway to white for the dark background; anything not #rrggbb is left alone."""
        self.assertEqual(
            self.run_js("a.map(m.lighten)", ["#1d4ed8", "#000000", "red", "#fff"]),
            ["#8ea7ec", "#808080", "red", "#fff"],
        )

    def test_name_tags_never_overlap(self) -> None:
        """placeTags: in priority order, a tag that overlaps one already placed or a blocked area is left out."""
        boxes = [
            {"x0": 0, "y0": 0, "x1": 100, "y1": 20},  # placed first
            {"x0": 50, "y0": 10, "x1": 150, "y1": 30},  # overlaps the first
            {"x0": 100, "y0": 0, "x1": 200, "y1": 20},  # touches the first only at its edge
            {"x0": 300, "y0": 0, "x1": 400, "y1": 20},
        ]  # under the blocked area
        got = self.run_js("m.placeTags(a, [{x0: 350, y0: 5, x1: 500, y1: 15}])", boxes)
        self.assertEqual(got, [0, 2])

    def test_hovered_line_lights_its_whole_chain(self) -> None:
        """linkChain: a line from a to b lights what feeds a and what b feeds, not a's other outputs, and stops at a
        chain stop."""
        edges = [
            {"from": "s", "to": "a"},
            {"from": "a", "to": "b"},
            {"from": "a", "to": "side"},
            {"from": "b", "to": "c"},
            {"from": "c", "to": "host"},
            {"from": "host", "to": "past"},
        ]
        got = self.run_js(
            "(c => [[...c.boxes].sort(), a.filter(c.lit).map(e => e.from + e.to)])"
            "(m.linkChain(a, 'a', 'b', id => id === 'host'))",
            edges,
        )
        self.assertEqual(got, [["a", "b", "c", "host", "s"], ["sa", "ab", "bc", "chost"]])
        # a line out of a host lights only the host on that side, not everything that feeds the host
        got = self.run_js("(c => [...c.boxes].sort())(m.linkChain(a, 'host', 'past', id => id === 'host'))", edges)
        self.assertEqual(got, ["host", "past"])

    def test_source_click_keys(self) -> None:
        """sourceClick, sourceKey: Cmd, Ctrl or Alt asks for a line's source, Shift (the magnifier) does not; the note
        names Cmd on a Mac and Ctrl elsewhere."""
        clicks = [{}, {"metaKey": True}, {"ctrlKey": True}, {"altKey": True}, {"shiftKey": True}]
        self.assertEqual(self.run_js("a.map(m.sourceClick)", clicks), [False, True, True, True, False])
        self.assertEqual(
            self.run_js("a.map(m.sourceKey)", ["MacIntel", "Win32", "Linux x86_64", ""]),
            ["Cmd", "Ctrl", "Ctrl", "Ctrl"],
        )

    def test_line_chain_fades_with_distance(self) -> None:
        """linkChain gives each box its fewest links from the nearer end of the line; fadeOf shows up to 2 fully, 3 and 4
        fainter, further fainter still."""
        edges = (
            [{"from": f"u{i + 1}", "to": f"u{i}"} for i in range(5)]
            + [{"from": "u0", "to": "d0"}]
            + [{"from": f"d{i}", "to": f"d{i + 1}"} for i in range(5)]
        )
        got = self.run_js("(c => Object.fromEntries(c.steps))(m.linkChain(a, 'u0', 'd0', () => false))", edges)
        self.assertEqual(got, {**{f"u{i}": i for i in range(6)}, **{f"d{i}": i for i in range(6)}})
        self.assertEqual(self.run_js("a.map(m.fadeOf)", [0, 1, 2, 3, 4, 5, 9]), ["", "", "", "2", "2", "3", "3"])

    def test_grow_rank_keeps_selected_neighbours(self) -> None:
        """growRank: the hover first, then what it lights, the selection and hits, then the selected box's neighbours
        (sn, so the boxes a hover grew stay grown after the click); a box with none of these does not grow."""
        cases = [
            [True, []],
            [False, ["hn"]],
            [False, ["sel"]],
            [False, ["hit"]],
            [False, ["sn"]],
            [False, ["sn", "hn"]],
            [False, ["near"]],
            [False, []],
            [False, ["ml"]],
        ]  # ml: a Start button's main line, with the selection
        got = self.run_js("a.map(([h, cs]) => m.growRank(h, c => cs.includes(c)))", cases)
        self.assertEqual(got, [0, 1, 2, 2, 3, 1, 4, 4, 2])


if __name__ == "__main__":
    unittest.main()
