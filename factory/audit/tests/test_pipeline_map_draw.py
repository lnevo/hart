"""The map's drawing tests, run when the page's code changes: docs/pipeline-map/checks-and-remote.md"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import subprocess
import tempfile
import unittest
import unittest.mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pipeline_map_fixtures import DOMAINS, MAP, NODE, ROOT, LayoutCase, js_layout, node, run_main


@unittest.skipUnless(NODE, "node is not installed")
class LayoutTest(LayoutCase):
    @classmethod
    def setUpClass(cls) -> None:
        # why: the real map is read and laid out once; the layout takes about 6 s under node
        cls.real = json.loads(MAP.graph_text(MAP.graph()))
        cls.page = MAP.render(cls.real)
        cls.real_layout = js_layout(cls.real) if NODE else {}

    def test_nodes_stay_in_their_lane_without_overlap(self) -> None:
        for lay in (js_layout(self.graph()), self.real_layout):
            bands = {b["id"]: b for b in lay["bands"]}
            by_col: dict[float, list[dict]] = {}
            for n in lay["nodes"]:
                band = bands[n["domain"]]
                self.assertGreaterEqual(n["y"], band["y"] - 0.01)
                self.assertLessEqual(n["y"] + n["h"], band["y"] + band["h"] + 0.01)
                by_col.setdefault(n["x"], []).append(n)
            for col in by_col.values():
                col.sort(key=lambda n: n["y"])
                for upper, lower in zip(col, col[1:]):
                    self.assertLessEqual(upper["y"] + upper["h"], lower["y"] + 0.01, (upper["id"], lower["id"]))

    def test_no_link_crosses_another_box_on_the_real_map(self) -> None:
        # why: no link's drawn curve passes through a box other than its own two ends, compact and full
        script = r"""
