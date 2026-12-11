from __future__ import annotations

import unittest

from pipeline_map_fixtures import DOMAINS, NODE, LayoutCase, js_layout, node


@unittest.skipUnless(NODE, "node is not installed")
class LayoutTest(LayoutCase):
    def test_side_survives_bridging_and_folders(self) -> None:
        """contract keeps a link's side, and a bridged link is a side link when any hop is; groupByFolder keeps side on
        a merged link only when every link in it is a side link."""
        nodes = [{"id": i} for i in ("a", "h", "b", "c")]
        edges = [
            {"from": "a", "to": "b", "side": "check"},
            {"from": "a", "to": "h"},
            {"from": "h", "to": "c", "side": "pull"},
            {"from": "b", "to": "c"},
        ]
        got = self.run_js(
            "m.contract(a.nodes, a.edges, id => id === 'h').edges.map(e => e.from + e.to + ':' + (e.side || ''))",
            {"nodes": nodes, "edges": edges},
        )
        self.assertEqual(sorted(got), ["ab:check", "ac:pull", "bc:"])
        nodes = (
            [{"id": f"d/{i}", "path": f"d/{i}", "domain": "x"} for i in ("p", "q")]
            + [{"id": f"e/{i}", "path": f"e/{i}", "domain": "x"} for i in ("r", "s")]
            + [{"id": "f/t", "path": "f/t", "domain": "x"}]
        )
        edges = [
            {"from": "d/p", "to": "e/r", "side": "check"},
            {"from": "d/q", "to": "e/s", "side": "check"},
            {"from": "d/p", "to": "f/t", "side": "pointer"},
            {"from": "e/r", "to": "f/t"},
        ]
        got = self.run_js(
            "m.groupByFolder(a.nodes, a.edges, new Set()).edges.map(e => e.from + '>' + e.to + ':' + (e.side || ''))",
            {"nodes": nodes, "edges": edges},
        )
        self.assertIn("folder:d>folder:e:check", got)  # both links are checks
        self.assertIn("folder:d>f/t:pointer", got)

    def test_pointer_pick_order(self) -> None:
        """pointerPick: a box drawn under the pointer, then a grown box's drawn spot, then the hovered box's own card,
        then the hovered line, then a grown card, then a line; else nothing."""
        cases = [
            {"box": "b", "spot": "s", "own": "o", "hovered": 1, "card": "c", "line": 2},
            {"spot": "s", "own": "o", "hovered": 1, "card": "c", "line": 2},
            {"own": "o", "hovered": 1, "card": "c", "line": 2},
            {"hovered": 0, "card": "c", "line": 0},
            {"card": "c", "line": 2},
            {"line": 0},
            {"box": None, "line": None},
        ]
        self.assertEqual(
            self.run_js("a.map(m.pointerPick)", cases),
            [{"box": "b"}, {"box": "s"}, {"box": "o"}, {"edge": 0}, {"box": "c"}, {"edge": 0}, {}],
        )

    def test_stop_kinds_and_note(self) -> None:
        """stopKind names why a chain stops at a box; stopsNote lists up to four, escaped, and counts the rest."""
        hub = "new Set(['h'])"
        nodes = [
            {"id": "r", "runner": True},
            {"label": ".cache/x"},
            {"kind": "human"},
            {"domain": "control"},
            {"id": "h"},
            {"id": "p"},
        ]
        self.assertEqual(
            self.run_js(f"a.map(n => m.stopKind(n, {hub}))", nodes),
            ["runner", "cache", "hand work", "host", "hub", None],
        )
        self.assertEqual(self.run_js("m.stopsNote(a)", []), "")
        note = self.run_js(
            "m.stopsNote(a)", [["a<b>", "hub"], ["c", "runner"], ["d", "cache"], ["e", "hub"], ["f", "hub"]]
        )
        self.assertEqual(
            note, '<div class="off">stops at a&lt;b&gt; (hub), c (runner), d (cache), e (hub) and 1 more</div>'
        )

    def test_settle_start_and_transform_forms(self) -> None:
        """settleFrom: a box's old screen rect in drawing units through the screen matrix, with the scale its own width
        fills it at; boxTransform gives the SVG attribute and, with px, the CSS form the glide animates."""
        got = self.run_js("m.settleFrom({left: 110, top: 70, width: 40}, {a: 0.5, d: 0.5, e: 10, f: 20}, 40)", None)
        self.assertEqual(got, {"x": 200, "y": 100, "k": 2})
        self.assertEqual(
            self.run_js("[m.boxTransform({x: 1, y: 2}, 1, true), m.boxTransform({x: 1, y: 2}, 2, true)]", None),
            ["translate(1.0px,2.0px) scale(1.0000)", "translate(1.0px,2.0px) scale(2.0000)"],
        )

    def test_box_growth_cap(self) -> None:
        """spreadGeo and spreadFor take a cap on box growth (the lanes' room): the boxes stop there, the steps go on, and n
        steps still fill the width."""
        g = self.run_js("m.spreadGeo(m.NARROW, 3, 1.5)", None)
        self.assertEqual((g["nodeW"], g["scale"], g["nodeW"] + g["colGap"]), (270, 1.5, 3 * 260))
        self.assertEqual(self.run_js("m.spreadGeo(m.NARROW, 3, 0.5).nodeW", None), 180)  # never smaller than 1x
        span = self.run_js(
            "(() => { const k = m.spreadFor(46, 6, m.NARROW, 1.5), g = m.spreadGeo(m.NARROW, k, 1.5);"
            " return [5 * (g.nodeW + g.colGap) + g.nodeW, 45 * 260 + 180]; })()",
            None,
        )
        self.assertLessEqual(abs(span[0] - span[1]), 5)
        self.assertAlmostEqual(
            self.run_js("m.spreadFor(46, 6, m.NARROW, 0.5)", None), self.run_js("m.spreadFor(46, 6, m.NARROW, 1)", None)
        )  # a cap below 1 is 1, as in spreadGeo

    def test_layout_uses_spread_geometry(self) -> None:
        """layout with spreadGeo: columns k steps apart and boxes at the spread width."""
        got = self.run_js(
            "(() => { const g = m.spreadGeo(m.NARROW, 3), l1 = m.layout(a.nodes, a.edges, [{id: 'x'}], 0.5, m.NARROW),"
            " l2 = m.layout(a.nodes, a.edges, [{id: 'x'}], 0.5, g);"
            " return [(l2.nodes[1].x - l2.nodes[0].x) / (l1.nodes[1].x - l1.nodes[0].x), l2.nodes[0].w, g.nodeW]; })()",
            {
                "nodes": [{"id": "a", "label": "a", "domain": "x"}, {"id": "b", "label": "b", "domain": "x"}],
                "edges": [{"from": "a", "to": "b"}],
            },
        )
        self.assertAlmostEqual(got[0], 3, places=2)
        self.assertEqual(got[1], got[2])

    def test_steps_shown(self) -> None:
        """spreadFor: n spread steps and a spread box span what all cols steps and a box span, the boxes widening up to
        BOX_GROW times; all of them, more than all, or a map of one column is 1."""
        self.assertEqual(self.run_js("[m.spreadFor(46, 46), m.spreadFor(46, 99), m.spreadFor(1, 3)]", None), [1, 1, 1])
        for n in (40, 23, 5, 3):  # below and above the box cap
            span = self.run_js(
                f"(() => {{ const g = m.spreadGeo(m.NARROW, m.spreadFor(46, {n})), s = x => x.nodeW + x.colGap;"
                f" return [{n - 1} * s(g) + g.nodeW, 45 * s(m.NARROW) + m.NARROW.nodeW]; }})()",
                None,
            )
            self.assertLessEqual(abs(span[0] - span[1]), 2 + 0.5 * (n - 1), n)  # each size is rounded to a whole unit

    def test_spread_geometry(self) -> None:
        """spreadGeo: a step k times as wide; the boxes grow whole (scale) with it up to BOX_GROW times, as tall as wide,
        their lines wrapping as at 1x, and the gap takes the rest; 1x is the geometry as it is."""
        g = self.run_js("m.spreadGeo(m.NARROW, 2)", None)
        self.assertEqual(
            (g["nodeW"], g["scale"], g["titleWrap"], g["nodeW"] + g["colGap"]), (360, 2, 22, 2 * (180 + 80))
        )
        g = self.run_js("m.spreadGeo(m.NARROW, 6)", None)
        self.assertEqual((g["nodeW"], g["scale"], g["nodeW"] + g["colGap"]), (450, 2.5, 6 * 260))  # boxes stop at 2.5x
        self.assertEqual(self.run_js("m.spreadGeo(m.WIDE, 1) === m.WIDE", None), True)
        box = {"id": "a", "label": "a fairly long box name", "path": "x/y.py", "desc": "what it does"}
        h = self.run_js("[m.nodeHeight(a, m.NARROW), m.nodeHeight(a, m.spreadGeo(m.NARROW, 2))]", box)
        self.assertEqual(h[1], 2 * h[0])  # twice as tall too
        self.assertEqual(
            self.run_js("[m.boxTransform({x: 1, y: 2}), m.boxTransform({x: 1, y: 2}, 2)]", None),
            ["translate(1.0,2.0)", "translate(1.0,2.0) scale(2.0000)"],
        )

    def test_box_at_a_point(self) -> None:
        """boxAt: the box drawn at a point (a grown card lets the pointer through to it), edges included, else null."""
        boxes = [{"id": "a", "x": 0, "y": 0, "w": 10, "h": 5}, {"id": "b", "x": 20, "y": 0, "w": 10, "h": 5}]
        self.assertEqual(
            self.run_js(
                "a.pts.map(([x, y]) => m.boxAt(a.boxes, x, y))",
                {"boxes": boxes, "pts": [[5, 2], [10, 5], [15, 2], [25, 4], [25, 6]]},
            ),
            ["a", "a", None, "b", None],
        )

    def test_line_note_names_both_ends_escaped(self) -> None:
        """edgeTip: the note over a hovered link names its ends and label, escaped, and says when it feeds back."""
        names = {"a": "a<b>.py", "b": "out & more"}
        got = self.run_js(
            "m.edgeTip(a[0], id => a[1][id])", [{"from": "a", "to": "b", "label": 'x "y"', "back": True}, names]
        )
        self.assertEqual(
            got,
            "<b>a&lt;b&gt;.py</b> → <b>out &amp; more</b><div>x &quot;y&quot;</div>"
            '<div class="off">feeds back to an earlier step</div>',
        )
        self.assertEqual(
            self.run_js("m.edgeTip(a[0], id => a[1][id])", [{"from": "a", "to": "b"}, names]),
            "<b>a&lt;b&gt;.py</b> → <b>out &amp; more</b>",
        )

    def test_step_zero_is_raw_data_only_when_the_whole_graph_feeds_none_of_it(self) -> None:
        """firstColumnIsRaw: a filtered view whose first column a hidden box builds, or a folder box, is plain step 0."""
        cases = {
            "raw": ([{"id": "a", "x": 0}, {"id": "b", "x": 400}], [{"from": "a", "to": "b"}], ["a", "b"], True),
            "fed by a hidden box": ([{"id": "b", "x": 0}], [{"from": "a", "to": "b"}], ["a", "b"], False),
            "folder box": ([{"id": "folder:x", "x": 0}], [], ["a"], False),
            "no boxes": ([], [], [], False),
        }
        for name, (nodes, edges, known, want) in cases.items():
            with self.subTest(name):
                got = self.run_js("m.firstColumnIsRaw(a[0], a[1], id => a[2].includes(id))", [nodes, edges, known])
                self.assertIs(got, want)

    def test_lane_tags_clear_the_legend_and_fit_their_lane(self) -> None:
        """laneTagTops: a tag sits 6 px into its lane, moves up to clear the legend, is left out when its lane is
        behind the legend or too thin for it, and an open legend reaching up to the strip hides no names."""
        lanes = [[0, 200], [200, 300], [300, 320], [320, 900], [900, 1000]]
        out = self.run_js("m.laneTagTops(a, 50, 980, 880)", lanes)
        self.assertEqual(
            out,
            [
                50,  # under the strip, not 6 px into a lane that starts above it
                206,  # 6 px in
                None,  # 20 px on screen: no room for the 22 px tag
                326,
                None,
            ],
        )  # behind the legend
        moved = self.run_js("m.laneTagTops(a, 50, 980, 880)", [[855, 1000], [800, 1000]])
        self.assertEqual(moved, [858, 806])  # 855: pushed up 3 px to sit just above the legend; 800: fits as it is
        tall_legend = self.run_js("m.laneTagTops(a, 50, 980, 60)", lanes)
        self.assertEqual(tall_legend[1], 206)  # the legend reaches the strip: it is ignored, the names stay

    def test_github_link_only_for_tracked_paths(self) -> None:
        """githubUrl: this repo's files and folders on main, submodules in their own repo, nothing for local boxes."""
        links = {"": "https://github.com/o/r/blob/main/", "external/sub": "https://github.com/o/sub/blob/HEAD/"}
        cases = [
            {"path": "www/data/a b.json"},
            {"path": "docs/benchwork"},
            {"path": "external/sub"},
            {"path": "external/sub/seed/x.py"},
            {"path": "external/subway/y"},
            {"path": "external/x", "local": True},
            {"path": ""},
            {},
        ]
        out = self.run_js("a.cases.map(n => m.githubUrl(n, a.links))", {"cases": cases, "links": links})
        self.assertEqual(
            out,
            [
                "https://github.com/o/r/blob/main/www/data/a%20b.json",
                "https://github.com/o/r/blob/main/docs/benchwork",
                "https://github.com/o/sub",
                "https://github.com/o/sub/blob/HEAD/seed/x.py",
                "https://github.com/o/r/blob/main/external/subway/y",
                "",
                "",
                "",
            ],
        )

    def test_hidden_kinds_are_bridged_over(self) -> None:
        """contract: links run on through hidden boxes, keep the hidden boxes in via, and a direct link wins."""
        edges = [
            {"from": "a", "to": "s"},
            {"from": "s", "to": "t"},
            {"from": "t", "to": "b"},
            {"from": "s", "to": "c"},
            {"from": "a", "to": "c", "label": "direct"},
            {"from": "t", "to": "s"},
        ]
        out = self.run_js(
            "m.contract(a.nodes, a.edges, id => id === 's' || id === 't')",
            {"nodes": [{"id": i} for i in "astbc"], "edges": edges},
        )
        self.assertEqual([n["id"] for n in out["nodes"]], ["a", "b", "c"])
        self.assertEqual(
            out["edges"], [{"from": "a", "to": "c", "label": "direct"}, {"from": "a", "to": "b", "via": ["s", "t"]}]
        )  # the s <-> t loop ends

    def test_hidden_chain_stops_are_left_out_not_bridged(self) -> None:
        """hideBoxes: a hidden box drop() marks (a chain stop: the host, the deploy script) goes with its links; a
        hidden box it does not mark is bridged over; with everything hidden, nothing is left."""
        nodes = [{"id": i} for i in ("data", "deploy", "pi", "pull", "repo")]
        edges = [
            {"from": "data", "to": "deploy"},
            {"from": "deploy", "to": "pi"},
            {"from": "pi", "to": "pull"},
            {"from": "pull", "to": "repo"},
        ]
        call = "m.hideBoxes(a.nodes, a.edges, id => a.hide.includes(id), id => ['pi', 'deploy'].includes(id))"
        scripts = self.run_js(call, {"nodes": nodes, "edges": edges, "hide": ["deploy", "pull"]})
        self.assertEqual([n["id"] for n in scripts["nodes"]], ["data", "pi", "repo"])
        self.assertEqual(
            {(e["from"], e["to"]) for e in scripts["edges"]}, {("pi", "repo")}
        )  # no data -> pi through the deploy
        host = self.run_js(call, {"nodes": nodes, "edges": edges, "hide": ["pi"]})
        self.assertEqual([n["id"] for n in host["nodes"]], ["data", "deploy", "pull", "repo"])
        self.assertEqual({(e["from"], e["to"]) for e in host["edges"]}, {("data", "deploy"), ("pull", "repo")})
        everything = self.run_js(call, {"nodes": nodes, "edges": edges, "hide": [n["id"] for n in nodes]})
        self.assertEqual(everything, {"nodes": [], "edges": []})

    def test_folders_group_two_or_more_and_merge_links(self) -> None:
        nodes = [
            {"id": i, "path": p, "domain": "a"}
            for i, p in (
                ("x1", "tools/x/one.py"),
                ("x2", "tools/x/two.py"),
                ("y", "www/y.html"),
                ("h", ""),
                ("top", "Makefile"),
            )
        ]
        edges = [
            {"from": "x1", "to": "y"},
            {"from": "x2", "to": "y"},
            {"from": "x1", "to": "x2"},
            {"from": "h", "to": "x1", "label": "runs"},
        ]
        out = self.run_js(
            "[m.groupByFolder(a.nodes, a.edges, new Set()), m.groupByFolder(a.nodes, a.edges, new Set(['tools/x'])),"
            " a.nodes.map(m.folderOf)]",
            {"nodes": nodes, "edges": edges},
        )
        shut, opened, folders = out
        self.assertEqual(folders, ["tools/x", "tools/x", "www", "outside the repo: a", "top level"])
        self.assertEqual(shut["members"], {"folder:tools/x": ["x1", "x2"]})  # single-box folders stay as the box
        self.assertEqual(sorted(n["id"] for n in shut["nodes"]), ["folder:tools/x", "h", "top", "y"])
        self.assertEqual(
            shut["edges"],
            [{"from": "folder:tools/x", "to": "y", "label": "2 links"}, {"from": "h", "to": "folder:tools/x"}],
        )
        self.assertEqual(opened["members"], {})
        self.assertEqual(len(opened["edges"]), 4)

    def test_folds_close_to_one_box_where_the_first_member_was(self) -> None:
        # why: foldBoxes makes two or more drawn boxes of a fold one folder box in the first one's place; an opened fold or a lone box stays
        nodes = [node(i) for i in ("a", "f1", "z", "f2", "lone")]
        edges = [
            {"from": "a", "to": "f1"},
            {"from": "f1", "to": "f2"},
            {"from": "f2", "to": "z"},
            {"from": "a", "to": "f2"},
        ]
        folds = [
            {"id": "folder:fold/x", "label": "X", "ids": ["f1", "f2", "gone"]},
            {"id": "folder:fold/y", "label": "Y", "ids": ["lone", "gone"]},
        ]
        shut, opened = self.run_js(
            "[m.foldBoxes(a.nodes, a.edges, a.folds, new Set()), m.foldBoxes(a.nodes, a.edges, a.folds, new Set(['folder:fold/x']))]",
            {"nodes": nodes, "edges": edges, "folds": folds},
        )
        self.assertEqual([n["id"] for n in shut["nodes"]], ["a", "folder:fold/x", "z", "lone"])
        box = shut["nodes"][1]
        self.assertEqual(
            (box["kind"], box["label"], box["folder"], box["desc"]), ("folder", "X", "folder:fold/x", "2 boxes")
        )
        self.assertEqual(shut["members"], {"folder:fold/x": ["f1", "f2"]})
        self.assertEqual(shut["groupOf"], {"f1": "folder:fold/x", "f2": "folder:fold/x"})
        self.assertEqual(
            shut["edges"],
            [
                {"from": "a", "to": "folder:fold/x", "label": "2 links"},
                {"from": "folder:fold/x", "to": "z"},
            ],
        )
        self.assertEqual(opened["members"], {})
        self.assertEqual([n["id"] for n in opened["nodes"]], ["a", "f1", "z", "f2", "lone"])

    def test_fit_keeps_a_margin(self) -> None:
        """fitView with pad: the drawing sits pad px inside the free area on the limiting sides, centred the other way,
        and showsAll still counts it as the whole map; clampView keeps that view as it is."""
        free = {"top": 0.1, "right": 1, "bottom": 1}
        out = self.run_js(
            "(() => { const f = m.fitView(1000, 500, 100, a.free, 1000, 800, 28);"
            " const c = v => m.clampView(v, 1000, 500, 100, a.free, f.width, 28 / 1000, 28 / 800);"
            " return [f, m.showsAll(f, 1000, 500, 100, a.free), c(f),"
            " c({...f, x: f.x + 40 * f.width / 1000}), c({...f, x: f.x - 40 * f.width / 1000})]; })()",
            {"free": free},
        )
        view, fits, clamped, right, left = out
        for dragged in (right, left):  # at the Fit width a drag across cannot eat the margin
            self.assertAlmostEqual(dragged["x"], view["x"], places=6)
        s = view["width"] / 1000
        left_px = (-100 - view["x"]) / s
        self.assertAlmostEqual(left_px, 28, places=3)  # width-limited: 28 px in from each side
        self.assertAlmostEqual(left_px + 1000 / s, 1000 - 28, places=3)
        self.assertAlmostEqual(-view["y"] / s, 80 + 28, places=3)  # 28 px under the step strip
        self.assertTrue(fits)
        for k in ("x", "y", "width", "height"):
            self.assertAlmostEqual(clamped[k], view[k], places=6)

    def test_fit_margin_when_height_limits_or_room_is_small(self) -> None:
        """fitView: a tall drawing is limited by height and sits pad px below the strip and above the bottom; fitPad
        keeps at most a quarter of a small area (a phone with the panel open) as margin."""
        free = {"top": 0.1, "right": 1, "bottom": 1}
        view = self.run_js("m.fitView(100, 1000, 0, a, 1000, 800, 28)", free)
        s = view["width"] / 1000
        top_px = -view["y"] / s
        self.assertAlmostEqual(top_px, 80 + 28, places=3)
        self.assertAlmostEqual(top_px + 1000 / s, 800 - 28, places=3)
        pads = self.run_js(
            "[m.fitPad(28, a, 1000, 800), m.fitPad(28, {top: 0.9, right: 1, bottom: 0.95}, 1000, 800)]", free
        )
        self.assertEqual(pads[0], 28)
        self.assertAlmostEqual(pads[1], 10, places=6)  # a 40 px high area keeps 10 px each side

    def test_fit_leaves_room_for_the_panel(self) -> None:
        """fitView: the drawing fills the free area left of an info panel, against its top, and showsAll agrees; the
        same view counts as not showing everything once the panel covers part of it."""
        free = {"top": 0.1, "right": 0.6, "bottom": 1}
        out = self.run_js(
            "(() => { const f = m.fitView(1000, 500, 100, a.free, 1000, 800);"
            " return [f, m.showsAll(f, 1000, 500, 100, a.free), m.showsAll(f, 1000, 500, 100, {top: 0.1, right: 0.3, bottom: 1})]; })()",
            {"free": free},
        )
        view, fits, covered = out
        s = view["width"] / 1000  # drawing units per px
        left_px = (-100 - view["x"]) / s  # where the drawing's left edge lands on screen
        right_px = left_px + 1000 / s
        self.assertAlmostEqual(left_px, 0, places=3)  # width-limited: it spans the 600 px left of the panel
        self.assertAlmostEqual(right_px, 600, places=3)
        top_px = -view["y"] / s
        self.assertAlmostEqual(top_px, 80, places=3)  # starts just under the toolbar and step strip, no band above
        self.assertTrue(fits)
        self.assertFalse(covered)

    def test_view_stays_on_the_drawing_sideways(self) -> None:
        """clampView: zooming out stops at the Fit width (cut about the view's middle), a view with no size is left alone, and a pan cannot take either side edge of the drawing past
        the free area's edge, whether the drawing is wider than the area or narrower."""
        free = {"top": 0.1, "right": 0.5, "bottom": 1}
        call = "a.views.map(v => m.clampView(v, 1000, 100000, 100, a.free, 2000))"
        views = [
            {"x": 5000, "y": 7, "width": 4000, "height": 2000},  # too far out and off to the right
            {"x": -900, "y": 7, "width": 400, "height": 200},  # zoomed in, panned past the left edge
            {"x": 5000, "y": 7, "width": 400, "height": 200},  # zoomed in, panned past the right edge
            {"x": 300, "y": 7, "width": 400, "height": 200},
        ]  # inside: unchanged
        out = self.run_js(call, {"free": free, "views": views})
        self.assertEqual(out[0]["width"], 2000)
        self.assertEqual(out[0]["height"], 1000)
        self.assertEqual(out[0]["y"], 7 + (2000 - 1000) / 2)  # cut about the middle, not the top left corner
        self.assertEqual(out[0]["x"], -100)  # area 1000 wide, drawing fills it from its left edge
        self.assertEqual(out[1]["x"], -100)  # drawing's left edge on the screen's left edge
        self.assertEqual(out[2]["x"], 1000 - 100 - 200)  # drawing's right edge on the area's right edge
        self.assertEqual(out[3], views[3])
        hidden = {"x": 1, "y": 2, "width": 0, "height": 0}
        self.assertEqual(
            self.run_js("m.clampView(a.v, 1000, 100000, 100, a.free, 2000)", {"free": free, "v": hidden}), hidden
        )
        narrow = self.run_js(
            "[m.clampView(a.views[0], 600, 100000, 100, a.free, 2000), m.clampView(a.views[1], 600, 100000, 100, a.free, 2000)]",
            {
                "free": free,
                "views": [
                    {"x": -900, "y": 0, "width": 2000, "height": 1000},
                    {"x": 900, "y": 0, "width": 2000, "height": 1000},
                ],
            },
        )
        self.assertEqual(
            narrow[0]["x"], 600 - 100 - 1000
        )  # a 600-wide drawing in a 1000-wide area: right edge on its right
        self.assertEqual(narrow[1]["x"], -100)  # left edge on its left

    def test_view_stays_on_the_drawing_up_and_down(self) -> None:
        """clampView down the page: the drawing's top stays at or below the step strip's edge of the free area and its
        bottom at or above the area's bottom; a drawing shorter than the area stays wholly inside it."""
        free = {"top": 0.1, "right": 1, "bottom": 0.9}
        views = [
            {"x": 0, "y": -5000, "width": 1000, "height": 500},  # dragged far down: the top of the drawing shows
            {"x": 0, "y": 9000, "width": 1000, "height": 500},  # dragged far up: past the bottom
            {"x": 0, "y": 300, "width": 1000, "height": 500},
        ]  # inside: unchanged
        out = self.run_js(
            "a.views.map(v => m.clampView(v, 1000, 2000, 0, a.free, 5000))", {"free": free, "views": views}
        )
        self.assertEqual(out[0]["y"], -50)  # drawing top on the area's top (0.1 of 500 down the view)
        self.assertEqual(out[1]["y"], 2000 - 450)  # drawing bottom on the area's bottom (0.9 of 500 down)
        self.assertEqual(out[2]["y"], 300)
        short = self.run_js(
            "[-900, 900].map(y => m.clampView({x: 0, y, width: 1000, height: 1000}, 1000, 300, 0, a.free, 5000).y)",
            {"free": free},
        )
        self.assertEqual(short, [300 - 900, -100])  # 300 tall in an 800 tall area: bottom on its bottom, top on its top

    def test_empty_subset(self) -> None:
        self.assertEqual(js_layout({"domains": DOMAINS, "nodes": [], "edges": []})["nodes"], [])


if __name__ == "__main__":
    unittest.main()
