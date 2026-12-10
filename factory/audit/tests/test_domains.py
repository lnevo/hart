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


class RepoTest(unittest.TestCase):
    def test_every_tracked_path_is_in_one_domain_and_every_published_file_is_its_own(self) -> None:
        found = D.problems(D.manifest_base.tracked_files(), D.load())
        self.assertEqual(found, [], "\n".join(found))

    def test_the_manifest_has_the_seven_adr_044_domains_and_the_extras_lane(self) -> None:
        m = D.load()
        self.assertEqual(
            [d.id for d in m.domains], ["layout", "wiring", "ops", "website", "extras", "hosts", "agents", "core"]
        )
        self.assertEqual([d.id for d in m.domains if not d.lane], ["core"])
        self.assertEqual([d.paths for d in m.domains if d.id == "extras"], [()])
        self.assertEqual(m.no_domain, ("archive/**",))
        self.assertEqual([d.id for d in m.domains if d.free_reads], ["agents"])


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
