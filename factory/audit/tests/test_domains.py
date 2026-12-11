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
_spec = importlib.util.spec_from_file_location("domains", ROOT / "factory/pipeline/domains.py")
assert _spec is not None and _spec.loader is not None
D = importlib.util.module_from_spec(_spec)
sys.modules["domains"] = D
_spec.loader.exec_module(D)

TRACKED = frozenset({"a/one.py", "a/data/x.csv", "b/two.py", "lib/core.py", "archive/old.py"})


def manifest(*domains: tuple[str, tuple[str, ...], tuple[str, ...]], no_domain: tuple[str, ...] = ("archive/**",)):
    return D.Manifest(tuple(D.Domain(i, i.title(), paths, pubs) for i, paths, pubs in domains), no_domain)


GOOD = manifest(("a", ("a/**",), ("a/data/x.csv",)), ("b", ("b/**", "lib/**"), ("lib",)))


def box(nid: str, path: str, domain: str) -> dict:
    return {"id": nid, "path": path, "domain": domain}


class LaneTest(unittest.TestCase):
    def test_a_box_lane_is_the_owner_of_its_path(self) -> None:
        self.assertEqual(GOOD.lane_of("a/one.py", TRACKED), "a")
        self.assertEqual(GOOD.lane_of("a/new.py", TRACKED), "a")
        self.assertEqual(GOOD.lane_of("b/", TRACKED), "b")
        self.assertEqual(GOOD.lane_of("lib/", TRACKED), "b")

    def test_a_path_no_single_domain_owns_has_no_lane(self) -> None:
        self.assertIsNone(GOOD.lane_of("elsewhere/x.csv", TRACKED))
        split = manifest(("a", ("top/a/**",), ()), ("b", ("top/b/**",), ()))
        self.assertIsNone(split.lane_of("top", ("top/a/x.py", "top/b/y.py")))

    def test_a_box_in_another_domains_lane_is_named_with_the_file_to_move_it_to(self) -> None:
        nodes = [
            box("ok", "a/one.py", "a"),
            box("bad", "b/two.py", "a"),
            box("free", "elsewhere/x", "b"),
            {"id": "host:x"},
        ]
        found = D.lane_problems(nodes, TRACKED, GOOD)
        self.assertEqual(len(found), 1)
        self.assertIn("'bad'", found[0])
        self.assertIn("owned by b, not a; move the box to b.toml", found[0])


class ArchiveBoxTest(unittest.TestCase):
    def test_a_box_for_a_path_in_no_domain_is_told_to_go_not_to_move(self) -> None:
        found = D.lane_problems([box("old", "archive/old.py", "a")], TRACKED, GOOD)
        self.assertEqual(len(found), 1)
        self.assertIn("drop the box", found[0])
        self.assertNotIn("no_domain.toml", found[0])


