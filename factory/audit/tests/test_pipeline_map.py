"""The pipeline map's graph checks, its layout on the repo's graph and its pages (factory/repo/build_pipeline_map.py)."""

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
from pathlib import Path

from pipeline_map_fixtures import DOMAINS, MAP, NODE, ROOT, LayoutCase, js_layout, load, node, run_main


class GraphChecksTest(unittest.TestCase):
    def test_dangling_edge_is_named(self) -> None:
        with self.assertRaisesRegex(MAP.GraphError, "to end is not a node"):
            load([node("x")], [{"from": "x", "to": "y"}])

    def test_unknown_kind_and_domain(self) -> None:
        with self.assertRaisesRegex(MAP.GraphError, "kind 'script'.*\n.*domain 'c'"):
            load([node("x", kind="script", domain="c")], [])

    def test_missing_tracked_path_is_a_warning_unless_local(self) -> None:
        data = load(
            [node("x", path="no/such/file.csv"), node("y", path="no/such/y.csv", local=True)],
            [{"from": "x", "to": "y"}],
        )
        warned = MAP.path_warnings(data)
        self.assertEqual(len(warned), 1)
        self.assertIn("node 'x': path no/such/file.csv does not exist in git", warned[0])

    def test_isolated_node_and_shared_path(self) -> None:
        with self.assertRaisesRegex(MAP.GraphError, "node 'z' has no links"):
            load([node("x"), node("y"), node("z")], [{"from": "x", "to": "y"}])
        with self.assertRaisesRegex(MAP.GraphError, "path tools/ops/ is already node .x."):
            load([node("x", path="tools/ops"), node("y", path="tools/ops/")], [{"from": "x", "to": "y"}])

    def test_path_outside_repo(self) -> None:
        for bad in ("/etc/hosts", "../hart/tools"):
            with self.assertRaisesRegex(MAP.GraphError, "outside the repo"):
                load([node("x", path=bad), node("y")], [{"from": "x", "to": "y"}])

    def test_domain_without_colour(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "g.json"
            p.write_text(json.dumps({"domains": [{"id": "a", "label": "A"}], "nodes": [node("x")], "edges": []}))
            with self.assertRaisesRegex(MAP.GraphError, "lacks color"):
                MAP.load(p)

    def test_malformed_edge_is_reported_not_raised(self) -> None:
        with self.assertRaisesRegex(MAP.GraphError, "lacks a from or to end"):
            load([node("x"), node("y")], [{"form": "x", "to": "y"}])

    def test_repo_graph_loads_and_both_pages_build(self) -> None:
        """The committed map: every tracked path exists, and both pages draw from it and pass their checks (the pages
        are built, not committed: ADR-036)."""
        data = MAP.load(MAP.GRAPH)
        for public in (False, True):
            page = MAP.build(data, public, MAP.SITE_BACK if public else "")
            self.assertIn(f"{len(data['nodes'])} boxes, {len(data['edges'])} links", page)

    def test_every_box_is_in_the_lane_of_the_domain_that_owns_its_path(self) -> None:
        data = MAP.load(MAP.GRAPH)
        self.assertEqual(MAP.lane_problems(data), [])
        self.assertEqual([d["id"] for d in data["domains"]], [d.id for d in MAP.DOMAINS.load().domains if d.lane])
        wrong = json.loads(MAP.graph_text(data))
        box = next(n for n in wrong["nodes"] if n.get("path") == "tools/env/hart.env.example")
        box["domain"] = "layout"
        found = MAP.lane_problems(wrong)
        self.assertEqual(len(found), 1)
        self.assertIn("owned by core, not layout; move the box to core.toml", found[0])

    def test_presets_name_a_node_and_steps(self) -> None:
        g = {"domains": DOMAINS, "nodes": [node("x"), node("y")], "edges": [{"from": "x", "to": "y"}]}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "g.json"
            p.write_text(json.dumps({**g, "presets": [{"label": "X", "focus": "x", "up": 1, "down": "all"}]}))
            MAP.load(p)
            p.write_text(json.dumps({**g, "presets": [{"label": "Z", "focus": "z", "up": -1, "down": 1}]}))
            with self.assertRaisesRegex(MAP.GraphError, "preset 1 needs a label and a focus(.|\n)*up must be"):
                MAP.load(p)
            p.write_text(json.dumps({**g, "presets": ["x", {"label": "X", "focus": "x", "up": True, "down": 0}]}))
            with self.assertRaisesRegex(MAP.GraphError, "preset 1 must be an object(.|\n)*'X': up must be"):
                MAP.load(p)

    def test_repeated_node_and_edge(self) -> None:
        with self.assertRaisesRegex(MAP.GraphError, "listed twice"):
            load([node("x"), node("x")], [])
        with self.assertRaisesRegex(MAP.GraphError, "edge x -> y is listed twice"):
            load([node("x"), node("y")], [{"from": "x", "to": "y"}, {"from": "x", "to": "y"}])

    def test_check_warns_on_an_untracked_path_and_passes(self) -> None:
        with unittest.mock.patch.object(MAP, "path_warnings", return_value=["node 'x': path a does not exist"]):
            rc, out, err = run_main(["--check"])
        self.assertEqual(rc, 0, err)
        self.assertIn("pipeline map: warning: node 'x': path a does not exist", err)
        self.assertIn("1 warnings", out)


@unittest.skipUnless(NODE, "node is not installed")
class LayoutTest(LayoutCase):
    def test_nodes_stay_in_their_lane_without_overlap(self) -> None:
        for graph in (self.graph(), json.loads(MAP.graph_text(MAP.graph()))):
            lay = js_layout(graph)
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
        """layout and pathSegments on the repo's graph, compact and full: no link's drawn curve passes through a box
        other than its own two ends (sampled along each segment)."""
        script = r"""
const m = require(process.argv[1]); const g = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const out = {};
for (const geo of ['NARROW', 'WIDE']) {
  const nodes = g.nodes.filter(n => !n.status || n.status === 'live').map(n => geo === 'NARROW' ? { ...n, desc: '', path: '' } : n);
  const ids = new Set(nodes.map(n => n.id));
  const lay = m.layout(nodes, g.edges.filter(e => ids.has(e.from) && ids.has(e.to)), g.domains, 0, m[geo]);
  const bad = new Set();
  for (const e of lay.edges) for (const [p, c1, c2, q] of m.pathSegments(e.pts)) for (let t = 0.02; t < 1; t += 0.04) {
    const u = 1 - t, x = c1 ? u*u*u*p[0] + 3*u*u*t*c1[0] + 3*u*t*t*c2[0] + t*t*t*q[0] : p[0] + t * (q[0] - p[0]);
    const y = c1 ? u*u*u*p[1] + 3*u*u*t*c1[1] + 3*u*t*t*c2[1] + t*t*t*q[1] : p[1] + t * (q[1] - p[1]);
    for (const n of lay.nodes) if (n.id !== e.from && n.id !== e.to && x > n.x + 1 && x < n.x + n.w - 1 && y > n.y + 1 && y < n.y + n.h - 1) bad.add(e.from + ' -> ' + e.to + ' over ' + n.id);
  }
  out[geo] = [...bad].slice(0, 5);
}
process.stdout.write(JSON.stringify(out));"""
        out = json.loads(
            subprocess.run(
                [NODE, "-e", script, str(MAP.LAYOUT_JS), str(MAP.graph_file())],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        self.assertEqual(out, {"NARROW": [], "WIDE": []})

    def test_cache_stops_a_chain(self) -> None:
        """isCache: a .cache/ store saves time and feeds no content, so on the real map the line from staging.json to
        publish_draft.py (which writes the schematic cache) lights publish_draft's own outputs, not all tables.xml feeds."""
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
        # the map is read from its file: passed on the command line it is over Linux's per-argument limit
        call = (
            "(g => { const by = {}; g.nodes.forEach(n => { by[n.id] = n; });"
            " return [...m.linkChain(g.edges, 'jmri/layouts/hart/data/schematic/inputs/staging.json',"
            " 'jmri/build/schematic/publish_draft.py', id => m.stopsChain(by[id])).boxes]; })"
            "(JSON.parse(require('fs').readFileSync(a, 'utf8')))"
        )
        lit = self.run_js(call, str(MAP.graph_file()))
        self.assertIn("ext:schematic-cache", lit)  # the cache itself still lights, as an end
        self.assertIn("docs/ops/schematic-system-draft.pdf", lit)  # publish_draft's own output
        for past in ("jmri/build/schematic/build_tables.py", "jmri/layouts/hart/output/tables.xml"):
            self.assertNotIn(past, lit)  # reached only through the cache

    def test_hovered_line_stops_at_hubs(self) -> None:
        """hubs: a box with HUB_OUT or more links out and one in is a hub; on the real map a hovered line's chain stops
        at hubs, so the line from staging.json to build_main_route.py lights its own pipeline, not what tables.xml feeds."""
        edges = (
            [{"from": "s", "to": "h"}]
            + [{"from": "h", "to": f"o{i}"} for i in range(6)]
            + [{"from": "r", "to": f"p{i}"} for i in range(6)]
            + [{"from": "q", "to": "q"}]
            + [{"from": "q", "to": f"p{i % 5}"} for i in range(6)]
        )
        # r feeds six but nothing feeds it; q feeds five distinct boxes (one twice) and only itself feeds it
        self.assertEqual(self.run_js("[...m.hubs(a)]", edges), ["h"])
        call = (
            "(g => { const by = {}; g.nodes.forEach(n => { by[n.id] = n; });"
            " const hub = m.liveHubs(g);"
            " return [[...hub], [...m.linkChain(g.edges, 'jmri/layouts/hart/data/schematic/inputs/staging.json',"
            " 'jmri/build/schematic/build_main_route.py', id => m.stopsChain(by[id]) || hub.has(id)).boxes]]; })"
            "(JSON.parse(require('fs').readFileSync(a, 'utf8')))"
        )
        hub, lit = self.run_js(call, str(MAP.graph_file()))
        self.assertIn("jmri/layouts/hart/output/tables.xml", hub)
        self.assertIn("jmri/layouts/hart/data/schematic/plan_generated.json", lit)  # build_main_route's output
        self.assertTrue(set(hub) & set(lit))  # the hub the chain meets lights, as an end (the device master)
        for past in ("jmri/layouts/hart/output/tables.xml", "www/scripts/tables_page.py"):
            self.assertNotIn(past, lit)  # reached only through a hub

    def test_hover_skips_side_links_and_runners(self) -> None:
        """hoverStop, hoverWalks: a hovered line's chain stops at runners and hubs and does not walk side links or a
        link bridged over a stop; on the real map every side value is known, and a line out of build_signals.py no
        longer reaches through the Store pull or the page captures."""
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
        graph = json.loads(MAP.graph_text(MAP.graph()))
        self.assertLessEqual({e["side"] for e in graph["edges"] if "side" in e}, set(MAP.SIDES))
        self.assertEqual(
            sorted(n["id"] for n in graph["nodes"] if n.get("runner")),
            ["factory/check.sh", "jmri/build/schematic/build_panels.sh"],
        )
        call = (
            "(g => { const by = {}; g.nodes.forEach(n => { by[n.id] = n; }); const hub = m.liveHubs(g);"
            " const stop = id => m.hoverStop(by[id], hub);"
            " const live = g.edges.filter(e => by[e.from].status === 'live' && by[e.to].status === 'live');"
            " return [...m.linkChain(live.filter(e => m.hoverWalks(e, stop)), 'jmri/build/schematic/build_signals.py',"
            " 'jmri/layouts/hart/data/schematic/signals.json', stop).boxes]; })"
            "(JSON.parse(require('fs').readFileSync(a, 'utf8')))"
        )
        lit = self.run_js(call, str(MAP.graph_file()))
        page = MAP.render(graph)  # the page carries both marks, or the hover cannot see them
        self.assertIn('"side":"pull"', page)
        self.assertIn('"runner":true', page)
        self.assertIn("jmri/build/schematic/build_cats_panel.py", lit)  # signals.json's reader
        # split_store.py is no longer one of them: build_signals.py's plan comes from build_device_map.py, whose head
        # pins come by content from the SML snapshot (sml_resolved.json -> hartlib.layout.head_lamps), a twin run of the
        # built tables, so the chain reaches build_tables.py and its imports with no side link walked.
        for past in ("tools/promo/tiktok_promo.py", "factory/check.sh"):
            self.assertNotIn(past, lit)

    def test_code_links_cover_every_submodule(self) -> None:
        links = MAP.code_links()
        self.assertEqual(links[""], "https://github.com/lnevo/hart/blob/main/")
        self.assertEqual(links["external/sts-docker"], "https://github.com/lnevo/sts-docker/blob/HEAD/")
        self.assertEqual(len(links) - 1, (ROOT / ".gitmodules").read_text().count("[submodule "))


class PageTest(unittest.TestCase):
    def test_check_builds_both_pages_and_writes_nothing(self) -> None:
        """The check check.sh and CI run: both pages drawn in memory and checked, no file written or compared."""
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
        data = MAP.load(MAP.GRAPH)
        page = MAP.render(data)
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
        data = MAP.load(MAP.GRAPH)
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
        spec = importlib.util.spec_from_file_location("prep", ROOT / "www/scripts/prepare_github_pages.py")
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
