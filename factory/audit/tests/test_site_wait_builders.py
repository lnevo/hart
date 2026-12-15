"""The site wait list's builder rows: docs/hosts/DEPLOY.md, G0c."""

from __future__ import annotations

import importlib.util
import re
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    hartlib.root.use("tools/hosts/deploy")
    import site_wait


class SiteWaitBuildersTest(unittest.TestCase):
    def test_every_generator_that_writes_www_data_is_a_builder_row(self) -> None:
        spec = importlib.util.spec_from_file_location("pq", hartlib.root.REPO_ROOT / "factory/repo/pipeline_query.py")
        assert spec and spec.loader
        pq = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pq)
        graph = pq.load_graph(pq.BUILD.GRAPH)
        nodes = {n["id"]: n for n in graph["nodes"]}
        writers = {
            nodes[e["from"]]["path"]
            for e in graph["edges"]
            if (nodes[e["to"]].get("path") or "").startswith("www/data")
            and nodes[e["from"]]["kind"] == "generator"
            and nodes[e["from"]].get("path")
        }
        self.assertTrue(writers)
        missing = sorted(p for p in writers if site_wait.kind(site_wait.Change(p), frozenset()) != site_wait.BUILDER)
        self.assertEqual([], missing, "add them as builder rows of tools/hosts/deploy/site_wait.csv")

    def test_every_tool_the_site_build_loads_by_path_is_a_builder_row(self) -> None:
        # why: site_views.py and prepare_site.py load or run repo tools outside www/scripts by path; the graph
        # above misses those, so a change to one would deploy the site without waiting for main's run.
        root = hartlib.root.REPO_ROOT
        loaded = set()
        for rel in ("www/scripts/site_views.py", "www/scripts/prepare_site.py"):
            text = (root / rel).read_text(encoding="utf-8")
            loaded |= {p for p in LOADED_PATH.findall(text) if (root / p).is_file()}
        self.assertIn("factory/repo/build_pipeline_map.py", loaded)
        missing = sorted(p for p in loaded if site_wait.kind(site_wait.Change(p), frozenset()) != site_wait.BUILDER)
        self.assertEqual([], missing, "add them as builder rows of tools/hosts/deploy/site_wait.csv")


LOADED_PATH = re.compile(r"[\"']([\w.-]+(?:/[\w.-]+)+\.(?:py|sh|js))[\"']")


if __name__ == "__main__":
    unittest.main()