class RepoTest(unittest.TestCase):
    def test_every_tracked_path_is_in_one_domain_and_every_published_file_is_its_own(self) -> None:
        found = D.problems(D.manifest_base.tracked_files(), D.load())
        self.assertEqual(found, [], "\n".join(found))

    def test_the_manifest_has_the_seven_adr_044_domains_and_no_other_lane(self) -> None:
        m = D.load()
        self.assertEqual(
            [d.id for d in m.domains], ["layout", "documents", "ops", "site", "control", "factory", "core"]
        )
        self.assertEqual([d.id for d in m.domains if not d.lane], [])
        self.assertEqual([d.id for d in m.domains if not d.paths], [])
        self.assertEqual(m.no_domain, ("archive/**",))
        self.assertEqual([d.id for d in m.domains if d.free_reads], ["factory"])

    def test_ownership_follows_the_p_1_choices(self) -> None:
        m = D.load()
        owner = {
            "jmri/layouts/hart/operations/OperationsCarRoster.xml": "ops",
            "jmri/layouts/hart/roster/x.xml": "ops",
            "jmri/layouts/hart/data/wiring.csv": "layout",
            "jmri/layouts/hart/data/schematic/lcos_nodes.csv": "layout",
            "jmri/layouts/hart/output/signal_head_plan.csv": "layout",
            "docs/ops/schematic-system-draft.md": "layout",
            "docs/ops/schematic-system-draft.pdf": "layout",
            "docs/ops/stations/x": "layout",
            "docs/ops/README.md": "ops",
            "docs/wiring/lcos/lcos_signal_logic.csv": "layout",
            "docs/wiring/lcos/lcos_signal_plan_notes.csv": "layout",
            "docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx": "documents",
            "docs/wiring/scripts/write_inventory.py": "documents",
        }
        tracked = D.manifest_base.tracked_files()
        for path, want in owner.items():
            if "/x" not in path:
                self.assertIn(path, tracked)
            self.assertEqual(m.owner(path), want, path)
        self.assertIn("Documents", next(d.label for d in m.domains if d.id == "documents"))
        self.assertTrue(next(d.lane for d in m.domains if d.id == "core"))

    def test_no_map_box_is_an_archive_path(self) -> None:
        graph = D.manifest_base.ROOT / "factory/pipeline/map"
        for toml in sorted(graph.glob("*.toml")):
            text = toml.read_text(encoding="utf-8")
            self.assertNotRegex(text, r'(?m)^(id|path) = "archive/|to = "archive/', toml.name)


class ProblemTest(unittest.TestCase):
    def test_a_manifest_that_holds_has_no_problem(self) -> None:
        self.assertEqual(D.problems(TRACKED, GOOD), [])
        self.assertEqual(GOOD.owner("a/data/x.csv"), "a")
        self.assertEqual(GOOD.owner("archive/old.py"), D.NO_DOMAIN)

    def test_a_path_in_no_domain_is_named(self) -> None:
        m = manifest(("a", ("a/**",), ()), ("b", ("b/**",), ()))
        self.assertIn(
            "lib/core.py: in no domain; add it to one domain's paths (or no_domain)", D.problems(TRACKED, m)[0]
        )
        self.assertIsNone(m.owner("lib/core.py"))

    def test_a_path_in_two_domains_names_both_and_their_globs(self) -> None:
        m = manifest(("a", ("a/**", "lib/*.py"), ()), ("b", ("b/**", "lib/**"), ()))
        self.assertEqual(
            D.problems(TRACKED, m),
            ["lib/core.py: in more than one domain: a (lib/*.py) and b (lib/**); keep it in one"],
        )
        self.assertIsNone(m.owner("lib/core.py"))

    def test_no_domain_counts_as_a_domain(self) -> None:
        m = manifest(("a", ("a/**", "archive/old.py"), ()), ("b", ("b/**", "lib/**"), ()))
        self.assertEqual(
            D.problems(TRACKED, m),
            ["archive/old.py: in more than one domain: a (archive/old.py) and no_domain (archive/**); keep it in one"],
        )

    def test_a_published_entry_must_be_tracked_and_its_own_domains(self) -> None:
        m = manifest(("a", ("a/**",), ("a/gone.csv", "b/two.py", "lib")), ("b", ("b/**", "lib/**"), ()))
        self.assertEqual(
            D.problems(TRACKED, m),
            [
                "domain 'a' publishes a/gone.csv, which git does not track",
                "domain 'a' publishes b/two.py, which domain b owns",
                "domain 'a' publishes lib, which domain b owns",
            ],
        )

    def test_a_published_folder_may_hold_a_subfolder_its_owner_publishes(self) -> None:
        tracked = TRACKED | {"lib/ops/x.py"}
        m = manifest(("a", ("a/**", "lib/ops/**"), ("lib/ops",)), ("b", ("b/**", "lib/*"), ("lib",)))
        self.assertEqual(D.problems(tracked, m), [])
        m = manifest(("a", ("a/**", "lib/ops/**"), ()), ("b", ("b/**", "lib/*"), ("lib",)))
        self.assertEqual(D.problems(tracked, m), ["domain 'b' publishes lib, which domain a owns"])
        tracked |= {"lib/other/y.py"}
        m = manifest(("a", ("a/**", "lib/ops/**", "lib/other/**"), ("lib/ops",)), ("b", ("b/**", "lib/*"), ("lib",)))
        self.assertEqual(D.problems(tracked, m), ["domain 'b' publishes lib, which domain a owns"])

    def test_a_published_folder_with_an_unowned_file_is_reported_once(self) -> None:
        m = manifest(("a", ("a/**",), ()), ("b", ("b/**", "lib/x.py"), ("lib",)))
        self.assertEqual(
            D.problems(TRACKED, m),
            [
                "lib/core.py: in no domain; add it to one domain's paths (or no_domain) in domains.toml",
                "b: lib/x.py matches no tracked path; drop it",
            ],
        )

    def test_a_glob_that_matches_nothing_and_a_repeated_id_are_problems(self) -> None:
        m = manifest(("a", ("a/**", "c/**"), ()), ("b", ("b/**", "lib/**"), ()), ("a", (), ()))
        self.assertEqual(
            D.problems(TRACKED, m), ["domain id 'a' is repeated", "a: c/** matches no tracked path; drop it"]
        )

    def test_a_free_reads_glob_must_match_a_file_of_its_own_domain(self) -> None:
        a = D.Domain("a", "A", ("a/**",), (), free_reads=("a/data/**", "c/**", "b/**"))
        m = D.Manifest((a, D.Domain("b", "B", ("b/**", "lib/**"), ())), ("archive/**",))
        self.assertEqual(
            D.problems(TRACKED, m),
            [
                "a: free_reads c/** matches no tracked path a owns; drop it",
                "a: free_reads b/** matches no tracked path a owns; drop it",
            ],
        )
        self.assertEqual(D.free_readers(TRACKED, m), frozenset({"a/data/x.csv"}))


