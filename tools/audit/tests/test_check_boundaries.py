from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
_spec = importlib.util.spec_from_file_location("check_boundaries", ROOT / "tools/audit/check_boundaries.py")
assert _spec is not None and _spec.loader is not None
CB = importlib.util.module_from_spec(_spec)
sys.modules["check_boundaries"] = CB
_spec.loader.exec_module(CB)
D = CB.domains

TRACKED = (
    "a/x.py",
    "a/y.py",
    "b/mod.py",
    "b/pub.py",
    "b/data.csv",
    "b/sub/one.csv",
    "agents/check.py",
    "tools/hartlib/src/hartlib/__init__.py",
    "tools/hartlib/src/hartlib/files.py",
    "archive/old.py",
    "s/t/one.py",
    "s/t/two.py",
)
MANIFEST = D.Manifest(
    (
        D.Domain("a", "A", ("a/**", "s/t/one.py"), ()),
        D.Domain("b", "B", ("b/**", "s/t/two.py"), ("b/pub.py",)),
        D.Domain("agents", "Factory", ("agents/**",), ()),
        D.Domain("core", "Core", ("tools/hartlib/**",), ()),
    ),
    ("archive/**",),
)
REPO = CB.build(TRACKED, MANIFEST)


def found(text: str, rel: str = "a/x.py") -> list[tuple[str, str, str]]:
    crossings, _ = CB.crossings(REPO, {rel: text})
    return sorted({(c.key[1], c.key[2], c.target_domain) for c in crossings})


def refused(text: str) -> list[str]:
    return CB.crossings(REPO, {"a/x.py": text})[1]


class Reaches(unittest.TestCase):
    def test_an_import_of_another_domains_module_through_root_use_is_a_crossing(self) -> None:
        text = 'import hartlib.root\nhartlib.root.use("b")\nimport mod\n'
        self.assertEqual(found(text), [("b/mod.py", "import", "b")])

    def test_a_path_string_joined_with_slashes_is_a_crossing(self) -> None:
        self.assertEqual(found('P = ROOT / "b" / "data.csv"\n'), [("b/data.csv", "path", "b")])
        self.assertEqual(found('P = f"{ROOT}/b/sub/"\n'), [("b/sub", "path", "b")])
        self.assertEqual(found('G = "b/sub/*.csv"\n'), [("b/sub", "path", "b")])

    def test_a_published_file_core_and_its_own_domain_pass(self) -> None:
        self.assertEqual(found('P = ROOT / "b/pub.py"\nimport hartlib.root\nhartlib.root.use("b")\nimport pub\n'), [])
        self.assertEqual(found("from hartlib import files\nimport y\n"), [])
        self.assertEqual(found('P = "tools/hartlib/src/hartlib/files.py"\n'), [])

    def test_a_docstring_and_a_folder_of_two_domains_are_not_reaches(self) -> None:
        self.assertEqual(found('"""Reads b/data.csv."""\n'), [])
        self.assertEqual(found('P = "s/t"\n'), [])
        self.assertEqual(REPO.path("s/t/two.py"), "s/t/two.py")
        self.assertIsNone(REPO.path("b/missing.csv"))

    def test_factory_may_read_any_file_but_imports_only_core(self) -> None:
        text = 'P = "b/data.csv"\nimport hartlib.root\nhartlib.root.use("b")\nimport mod\n'
        self.assertEqual(found(text, "agents/check.py"), [("b/mod.py", "import", "b")])
        self.assertEqual(found("import check\n"), [])
        self.assertEqual(found('hartlib.root.use("agents")\nimport check\n'), [("agents/check.py", "import", "agents")])

    def test_archive_files_are_not_checked(self) -> None:
        self.assertEqual(found('P = "b/data.csv"\n', "archive/old.py"), [])

    def test_a_python2_script_is_scanned_by_lines(self) -> None:
        self.assertEqual(found('print "b/data.csv"\nimport y\n'), [("b/data.csv", "path", "b")])


class JythonRefusal(unittest.TestCase):
    def test_hartlib_in_a_script_that_imports_jmri_or_java_is_refused(self) -> None:
        self.assertIn("a/x.py:2: imports hartlib", refused("import jmri\nimport hartlib.root\n")[0])
        self.assertIn("java", refused("from java.lang import Runnable\nfrom hartlib import files\n")[0])
        self.assertIn("a/x.py:2:", refused('import jmri\nimport hartlib\nprint "py2"\n')[0])

    def test_a_cpython_test_that_imports_jmri_inside_a_function_passes(self) -> None:
        self.assertEqual(refused("import hartlib.root\ndef f():\n    import jmri\n"), [])
        self.assertEqual(refused("import jmri\nimport os\n"), [])


def crossing(source: str, target: str, kind: str = "path") -> object:
    return CB.Crossing(CB.Reach(source, 3, target, kind), "a", "b")


class StartingList(unittest.TestCase):
    def test_a_new_crossing_fails_and_names_the_fix(self) -> None:
        out = CB.compare([crossing("a/x.py", "b/data.csv")], [], None)
        self.assertEqual(len(out), 1)
        for part in ("a/x.py:3", "b/data.csv", "from a into b", "publishes in tools/pipeline/map/domains.toml"):
            self.assertIn(part, out[0])

    def test_a_listed_crossing_passes(self) -> None:
        self.assertEqual(CB.compare([crossing("a/x.py", "b/data.csv")], [("a/x.py", "b/data.csv", "path")], 1), [])

    def test_a_listed_crossing_that_no_longer_occurs_fails(self) -> None:
        out = CB.compare([], [("a/x.py", "b/data.csv", "path")], None)
        self.assertEqual(len(out), 1)
        self.assertIn("no longer occurs", out[0])

    def test_the_list_may_not_grow_against_the_base(self) -> None:
        found = [crossing("a/x.py", "b/data.csv"), crossing("a/y.py", "b/data.csv")]
        listed = [("a/x.py", "b/data.csv", "path"), ("a/y.py", "b/data.csv", "path")]
        self.assertEqual(CB.compare(found, listed, 2), [])
        self.assertIn("only shrinks", CB.compare(found, listed, 1)[0])

    def test_the_list_reads_and_writes_one_form(self) -> None:
        rows = [("a/x.py", "b/data.csv", "path"), ("a/x.py", "b/mod.py", "import")]
        self.assertEqual(CB.read_list(CB.write_list(rows)), rows)
        for bad in ("from,to\n", "from,to,kind\na,b,copy\n", "from,to,kind\na,b,path\na,b,path\n"):
            with self.subTest(bad=bad), self.assertRaises(CB.BoundariesError):
                CB.read_list(bad)


class Checkout(unittest.TestCase):
    def test_the_checkout_passes_against_its_starting_list(self) -> None:
        listed = CB.read_list((ROOT / CB.BASELINE).read_text(encoding="utf-8"))
        bad, count = CB.run(listed, None)
        self.assertEqual(bad, [], "\n".join(bad))
        self.assertEqual(count, len(listed))


if __name__ == "__main__":
    unittest.main()
