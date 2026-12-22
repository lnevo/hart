"""The pipeline map's graph checks (factory/repo/build_pipeline_map.py); its drawing tests are test_pipeline_map_draw.py."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from pipeline_map_fixtures import DOMAINS, MAP, ROOT, load, node, run_main

_SPEC = importlib.util.spec_from_file_location("map_draw_gate_for_map", ROOT / "factory/ci/map_draw_gate.py")
assert _SPEC is not None and _SPEC.loader is not None
GATE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(GATE)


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

    def test_the_graph_fingerprint_is_current(self) -> None:
        want = GATE.fingerprint(MAP.load(MAP.GRAPH))
        got = GATE.FINGERPRINT.read_text(encoding="utf-8").strip()
        self.assertEqual(got, want, "the graph changed: python3 factory/ci/map_draw_gate.py --write-fingerprint")

    def test_the_fingerprint_leaves_out_the_updated_date(self) -> None:
        g = {"updated": "2026-12-01", "nodes": [node("x")], "edges": []}
        self.assertEqual(GATE.fingerprint(g), GATE.fingerprint(g | {"updated": "2026-12-22"}))
        self.assertNotEqual(GATE.fingerprint(g), GATE.fingerprint(g | {"edges": [{"from": "x", "to": "x"}]}))

    def test_the_real_map_has_two_runners(self) -> None:
        runners = sorted(n["id"] for n in MAP.load(MAP.GRAPH)["nodes"] if n.get("runner"))
        self.assertEqual(runners, ["factory/check.sh", "jmri/build/schematic/build_panels.sh"])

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


if __name__ == "__main__":
    unittest.main()
