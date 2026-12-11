"""factory/pipeline/map_sources.py: the pipeline map's hand-kept part read from per-lane declarations, on a small
fixture, and the order the derived graph lists boxes and links in."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
_spec = importlib.util.spec_from_file_location("map_sources", ROOT / "factory/pipeline/map_sources.py")
assert _spec is not None and _spec.loader is not None
MS = importlib.util.module_from_spec(_spec)
sys.modules["map_sources"] = MS
_spec.loader.exec_module(MS)

FILES = {
    "domains.toml": '[[domain]]\nid = "a"\nlabel = "A"\ncolor = "#000"\n\n'
    '[[domain]]\nid = "b"\nlabel = "B"\ncolor = "#111"\n',
    "presets.toml": '[[preset]]\nlabel = "Start"\nfocus = "x.csv"\nup = 1\ndown = "all"\nline = ["x.csv", "t.py"]\n',
    # lane b first in the folder listing order, so the domains file is what orders the lanes
    "b.toml": '[[node]]\nid = "out.json"\nlabel = "out"\nkind = "output"\nstatus = "live"\npath = "out.json"\n'
    'desc = "Built."\n\n'
    '[[link]]\nfrom = "gen.py"\nto = "out.json"\nlabel = "writes"\n',
    "a.toml": '[[node]]\nid = "x.csv"\nlabel = "x.csv"\nkind = "structured"\nstatus = "live"\npath = "x.csv"\n'
    'desc = "Data."\nlinks = [\n  { to = "t.py", label = "reads" },\n'
    '  { to = "c.sh", label = "check", side = "check" },\n]\n\n'
    '[[node]]\nid = "host:pi"\nlabel = "Pi"\nkind = "host"\nstatus = "live"\ndomain = "a"\npath = ""\nlocal = true\n'
    'desc = "A host."\n',
}


class Fixture(unittest.TestCase):
    def folder(self, **changes: str | None) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name, text in {**FILES, **changes}.items():
            if text is not None:
                (root / name).write_text(text, encoding="utf-8")
        return root


class ReadTest(Fixture):
    def test_the_fixture_reads_as_the_graph(self) -> None:
        g = MS.read_sources(self.folder(), updated="2026-11-29")
        self.assertEqual(g["updated"], "2026-11-29")
        self.assertEqual([d["id"] for d in g["domains"]], ["a", "b"])
        self.assertEqual(
            g["presets"], [{"label": "Start", "focus": "x.csv", "up": 1, "down": "all", "line": ["x.csv", "t.py"]}]
        )
        self.assertEqual(
            g["nodes"],
            [
                {
                    "id": "x.csv",
                    "label": "x.csv",
                    "kind": "structured",
                    "status": "live",
                    "domain": "a",
                    "desc": "Data.",
                    "path": "x.csv",
                },
                {
                    "id": "host:pi",
                    "label": "Pi",
                    "kind": "host",
                    "status": "live",
                    "domain": "a",
                    "desc": "A host.",
                    "path": "",
                    "local": True,
                },
                {
                    "id": "out.json",
                    "label": "out",
                    "kind": "output",
                    "status": "live",
                    "domain": "b",
                    "desc": "Built.",
                    "path": "out.json",
                },
            ],
        )
        self.assertEqual(
            g["edges"],
            [
                {"from": "x.csv", "to": "t.py", "label": "reads"},
                {"from": "x.csv", "to": "c.sh", "label": "check", "side": "check"},
                {"from": "gen.py", "to": "out.json", "label": "writes"},  # its box is a generated lane's, not here
            ],
        )

    def test_a_box_with_no_path_names_its_domain_and_it_is_the_file_it_is_in(self) -> None:
        bare = FILES["a.toml"].replace('domain = "a"\n', "")
        with self.assertRaisesRegex(MS.SourcesError, r"a\.toml: node 'host:pi' has no path; name its domain"):
            MS.read_sources(self.folder(**{"a.toml": bare}))
        moved = FILES["a.toml"].replace('domain = "a"', 'domain = "b"')
        with self.assertRaisesRegex(MS.SourcesError, r"node 'host:pi' names the domain 'b'; move it to b\.toml"):
            MS.read_sources(self.folder(**{"a.toml": moved}))

    def test_no_presets_file_is_no_presets(self) -> None:
        self.assertEqual(MS.read_sources(self.folder(**{"presets.toml": None}))["presets"], [])

    def test_an_unknown_key_names_the_file_and_entry(self) -> None:
        bad = FILES["a.toml"].replace('desc = "Data."', 'desc = "Data."\ncolour = "red"')
        with self.assertRaisesRegex(MS.SourcesError, r"a\.toml: node 'x.csv' has unknown keys colour"):
            MS.read_sources(self.folder(**{"a.toml": bad}))
        with self.assertRaisesRegex(MS.SourcesError, r"presets\.toml: the file has unknown keys domain"):
            MS.read_sources(self.folder(**{"presets.toml": FILES["domains.toml"]}))

    def test_the_domain_manifest_keys_stay_out_of_the_graph(self) -> None:
        manifest = (
            'no_domain = ["archive/**"]\n\n'
            + FILES["domains.toml"].replace(
                'color = "#000"', 'color = "#000"\npaths = ["a/**"]\npublishes = []\nfree_reads = ["a/t/**"]'
            )
            + '\n[[domain]]\nid = "core"\nlabel = "Core"\ncolor = "#222"\nlane = false\npaths = ["lib/**"]\n'
            "publishes = []\n"
        )
        g = MS.read_sources(self.folder(**{"domains.toml": manifest}))
        self.assertEqual(
            g["domains"], [{"id": "a", "label": "A", "color": "#000"}, {"id": "b", "label": "B", "color": "#111"}]
        )
        bad = FILES["domains.toml"].replace('color = "#000"', 'color = "#000"\nowner = "x"')
        with self.assertRaisesRegex(MS.SourcesError, r"domains\.toml: domain 'a' has unknown keys owner"):
            MS.read_sources(self.folder(**{"domains.toml": bad}))

    def test_a_lane_that_is_not_a_boolean_or_a_domain_without_an_id_is_named(self) -> None:
        bad = FILES["domains.toml"].replace('color = "#000"', 'color = "#000"\nlane = "false"')
        with self.assertRaisesRegex(MS.SourcesError, r"domains\.toml: domain 'a': lane must be true or false"):
            MS.read_sources(self.folder(**{"domains.toml": bad}))
        no_id = FILES["domains.toml"] + '\n[[domain]]\nlabel = "Core"\nlane = false\n'
        with self.assertRaisesRegex(MS.SourcesError, r"domains\.toml: every \[\[domain\]\] needs an id"):
            MS.read_sources(self.folder(**{"domains.toml": no_id}))

    def test_a_missing_or_extra_lane_file_is_an_error(self) -> None:
        with self.assertRaisesRegex(MS.SourcesError, r"b\.toml is missing: domains\.toml lists the lane 'b'"):
            MS.read_sources(self.folder(**{"b.toml": None}))
        with self.assertRaisesRegex(MS.SourcesError, r"c\.toml is no lane of domains\.toml"):
            MS.read_sources(self.folder(**{"c.toml": ""}))

    def test_bad_toml_is_an_error(self) -> None:
        with self.assertRaisesRegex(MS.SourcesError, r"a\.toml is not valid TOML"):
            MS.read_sources(self.folder(**{"a.toml": "[[node]\n"}))


class OrderTest(unittest.TestCase):
    def test_boxes_lane_by_lane_hand_kept_first_and_links_by_their_from_box(self) -> None:
        domains = [{"id": "a"}, {"id": "b"}]
        nodes = [
            {"id": "d1", "domain": "a", "gen": "agent-docs"},
            {"id": "m1", "domain": "b", "gen": "manifest"},
            {"id": "h2", "domain": "b"},
            {"id": "m0", "domain": "a", "gen": "manifest"},
            {"id": "h1", "domain": "a"},
        ]
        edges = [
            {"from": "h2", "to": "h1"},
            {"from": "h1", "to": "m0", "gen": "manifest"},
            {"from": "h1", "to": "d1"},
            {"from": "d1", "to": "h1", "gen": "agent-docs"},
            {"from": "m1", "to": "h2", "gen": "manifest"},
        ]
        got = MS.order({"domains": domains, "nodes": nodes, "edges": edges})
        self.assertEqual([n["id"] for n in got["nodes"]], ["h1", "m0", "d1", "h2", "m1"])
        self.assertEqual(
            [(e["from"], e["to"]) for e in got["edges"]],
            [("h1", "d1"), ("h1", "m0"), ("d1", "h1"), ("h2", "h1"), ("m1", "h2")],
        )
        self.assertEqual(MS.order(got), got)


class RepoTest(unittest.TestCase):
    def test_the_repo_declarations_read_and_every_lane_has_a_file(self) -> None:
        g = MS.read_sources()
        lanes = {d["id"] for d in g["domains"]}
        self.assertEqual({p.stem for p in MS.SOURCES.glob("*.toml")} - {"domains", "presets"}, lanes)
        self.assertTrue(all(n["domain"] in lanes for n in g["nodes"]))


if __name__ == "__main__":
    unittest.main()