const m = require(process.argv[1]); const g = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const out = {};
for (const geo of [process.argv[3]]) {
  const nodes = g.nodes.filter(n => !n.status || n.status === 'live').map(n => geo === 'NARROW' ? { ...n, desc: '', path: '' } : n);
  const ids = new Set(nodes.map(n => n.id));
  const lay = m.layout(nodes, g.edges.filter(e => ids.has(e.from) && ids.has(e.to)), g.domains, 0, m[geo]);
  const bad = new Set();
  for (const e of lay.edges) for (const [p, c1, c2, q] of m.pathSegments(e.pts)) {
    // a Bezier curve stays inside the box of its control points, so only boxes touching it can be crossed
    const pts = c1 ? [p, c1, c2, q] : [p, q];
    const x0 = Math.min(...pts.map(v => v[0])), x1 = Math.max(...pts.map(v => v[0]));
    const y0 = Math.min(...pts.map(v => v[1])), y1 = Math.max(...pts.map(v => v[1]));
    const near = lay.nodes.filter(n => n.id !== e.from && n.id !== e.to && x1 > n.x + 1 && x0 < n.x + n.w - 1 && y1 > n.y + 1 && y0 < n.y + n.h - 1);
    if (!near.length) continue;
    for (let t = 0.02; t < 1; t += 0.04) {
    const u = 1 - t, x = c1 ? u*u*u*p[0] + 3*u*u*t*c1[0] + 3*u*t*t*c2[0] + t*t*t*q[0] : p[0] + t * (q[0] - p[0]);
    const y = c1 ? u*u*u*p[1] + 3*u*u*t*c1[1] + 3*u*t*t*c2[1] + t*t*t*q[1] : p[1] + t * (q[1] - p[1]);
    for (const n of near) if (x > n.x + 1 && x < n.x + n.w - 1 && y > n.y + 1 && y < n.y + n.h - 1) bad.add(e.from + ' -> ' + e.to + ' over ' + n.id);
    }
  }
  out[geo] = [...bad].slice(0, 5);
}
process.stdout.write(JSON.stringify(out));"""

        def one(geo: str) -> dict:
            done = subprocess.run(
                [NODE, "-e", script, str(MAP.LAYOUT_JS), str(MAP.graph_file()), geo],
                capture_output=True,
                text=True,
                check=True,
            )
            return json.loads(done.stdout)

        # why: the two layouts are independent; side by side they take one layout's time
        with ThreadPoolExecutor(max_workers=2) as pool:
            out = {k: v for part in pool.map(one, ("NARROW", "WIDE")) for k, v in part.items()}
        self.assertEqual(out, {"NARROW": [], "WIDE": []})

    def chain(self, nodes: list[dict], edges: list[dict], link: tuple[str, str], hover: bool = False) -> list:
        call = (
            "(g => { const by = {}; g.nodes.forEach(n => { by[n.id] = n; }); const hub = m.liveHubs(g);"
            + (
                " const stop = id => m.hoverStop(by[id], hub); const walk = g.edges.filter(e => m.hoverWalks(e, stop));"
                if hover
                else " const stop = id => m.stopsChain(by[id]) || hub.has(id); const walk = g.edges;"
            )
            + f" return [[...hub], [...m.linkChain(walk, {json.dumps(link[0])}, {json.dumps(link[1])}, stop).boxes]]; }})(a)"
        )
        return self.run_js(call, {"nodes": nodes, "edges": edges})

    def test_cache_stops_a_chain(self) -> None:
        # why: a .cache/ store feeds no content, so the line to publish_draft.py lights its own outputs only
        self.assertEqual(
            self.run_js(
                "a.map(m.isCache)",
                [
                    {"label": "<main checkout>/.cache/hart/schematic"},
                    {"label": ".cache/panel-stamps (per checkout)"},
                    {"label": "panel stamps", "path": ".cache/panel-stamps"},
                    {"label": "docs/cache_notes.md", "path": "docs/cache_notes.md"},
                    None,
                ],
            ),
            [True, True, True, False, False],
        )
        nodes = [node("staging"), node("publish"), node("pdf"), node("tables_build"), node("tables")]
        nodes.append(node("cache", "structured", label=".cache/hart/schematic"))
        pairs = [("staging", "publish"), ("publish", "pdf"), ("publish", "cache"), ("cache", "tables_build")]
        pairs.append(("tables_build", "tables"))
        _, lit = self.chain(nodes, [{"from": a, "to": b} for a, b in pairs], ("staging", "publish"))
        self.assertIn("cache", lit)  # the cache itself still lights, as an end
        self.assertIn("pdf", lit)  # publish's own output
        for past in ("tables_build", "tables"):
            self.assertNotIn(past, lit)  # reached only through the cache

    def test_hovered_line_stops_at_hubs(self) -> None:
        # why: a hovered line's chain stops at a hub (HUB_OUT or more links out, one in)
        edges = (
            [{"from": "s", "to": "h"}]
            + [{"from": "h", "to": f"o{i}"} for i in range(6)]
            + [{"from": "r", "to": f"p{i}"} for i in range(6)]
            + [{"from": "q", "to": "q"}]
            + [{"from": "q", "to": f"p{i % 5}"} for i in range(6)]
        )
        # r feeds six but nothing feeds it; q feeds five distinct boxes (one twice) and only itself feeds it
        self.assertEqual(self.run_js("[...m.hubs(a)]", edges), ["h"])
        pairs = [("staging", "route"), ("route", "plan"), ("route", "devices")]
        pairs += [("devices", f"d{i}") for i in range(5)] + [("devices", "tables")]
        pairs += [("tables", f"t{i}") for i in range(5)] + [("tables", "tables_page")]
        ids = sorted({x for pair in pairs for x in pair})
        hub, lit = self.chain([node(i) for i in ids], [{"from": a, "to": b} for a, b in pairs], ("staging", "route"))
        self.assertEqual(sorted(hub), ["devices", "tables"])
        self.assertIn("plan", lit)  # route's output
        self.assertIn("devices", lit)  # the hub the chain meets lights, as an end
        for past in ("tables", "tables_page"):
            self.assertNotIn(past, lit)  # reached only through a hub

    def test_hover_skips_side_links_and_runners(self) -> None:
        # why: a hovered line's chain stops at runners and hubs and walks no side link or bridged link
        hub = "new Set(['h'])"
        self.assertEqual(
            self.run_js(
                f"a.map(n => m.hoverStop(n, {hub}))",
                [{"id": "r", "runner": True}, {"id": "h"}, {"id": "x", "kind": "human"}, {"id": "p"}],
            ),
            [True, True, True, False],
        )
        self.assertEqual(
            self.run_js(
                "a.map(e => m.hoverWalks(e, id => id === 'h'))",
                [{"side": "check"}, {"via": ["q", "h"]}, {"via": ["q"]}, {}],
            ),
            [False, False, True, True],
        )
        nodes = [node("signals_build"), node("signals"), node("cats_panel"), node("promo"), node("runner_x")]
        nodes += [node("check", runner=True), node("store")]
        edges = [
            {"from": "signals_build", "to": "signals"},
            {"from": "signals", "to": "cats_panel"},
            {"from": "signals", "to": "check", "side": "check"},
            {"from": "check", "to": "promo"},
            {"from": "store", "to": "signals_build", "side": "pull"},
            {"from": "signals", "to": "runner_x", "via": ["check"]},
        ]
        _, lit = self.chain(nodes, edges, ("signals_build", "signals"), hover=True)
        self.assertIn("cats_panel", lit)  # signals' reader
        for past in ("check", "promo", "store", "runner_x"):
            self.assertNotIn(past, lit)
        page = MAP.render({"domains": DOMAINS, "nodes": nodes, "edges": edges})
        self.assertIn('"side":"pull"', page)  # the page carries both marks, or the hover cannot see them
        self.assertIn('"runner":true', page)

    def test_code_links_cover_every_submodule(self) -> None:
        links = MAP.code_links()
        self.assertEqual(links[""], "https://github.com/lnevo/hart/blob/main/")
        self.assertEqual(links["external/sts-docker"], "https://github.com/lnevo/sts-docker/blob/HEAD/")
        self.assertEqual(len(links) - 1, (ROOT / ".gitmodules").read_text().count("[submodule "))


class PageTest(unittest.TestCase):
    data: dict
    page: str

    @classmethod
    def setUpClass(cls) -> None:
        # why: the real graph's plain page is rendered once for the tests that only read it
        cls.data = MAP.load(MAP.GRAPH)
        cls.page = MAP.render(cls.data)

    def test_check_builds_both_pages_and_writes_nothing(self) -> None:
        # why: the check check.sh and CI run draws both pages in memory and writes no file
        with (
            unittest.mock.patch.object(MAP, "write_page") as write,
            unittest.mock.patch.object(MAP, "build", wraps=MAP.build) as build,
        ):
            rc, out, err = run_main(["--check"])
        self.assertEqual(rc, 0, err)
        self.assertIn("both pages build", out)
        write.assert_not_called()
        self.assertEqual(sorted(c.kwargs["public"] for c in build.call_args_list), [False, True])

    def test_check_refuses_an_out_file(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            MAP.main(["--check", "--public", "--out", "x.html"])
        self.assertEqual(stop.exception.code, 2)

    def test_public_needs_out(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            MAP.main(["--public"])
        self.assertEqual(stop.exception.code, 2)

    def test_plain_build_writes_both_local_pages(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            unittest.mock.patch.object(MAP, "PAGE", Path(tmp, "docs/index.html")),
            unittest.mock.patch.object(MAP, "SITE_PAGE", Path(tmp, "www/library/pipeline-map.html")),
        ):
            rc, out, err = run_main([])
            self.assertEqual(rc, 0, err)
            docs, site = MAP.PAGE.read_text(), MAP.SITE_PAGE.read_text()
        self.assertNotIn("data-ops-header", docs)
        self.assertIn("data-ops-header", site)
        self.assertIn('href="repository-guide.html"', site)
        self.assertEqual(out.count("wrote "), 2)

    def test_relative_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp):
            rc, out, err = run_main(["--public", "--out", "map.html"])
            self.assertEqual(rc, 0, err)
            self.assertIn("map.html", out)
            self.assertTrue(Path("map.html").read_text().startswith("<!doctype html>"))

    def test_site_page_is_the_checked_public_copy(self) -> None:
        page = MAP.site_page()
        self.assertIn("data-ops-header", page)
        self.assertIn(f'href="{MAP.SITE_BACK}"', page)

    def test_site_page_refuses_a_broken_graph(self) -> None:
        data = json.loads(MAP.graph_text(MAP.graph()))
        data["edges"].append({"from": data["nodes"][0]["id"], "to": "gone"})
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp, "g.json")
            graph.write_text(json.dumps(data))
            with self.assertRaisesRegex(MAP.GraphError, "to end is not a node"):
                MAP.site_page(graph)

    def test_a_page_that_lost_its_parts_fails_its_check(self) -> None:
        data, page = self.data, self.page
        MAP.check_page(page, data, site=False)
        cases = (
            (page.replace("const DATA = ", "const XDATA = "), "no graph data"),
            (
                page.replace(MAP.script_text(), ""),
                "does not inline " + re.escape(", ".join(p.name for p in MAP.SCRIPTS)) + "$",
            ),
            (page.replace(MAP.script_parts()[1][1], ""), r"does not inline pipeline_map_helpers\.js$"),
            (
                page.replace(MAP.script_text(), "".join(t for _, t in MAP.script_parts()[::-1])),
                "in order, as one script",
            ),
            (page + "__DATA__", "placeholders: __DATA__"),
            (page.replace('{"nodes":[{', '{"nodes":[{"id":"extra"},{', 1), r"holds \d+ nodes, the graph \d+"),
            (
                page.replace('{"nodes":[{', '{"nodes":[{"id":"extra"},{', 1).replace('"x":0}', '"x":0}', 1),
                r"not in the graph extra",
            ),
            (page.replace('"edges":[{', '"edges":[{"to":"y"},{', 1), "malformed entry"),
        )
        for broken, why in cases:
            with self.subTest(why=why), self.assertRaisesRegex(MAP.GraphError, why):
                MAP.check_page(broken, data, site=False)
        with self.assertRaisesRegex(MAP.GraphError, "no site header"):
            MAP.check_page(page, data, site=True)

    def test_a_swapped_box_fails_even_when_the_counts_match(self) -> None:
        data = self.data
        first, second = data["nodes"][0]["id"], data["nodes"][1]["id"]
        swapped = {**data, "nodes": [data["nodes"][1], *data["nodes"][1:]]}  # first box gone, second twice
        page = MAP.render(swapped)
        with self.assertRaisesRegex(MAP.GraphError, f"missing {re.escape(first)}"):
            MAP.check_page(page, data, site=False)
        self.assertIn(second, page)

    def test_check_fails_when_git_tracks_a_built_page(self) -> None:
        tracked = MAP.tracked_paths() | {"www/library/pipeline-map.html"}
        with unittest.mock.patch.object(MAP, "tracked_paths", return_value=tracked):
            rc, _, err = run_main(["--check"])
        self.assertEqual(rc, 1)
        self.assertIn("git rm --cached www/library/pipeline-map.html", err)

    def test_another_graph_needs_an_out_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp, "g.json")
            graph.write_text(MAP.graph_text(MAP.graph()))
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                MAP.main(["--graph", str(graph)])
            self.assertEqual(stop.exception.code, 2)

    def test_json_prints_the_derived_graph(self) -> None:
        rc, out, err = run_main(["--json"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out), json.loads(MAP.graph_text(MAP.graph())))

    def test_check_refuses_a_tracked_copy_of_the_old_graph_file(self) -> None:
        tracked = MAP.tracked_paths() | {"docs/pipeline-map/pipeline_map.json"}
        with unittest.mock.patch.object(MAP, "tracked_paths", return_value=tracked):
            rc, _, err = run_main(["--check"])
        self.assertEqual(rc, 1)
        self.assertIn("git rm --cached docs/pipeline-map/pipeline_map.json", err)
        self.assertIn("into factory/pipeline/map/<lane>.toml", err)

    def test_a_write_that_fails_is_a_graph_error_and_exit_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp, "file")
            blocker.write_text("not a folder")
            with self.assertRaisesRegex(MAP.GraphError, "cannot write"):
                MAP.write_page(blocker / "map.html", "<p>page</p>")
            rc, _, err = run_main(["--out", str(blocker / "map.html")])
            self.assertEqual(rc, 1)
            self.assertIn("pipeline map: cannot write", err)
            self.assertNotIn("Traceback", err)

    def test_public_page_rejects_a_leak_anywhere(self) -> None:
        with self.assertRaisesRegex(MAP.GraphError, "leak check rejects: localhost"):
            MAP.check_public_page("<p>see localhost:8760</p>")

    def test_public_copy_passes_the_site_leak_check(self) -> None:
        spec = importlib.util.spec_from_file_location("prep", ROOT / "www/scripts/prepare_site.py")
        prep = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(prep)
        page = MAP.render(MAP.public_copy(MAP.load(MAP.GRAPH)), "../library/repository-guide.html")
        hits = [line[:120] for line in page.splitlines() if prep.LEAK_PATTERNS.search(line)]
        self.assertEqual(hits, [])
        self.assertIn('href="../library/repository-guide.html"', page)
        self.assertIn("car-cards workspace", page)

    def test_page_escapes_text(self) -> None:
        g = {
            "domains": DOMAINS,
            "nodes": [node("x", desc="<script>alert(1)</script>"), node("y")],
            "edges": [{"from": "x", "to": "y"}],
            "updated": "",
        }
        page = MAP.render(g)
        self.assertNotIn("<script>alert(1)", page)


if __name__ == "__main__":
    unittest.main()