class LoadTest(unittest.TestCase):
    def write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "domains.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_load_reads_paths_publishes_lane_and_no_domain(self) -> None:
        m = D.load(
            self.write(
                'no_domain = ["archive/**"]\n\n[[domain]]\nid = "a"\nlabel = "A"\ncolor = "#000"\n'
                'paths = ["a/**"]\npublishes = ["a/x"]\n\n[[domain]]\nid = "core"\nlabel = "Core"\nlane = false\n'
                "paths = []\npublishes = []\n"
            )
        )
        want = (D.Domain("a", "A", ("a/**",), ("a/x",)), D.Domain("core", "Core", (), (), lane=False))
        self.assertEqual(m, D.Manifest(want, ("archive/**",)))

    def test_load_reads_free_reads_and_an_absent_key_is_none(self) -> None:
        text = 'no_domain = []\n\n[[domain]]\nid = "a"\nlabel = "A"\npaths = ["a/**"]\npublishes = []\n'
        m = D.load(self.write(text + 'free_reads = ["a/t/**"]\n'))
        self.assertEqual(m.domains[0].free_reads, ("a/t/**",))
        self.assertIsNone(D.parse(text, "domains.toml").domains[0].free_reads)
        for bad in ('free_reads = "a/**"\n', "free_reads = [1]\n", 'free_reads = [""]\n'):
            with (
                self.subTest(bad=bad),
                self.assertRaisesRegex(D.DomainsError, r"domain 'a': free_reads must be a list"),
            ):
                D.load(self.write(text + bad))

    def test_an_exclude_takes_a_path_out_of_a_domain_and_must_take_out_one(self) -> None:
        a = D.Domain("a", "A", ("a/**",), (), exclude=("a/data/**", "a/none/**"))
        b = D.Domain("b", "B", ("b/**", "lib/**", "a/data/**"), ())
        m = D.Manifest((a, b), ("archive/**",))
        self.assertEqual(m.owner("a/data/x.csv"), "b")
        self.assertEqual(m.owner("a/one.py"), "a")
        self.assertEqual(D.problems(TRACKED, m), ["a: exclude a/none/** takes out no path of a's paths; drop it"])
        text = 'no_domain = []\n\n[[domain]]\nid = "a"\nlabel = "A"\npaths = ["a/**"]\npublishes = []\n'
        self.assertEqual(D.parse(text + 'exclude = ["a/x/**"]\n', "d.toml").domains[0].exclude, ("a/x/**",))
        self.assertEqual(D.parse(text, "d.toml").domains[0].exclude, ())

    def test_an_output_is_owned_by_its_domain_by_longest_prefix_and_is_never_tracked(self) -> None:
        a = D.Domain("a", "A", ("a/**",), (), outputs=("out", "out/deep"))
        b = D.Domain("b", "B", ("b/**", "lib/**"), (), outputs=("out/b",))
        m = D.Manifest((a, b), ("archive/**",))
        self.assertEqual(m.lane_of("out/x.mp4", TRACKED), "a")
        self.assertEqual(m.lane_of("out/b/x", TRACKED), "b")
        self.assertEqual(m.lane_of("out", TRACKED), "a")
        self.assertIsNone(m.lane_of("outer/x", TRACKED))
        self.assertEqual(D.problems(TRACKED, m), [])
        clash = D.Domain("a", "A", ("a/**",), (), outputs=("a/data",))
        self.assertIn("lists output a/data, which git tracks", D.problems(TRACKED, D.Manifest((clash,), ()))[-1])
        text = 'no_domain = []\n\n[[domain]]\nid = "a"\nlabel = "A"\npaths = ["a/**"]\npublishes = []\n'
        self.assertEqual(D.parse(text + 'outputs = ["m/x"]\n', "d.toml").domains[0].outputs, ("m/x",))
        self.assertEqual(D.parse(text, "d.toml").domains[0].outputs, ())

    def test_a_malformed_or_repeated_output_is_a_problem(self) -> None:
        for bad in ("out/", "./out", "out/*", "o?t", "o[a]"):
            with self.subTest(bad=bad):
                m = D.Manifest((D.Domain("a", "A", ("a/**",), (), outputs=(bad,)),), ())
                found = [p for p in D.problems(TRACKED, m) if "output" in p]
                self.assertEqual(len(found), 1)
                self.assertIn("write a plain path", found[0])
        twice = D.Manifest(
            (D.Domain("a", "A", ("a/**",), (), outputs=("out",)), D.Domain("b", "B", ("b/**",), (), outputs=("out",))),
            (),
        )
        self.assertEqual(
            [p for p in D.problems(TRACKED, twice) if "more than one domain" in p],
            ["output out is listed by more than one domain; keep it in one"],
        )

    def test_a_domain_table_that_is_not_a_list_of_tables_is_an_error(self) -> None:
        for text in ('[domain]\nid = "a"\n', 'domain = "x"\n', 'domain = ["x"]\n'):
            with self.subTest(text=text), self.assertRaisesRegex(D.DomainsError, r"domain must be a list of tables"):
                D.load(self.write(text))

    def test_a_domain_without_paths_is_an_error(self) -> None:
        with self.assertRaisesRegex(D.DomainsError, r"domains\.toml: domain 'a': paths must be a list"):
            D.load(self.write('no_domain = []\n\n[[domain]]\nid = "a"\nlabel = "A"\npublishes = []\n'))
        with self.assertRaisesRegex(D.DomainsError, r"domains\.toml: no_domain must be a list"):
            D.load(self.write('[[domain]]\nid = "a"\nlabel = "A"\npaths = []\npublishes = []\n'))


if __name__ == "__main__":
    unittest.main()
