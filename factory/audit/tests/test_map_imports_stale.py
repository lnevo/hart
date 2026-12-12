from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
import unittest.mock
from typing import Any
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def _load(name: str, path: str = "") -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / (path or f"factory/pipeline/{name}.py"))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


hartlib.root.use("factory/pipeline")
import map_imports as IMPORTS  # noqa: E402
import map_stale as STALE  # noqa: E402


def node(path: str, kind: str = "generator") -> dict:
    return {"id": path, "path": path, "kind": kind}


class Tree(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def put(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")


class ImportLane(Tree):
    def test_sibling_relative_and_package_imports(self):
        self.put("d/a.py", "import b\nfrom . import c\nfrom pkg.mod import thing\nimport os\n")
        self.put("d/b.py", "")
        self.put("d/c.py", "")
        self.put("tools/hartlib/src/pkg/mod.py", "")
        known = {"d/a.py", "d/b.py", "d/c.py", "tools/hartlib/src/pkg/mod.py"}
        self.assertEqual(
            IMPORTS.imported_files("d/a.py", known, self.root),
            ["d/b.py", "d/c.py", "tools/hartlib/src/pkg/mod.py"],
        )

    def test_a_domain_library_folder_is_searched_like_hartlib(self):
        self.put("d/a.py", "from hartops import operations\n")
        self.put("ops/lib/hartops/operations.py", "")
        known = {"d/a.py", "ops/lib/hartops/operations.py"}
        self.assertEqual(IMPORTS.imported_files("d/a.py", known, self.root), ["ops/lib/hartops/operations.py"])

    def test_the_script_folder_wins_over_the_repo_root_and_a_top_level_relative_import_resolves(self):
        self.put("d/util.py", "")
        self.put("util.py", "")
        self.put("d/a.py", "import util\n")
        self.put("top.py", "from . import util\n")
        self.assertEqual(IMPORTS.imported_files("d/a.py", {"d/util.py", "util.py", "d/a.py"}, self.root), ["d/util.py"])
        self.assertEqual(IMPORTS.imported_files("top.py", {"util.py", "top.py"}, self.root), ["util.py"])

    def test_a_missing_drawn_list_is_an_import_lane_error(self):
        with self.assertRaises(IMPORTS.MapImportsError):
            IMPORTS.read_drawn(self.root / "none.csv")

    def test_unparsable_source_gives_nothing(self):
        self.put("d/a.py", "print 'jython'\n")
        self.assertEqual(IMPORTS.imported_files("d/a.py", {"d/a.py"}, self.root), [])

    def test_link_runs_from_the_imported_file_to_the_importer_and_skips_a_drawn_pair(self):
        self.put("d/a.py", "import b\nimport c\n")
        self.put("d/b.py", "")
        self.put("d/c.py", "")
        data = {
            "nodes": [node("d/a.py"), node("d/b.py"), node("d/c.py")],
            "edges": [{"from": "d/a.py", "to": "d/c.py", "label": "runs"}],
        }
        out = IMPORTS.regenerate(data, self.root)["edges"]
        self.assertEqual(
            out[1:], [{"from": "d/b.py", "to": "d/a.py", "label": "imports", "gen": "imports", "quiet": True}]
        )

    def test_only_the_listed_pairs_are_drawn_always(self):
        self.put("d/a.py", "import b\nimport c\n")
        self.put("d/b.py", "")
        self.put("d/c.py", "")
        data = {"nodes": [node("d/a.py"), node("d/b.py"), node("d/c.py")], "edges": []}
        with unittest.mock.patch.object(IMPORTS, "read_drawn", return_value={("d/b.py", "d/a.py")}):
            out = IMPORTS.regenerate(data, self.root)["edges"]
        self.assertEqual({e["from"]: e.get("quiet", False) for e in out}, {"d/b.py": False, "d/c.py": True})


class StaleLinks(Tree):
    def graph(self, *edges):
        return {
            "nodes": [node("s.py"), node("h.py"), node("data/x.csv", "structured")],
            "edges": [{"from": a, "to": b} for a, b in edges],
        }

    def test_link_the_script_names_is_fine_and_one_it_does_not_is_stale(self):
        self.put("s.py", 'open("data/x.csv")\n')
        self.put("h.py", "pass\n")
        data = self.graph(("data/x.csv", "s.py"), ("h.py", "data/x.csv"))
        self.assertEqual(STALE.stale_links(data, IMPORTS.imported_files, self.root), [("h.py", "data/x.csv")])

    def test_a_pointer_link_is_not_judged_because_it_carries_no_content(self):
        self.put("h.py", "pass\n")
        data = self.graph(("h.py", "data/x.csv"))
        data["edges"][0]["side"] = "pointer"
        self.assertEqual(STALE.stale_links(data, IMPORTS.imported_files, self.root), [])
        data["edges"][0]["side"] = "check"
        self.assertEqual(STALE.stale_links(data, IMPORTS.imported_files, self.root), [("h.py", "data/x.csv")])

    def test_a_script_in_a_submodule_is_not_judged_whether_or_not_it_is_checked_out(self):
        self.put("external/sub/s.py", "pass\n")
        data = {
            "nodes": [node("external/sub/s.py"), node("data/x.csv", "structured")],
            "edges": [{"from": "external/sub/s.py", "to": "data/x.csv"}],
        }
        self.assertEqual(STALE.stale_links(data, IMPORTS.imported_files, self.root), [])

    def test_an_imported_helper_counts(self):
        self.put("h.py", "import s\n")
        self.put("s.py", 'X = "x.csv"\n')
        data = self.graph(("h.py", "data/x.csv"))
        self.assertEqual(STALE.stale_links(data, IMPORTS.imported_files, self.root), [])

    def test_names_match_on_boundaries_and_generic_names_need_a_path_or_quotes(self):
        self.put("h.py", "see run_data.csv.bak and the index.html page\n")
        self.put("s.py", 'x = "web/index.html"; y = "run_data.csv"\n')
        data = {
            "nodes": [
                node("h.py"),
                node("s.py"),
                node("data/run_data.csv", "structured"),
                node("web/index.html", "structured"),
            ],
            "edges": [
                {"from": "data/run_data.csv", "to": "h.py"},
                {"from": "web/index.html", "to": "h.py"},
                {"from": "data/run_data.csv", "to": "s.py"},
                {"from": "web/index.html", "to": "s.py"},
            ],
        }
        self.assertEqual(
            STALE.stale_links(data, IMPORTS.imported_files, self.root),
            [("h.py", "data/run_data.csv"), ("h.py", "web/index.html")],
        )

    def test_baseline_may_only_shrink(self):
        self.assertEqual(STALE.problems([("a", "b")], {("a", "b")}), [])
        self.assertEqual(len(STALE.problems([("a", "b")], set())), 1)
        self.assertEqual(len(STALE.problems([], {("a", "b")})), 1)

    def test_the_real_map_matches_its_baseline(self):
        bpm = _load("bpm_stale", "factory/repo/build_pipeline_map.py")
        self.assertEqual(bpm.STALE.check(bpm.load(), bpm.IMPORTS_LANE.imported_files), [])


if __name__ == "__main__":
    unittest.main()
