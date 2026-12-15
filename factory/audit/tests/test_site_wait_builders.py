"""The site wait list's builder rows: docs/hosts/DEPLOY.md, G0c."""

from __future__ import annotations

import importlib.util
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


if __name__ == "__main__":
    unittest.main()
