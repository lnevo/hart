from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import unittest
from collections.abc import Mapping
from dataclasses import replace
from typing import Any
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
_spec = importlib.util.spec_from_file_location("check_boundaries", ROOT / "factory/audit/check_boundaries.py")
assert _spec is not None and _spec.loader is not None
CB = importlib.util.module_from_spec(_spec)
sys.modules["check_boundaries"] = CB
_spec.loader.exec_module(CB)
D = CB.domains
import scan_cache as SC  # noqa: E402

TRACKED = (
    "a/x.py",
    "a/y.py",
    "b/mod.py",
    "b/pub.py",
    "b/data.csv",
    "b/sub/one.csv",
    "agents/check.py",
    "agents/act.py",
    "agents/tests/test_act.py",
    "a/tests/test_x.py",
    "tools/hartlib/src/hartlib/__init__.py",
    "tools/hartlib/src/hartlib/core/files.py",
    "archive/old.py",
    "s/t/one.py",
    "s/t/two.py",
)
MANIFEST = D.Manifest(
    (
        D.Domain("a", "A", ("a/**", "s/t/one.py"), ()),
        D.Domain("b", "B", ("b/**", "s/t/two.py"), ("b/pub.py",)),
        D.Domain("agents", "Factory", ("agents/**",), (), free_reads=("agents/check.py", "**/tests/**")),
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


class CachedFacts(unittest.TestCase):
    TEXTS = {
        "a/x.py": 'import hartlib.root\nhartlib.root.use("b")\nimport mod\nP = "b/data.csv"\n',
        "a/y.py": 'print "b/sub/one.csv"\nimport mod\n',
        "agents/act.py": "import y\n",
    }

    def run_once(self, texts: Mapping[str, str], folder: Path) -> tuple[Any, Any]:
        cache = SC.ScanCache("boundaries", "rule", folder=folder)
        out = CB.crossings(REPO, dict(texts), cache)
        cache.save()
        return out, cache

    def test_a_warm_cache_gives_the_same_crossings_as_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cold, c1 = self.run_once(self.TEXTS, Path(tmp))
            warm, c2 = self.run_once(self.TEXTS, Path(tmp))
            self.assertEqual((c1.loaded, c2.loaded), (0, len(self.TEXTS)))
        self.assertEqual(cold, warm)
        self.assertEqual(cold, CB.crossings(REPO, dict(self.TEXTS)))

    def test_a_changed_file_is_scanned_again_on_a_warm_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_once({"a/x.py": "import y\n"}, Path(tmp))
            (crossings, _), _ = self.run_once({"a/x.py": 'P = "b/mod.py"\n'}, Path(tmp))
        self.assertEqual([c.key for c in crossings], [("a/x.py", "b/mod.py", "path")])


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
        self.assertEqual(found("from hartlib.core import files\nimport y\n"), [])
        self.assertEqual(found('P = "tools/hartlib/src/hartlib/core/files.py"\n'), [])

    def test_a_published_folder_does_not_publish_the_tests_below_it(self) -> None:
        repo = CB.Repo({}, {"b": ("b/sub", "b/sub/tests")})
        self.assertTrue(repo.published("b/sub", "b"))
        self.assertTrue(repo.published("b/sub/one.csv", "b"))
        self.assertTrue(repo.published("b/sub/tests", "b"))
        self.assertFalse(CB.Repo({}, {"b": ("b/sub",)}).published("b/sub/tests", "b"))
        self.assertFalse(CB.Repo({}, {"b": ("b/sub",)}).published("b/sub/tests/fake.py", "b"))
        self.assertTrue(repo.published("b/sub/tests/fake.py", "b"))

    def test_a_docstring_and_a_folder_of_two_domains_are_not_reaches(self) -> None:
        self.assertEqual(found('"""Reads b/data.csv."""\n'), [])
        self.assertEqual(found('P = "s/t"\n'), [])
        self.assertEqual(REPO.path("s/t/two.py"), "s/t/two.py")
        self.assertIsNone(REPO.path("b/missing.csv"))

    def test_a_factory_check_or_test_may_read_any_file_but_imports_only_core(self) -> None:
        text = 'P = "b/data.csv"\nimport hartlib.root\nhartlib.root.use("b")\nimport mod\n'
        self.assertEqual(found(text, "agents/check.py"), [("b/mod.py", "import", "b")])
        self.assertEqual(found('P = "b/data.csv"\n', "agents/tests/test_act.py"), [])
        self.assertEqual(found("import check\n"), [])
        self.assertEqual(found('hartlib.root.use("agents")\nimport check\n'), [("agents/check.py", "import", "agents")])

    def test_a_factory_acting_file_naming_another_domains_file_is_a_crossing(self) -> None:
        self.assertEqual(found('P = "b/data.csv"\n', "agents/act.py"), [("b/data.csv", "path", "b")])

    def test_free_reads_frees_only_its_own_domains_files(self) -> None:
        self.assertEqual(found('P = "b/data.csv"\n', "a/tests/test_x.py"), [("b/data.csv", "path", "b")])
        self.assertEqual(REPO.free, frozenset({"agents/check.py", "agents/tests/test_act.py"}))

    def test_archive_files_are_not_checked(self) -> None:
        self.assertEqual(found('P = "b/data.csv"\n', "archive/old.py"), [])

    def test_a_python2_script_is_scanned_by_lines(self) -> None:
        self.assertEqual(found('print "b/data.csv"\nimport y\n'), [("b/data.csv", "path", "b")])

    def test_a_python2_script_skips_comments_and_triple_quoted_text(self) -> None:
        text = 'print "x"\n# print "b/data.csv"\nx = 1  # "b/sub"\n"""\nimport mod\n"b/data.csv"\n"""\n'
        self.assertEqual(found(text), [])

    def test_a_python2_script_resolves_imports_against_its_sys_path_roots(self) -> None:
        self.assertEqual(found('print "x"\nsys.path.append("b")\nimport mod\n'), [("b/mod.py", "import", "b")])
        self.assertEqual(found('print "x"\nfrom .y import z\n'), [])

    def test_path_joins_and_calls_are_joined(self) -> None:
        want = [("b/data.csv", "path", "b")]
        for text in (
            'P = os.path.join(ROOT, "b", "data.csv")\n',
            'P = ROOT.joinpath("b", "data.csv")\n',
            'P = Path("b") / "data.csv"\n',
            'P = ROOT / "b/" / "data.csv"\n',
            'ROOT / "b" / "data.csv"\n',
        ):
            with self.subTest(text=text):
                self.assertEqual(found(text), want)

    def test_only_a_true_docstring_is_skipped(self) -> None:
        self.assertEqual(found('x = 1\n"b/data.csv"\n'), [("b/data.csv", "path", "b")])
        self.assertEqual(found('def f():\n    "b/data.csv"\n'), [])

    def test_an_alias_of_hartlib_root_and_a_sys_path_slice_add_roots(self) -> None:
        want = [("b/mod.py", "import", "b")]
        self.assertEqual(found('from hartlib import root as hl\nhl.use("b")\nimport mod\n'), want)
        self.assertEqual(found('import hartlib.root as hr\nhr.use("b")\nimport mod\n'), want)
        self.assertEqual(found('sys.path[:0] = [str(ROOT / "b")]\nimport mod\n'), want)


class JythonRefusal(unittest.TestCase):
    def test_hartlib_in_a_script_that_imports_jmri_or_java_is_refused(self) -> None:
        self.assertIn("a/x.py:2: imports hartlib", refused("import jmri\nimport hartlib.root\n")[0])
        self.assertIn("java", refused("from java.lang import Runnable\nfrom hartlib import files\n")[0])
        self.assertIn("a/x.py:2:", refused('import jmri\nimport hartlib\nprint "py2"\n')[0])

    def test_a_cpython_test_that_imports_jmri_inside_a_function_passes(self) -> None:
        self.assertEqual(refused("import hartlib.root\ndef f():\n    import jmri\n"), [])
        self.assertEqual(refused("import jmri\nimport os\n"), [])

    def test_jmri_tried_under_an_import_error_handler_does_not_count(self) -> None:
        text = "import hartlib.root\ntry:\n    import jmri\nexcept (ImportError, OSError):\n    jmri = None\n"
        self.assertEqual(refused(text), [])
        self.assertEqual(len(refused(text.replace("(ImportError, OSError)", "KeyError"))), 1)


def crossing(source: str, target: str, kind: str = "path") -> object:
    return CB.Crossing(CB.Reach(source, 3, target, kind), "a", "b")


ACT = {"agents/act.py": 'P = "b/data.csv"\n'}
ROW = ("agents/act.py", "b/data.csv", "path")
MAP = "factory/pipeline/map/domains.toml"


def judged(rules: str | None, copies: Mapping[str, str | None] = ACT, row: tuple[str, str, str] = ROW) -> Any:
    return CB.rule_changes([row], TRACKED, REPO, CB.Before(rules, copies))


def rules_text(agents_extra: str) -> str:
    def domain(did: str, paths: str, publishes: str = "", extra: str = "") -> str:
        return f'\n[[domain]]\nid = "{did}"\nlabel = "{did}"\npaths = [{paths}]\npublishes = [{publishes}]\n{extra}'

    return (
        'no_domain = ["archive/**"]\n'
        + domain("a", '"a/**", "s/t/one.py"')
        + domain("b", '"b/**", "s/t/two.py"', '"b/pub.py"')
        + domain("agents", '"agents/**"', extra=agents_extra)
        + domain("core", '"tools/hartlib/**"')
    )


class StartingList(unittest.TestCase):
    def test_a_new_crossing_fails_and_names_the_fix(self) -> None:
        out = CB.compare([crossing("a/x.py", "b/data.csv")], [], None)
        self.assertEqual(len(out), 1)
        for part in ("a/x.py:3", "b/data.csv", "from a into b", "publishes in factory/pipeline/map/domains.toml"):
            self.assertIn(part, out[0])

    def test_a_listed_crossing_passes(self) -> None:
        row = ("a/x.py", "b/data.csv", "path")
        self.assertEqual(CB.compare([crossing("a/x.py", "b/data.csv")], [row], frozenset({row})), [])

    def test_a_listed_crossing_that_no_longer_occurs_fails(self) -> None:
        out = CB.compare([], [("a/x.py", "b/data.csv", "path")], None)
        self.assertEqual(len(out), 1)
        self.assertIn("no longer occurs", out[0])

    def test_a_row_swapped_for_a_new_crossing_fails_and_a_removal_passes(self) -> None:
        old, new = ("a/x.py", "b/data.csv", "path"), ("a/y.py", "b/data.csv", "path")
        out = CB.compare([crossing("a/y.py", "b/data.csv")], [new], frozenset({old}))
        self.assertEqual(len(out), 1)
        self.assertIn("its copy at the base commit does not", out[0])
        self.assertFalse(out[0].startswith(CB.NOTICE), "a path row added still fails (lead 12-21)")
        self.assertEqual(CB.compare([crossing("a/y.py", "b/data.csv")], [new], frozenset({old, new})), [])

    def test_only_an_added_import_row_is_a_notice(self) -> None:
        # why: lead 12-21; an import row added is a ratchet's notice (owner Q5); a path or write row still fails
        for kind, notice in (("import", True), ("path", False), ("write", False)):
            with self.subTest(kind=kind):
                row = ("a/y.py", "b/mod.py", kind)
                found = [CB.Crossing(CB.Reach("a/y.py", 3, "b/mod.py", kind), "a", "b")]
                out = CB.compare(found, [row], frozenset())
                self.assertEqual(1, len(out), out)
                self.assertEqual(notice, out[0].startswith(CB.NOTICE), out[0])

    def test_main_passes_on_notices_alone_and_fails_on_a_new_crossing(self) -> None:
        # why: owner 12-20 Q5; the list growing is a ratchet, so a notice, and an unlisted crossing still stops
        notice, fail = f"{CB.NOTICE}grew", "a/x.py:3 reaches b"
        for bad, code in (([notice], 0), ([notice, fail], 1)):
            with (
                self.subTest(bad=bad),
                mock.patch.object(CB, "read_list", return_value=[]),
                mock.patch.object(CB, "base_keys", return_value=frozenset()),
                mock.patch.object(CB, "run", return_value=(bad, 0, frozenset())),
                mock.patch("sys.stdout", new_callable=io.StringIO) as out,
            ):
                self.assertEqual(code, CB.main([]))
                self.assertIn(notice, out.getvalue())
                self.assertNotIn(f"FAIL {notice}", out.getvalue())

    def test_a_new_row_made_by_narrowing_free_reads_passes(self) -> None:
        for rules in (rules_text('free_reads = ["agents/**"]\n'), rules_text("")):
            with self.subTest(rules=rules):
                self.assertEqual(judged(rules), CB.Allowance(frozenset({ROW}), {}))
        self.assertEqual(CB.compare([crossing(*ROW[:2])], [ROW], frozenset(), judged(rules_text(""))), [])
        self.assertIn("1 row(s) new against the base commit pass", CB.allowed(frozenset({ROW})))

    def test_a_new_row_under_unchanged_rules_still_fails(self) -> None:
        allowance = judged(rules_text('free_reads = ["agents/check.py", "**/tests/**"]\n'))
        self.assertEqual(allowance.passed, frozenset())
        out = CB.compare([crossing(*ROW[:2])], [ROW], frozenset(), allowance)
        self.assertEqual(len(out), 1)
        self.assertIn("no allowance applies", out[0])
        self.assertIn("the base commit's factory/pipeline/map/domains.toml makes it a crossing too", out[0])

    def test_a_new_file_gets_no_allowance(self) -> None:
        allowance = judged(rules_text('free_reads = ["agents/**"]\n'), {"agents/act.py": None})
        self.assertEqual(allowance.passed, frozenset())
        self.assertIn("the base commit's copy of agents/act.py does not make this reach", allowance.why[ROW])

    def test_a_new_reach_beside_a_narrowed_publishes_gets_no_allowance(self) -> None:
        row = ("a/x.py", "b/data.csv", "path")
        wider = rules_text("").replace('publishes = ["b/pub.py"]', 'publishes = ["b/pub.py", "b/data.csv"]')
        added = judged(wider, {"a/x.py": "P = 1\n"}, row)
        self.assertEqual(added.passed, frozenset())
        out = CB.compare([crossing(*row[:2])], [row], frozenset(), added)
        self.assertIn("the base commit's copy of a/x.py does not make this reach", out[0])
        self.assertEqual(judged(wider, {"a/x.py": 'P = "b/data.csv"\n'}, row).passed, frozenset({row}))

    def test_a_source_in_no_base_domain_gets_no_allowance(self) -> None:
        unmapped = rules_text('free_reads = ["agents/check.py"]\n').replace('"agents/**"', '"agents/check.py"')
        self.assertEqual(judged(unmapped).why[ROW], "agents/act.py is in no domain under the base commit's " + MAP)

    def test_base_rules_that_are_missing_or_do_not_load_give_no_allowance(self) -> None:
        self.assertIn("the base commit has no " + MAP, judged(None).why[ROW])
        broken = judged('domain = "x"\n')
        self.assertEqual(broken.passed, frozenset())
        self.assertIn(f"the base commit's {MAP} does not load (", broken.why[ROW])
        self.assertIn("does not load", CB.compare([crossing(*ROW[:2])], [ROW], frozenset(), broken)[0])

    def test_widening_rules_drops_rows_and_passes(self) -> None:
        row = ROW
        wide = D.Manifest(
            tuple(replace(d, free_reads=("agents/**",)) if d.id == "agents" else d for d in MANIFEST.domains),
            MANIFEST.no_domain,
        )
        self.assertEqual(CB.crossings(CB.build(TRACKED, wide), ACT)[0], [])
        self.assertEqual(CB.compare([], [], frozenset({row})), [])

    def test_a_row_of_a_renamed_file_matches_its_base_row(self) -> None:
        old, new = ("a/old.py", "b/data.csv", "path"), ("a/x.py", "b/data.csv", "path")
        self.assertIn(new, CB.renamed([new], frozenset({old}), {"a/x.py": "a/old.py"}))
        self.assertNotIn(new, CB.renamed([new], frozenset({old}), {}))

    def test_a_malformed_base_copy_is_named_as_the_base_copy(self) -> None:
        with (
            mock.patch.object(CB.ratchet_base, "resolve", return_value="0123456789abcdef"),
            mock.patch.object(CB.ratchet_base, "texts", return_value={CB.BASELINE: "from,to\n"}),
            self.assertRaisesRegex(CB.BoundariesError, "boundaries_baseline.csv at base 0123456789ab: the header"),
        ):
            CB.base_keys([])

    def test_a_reach_into_no_domain_has_its_own_fix(self) -> None:
        c = CB.Crossing(CB.Reach("a/x.py", 3, "archive/old.py", "path"), "a", D.NO_DOMAIN)
        self.assertIn("which is in no domain", CB.message(c))
        self.assertNotIn("publishes", CB.message(c))
        self.assertEqual(found('P = "archive/old.py"\n'), [("archive/old.py", "path", D.NO_DOMAIN)])

    def test_the_list_reads_and_writes_one_form(self) -> None:
        rows = [("a/x.py", "b/data.csv", "path"), ("a/x.py", "b/mod.py", "import")]
        self.assertEqual(CB.read_list(CB.write_list(rows)), rows)
        for bad in ("from,to\n", "from,to,kind\na,b,copy\n", "from,to,kind\na,b,path\na,b,path\n"):
            with self.subTest(bad=bad), self.assertRaises(CB.BoundariesError):
                CB.read_list(bad)

    def test_the_list_keeps_each_reason_and_reads_the_old_form(self) -> None:
        a, b = ("a/x.py", "b/data.csv", "path"), ("a/x.py", "b/mod.py", "import")
        text = CB.write_list([b, a], {a: "the deploy reads it, until K2"})
        self.assertEqual(text.splitlines()[0], "from,to,kind,reason")
        self.assertEqual(CB.read_reasons(text), {a: "the deploy reads it, until K2", b: ""})
        self.assertEqual(CB.read_list("from,to,kind\na/x.py,b/mod.py,import\n"), [b])
        with self.assertRaisesRegex(CB.BoundariesError, "listed twice"):
            CB.read_list("from,to,kind,reason\na/x.py,b/mod.py,import,one\na/x.py,b/mod.py,import,two\n")

    def test_list_carries_the_reasons_of_rows_that_still_cross(self) -> None:
        row, gone = ("a/x.py", "b/data.csv", "path"), ("a/y.py", "b/data.csv", "path")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.csv"
            self.assertEqual(CB.kept_reasons(path), {})
            path.write_text(CB.write_list([row, gone], {row: "kept", gone: "dropped"}), encoding="utf-8")
            kept = CB.kept_reasons(path)
        self.assertEqual(CB.write_list([row], kept).splitlines()[1], "a/x.py,b/data.csv,path,kept")


OLD = ("a/x.py", "b/data.csv", "path")
NEW = ("a/y.py", "b/data.csv", "path")
HELD = {"a/x.py": 'P = "b/data.csv"\nimport mod\n'}


def checked(new: list[tuple[str, str, str]], gone: list[tuple[str, str, str]]) -> tuple[Any, list[str]]:
    pairs = CB.moves(new, gone, HELD, REPO, MANIFEST.owner)
    found = [CB.Crossing(CB.Reach(k[0], 3, k[1], k[2]), "a", "b") for k in new]
    return pairs, CB.compare(found, new, frozenset(gone), CB.Allowance(frozenset(pairs)))


class MovedRows(unittest.TestCase):
    # why: ADR-044 amendment 2026-12-22; a row moves with its code, one removed row for one added

    def test_a_row_moved_with_its_code_passes_with_a_notice(self) -> None:
        pairs, out = checked([NEW], [OLD])
        self.assertEqual(pairs, {NEW: OLD})
        self.assertEqual(out, [])
        notice = CB.moved(pairs)
        self.assertEqual(len(notice), 1)
        self.assertTrue(notice[0].startswith(CB.NOTICE))
        self.assertIn("a/x.py -> b/data.csv (path) moved with its code to a/y.py", notice[0])

    def test_a_new_row_with_no_matching_removal_still_fails(self) -> None:
        other = ("a/x.py", "b/sub/one.csv", "path")
        for gone in ([], [other]):
            with self.subTest(gone=gone):
                pairs, out = checked([NEW], gone)
                self.assertEqual(pairs, {})
                self.assertEqual(len(out), 1)
                self.assertIn("no allowance applies", out[0])
                self.assertFalse(out[0].startswith(CB.NOTICE))

    def test_a_removed_row_whose_base_copy_did_not_make_the_reach_moves_nothing(self) -> None:
        for copy in (None, "P = 1\n"):
            with self.subTest(copy=copy):
                self.assertEqual(CB.moves([NEW], [OLD], {"a/x.py": copy}, REPO, MANIFEST.owner), {})

    def test_two_new_rows_for_one_removal_fail(self) -> None:
        third = ("s/t/one.py", "b/data.csv", "path")
        pairs, out = checked([NEW, third], [OLD])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(len(out), 1)
        self.assertIn("no allowance applies", out[0])
        self.assertFalse(out[0].startswith(CB.NOTICE))

    def test_a_move_that_changes_kind_fails(self) -> None:
        # why: an added import row is only a notice (owner Q5), so the failing direction is import -> path
        held = {"a/x.py": 'P = "b/mod.py"\nimport mod\n'}
        path_row, import_row = ("a/x.py", "b/mod.py", "path"), ("a/y.py", "b/mod.py", "import")
        self.assertEqual(CB.moves([import_row], [path_row], held, REPO, MANIFEST.owner), {})
        pairs, out = checked([("a/y.py", "b/mod.py", "path")], [("a/x.py", "b/mod.py", "import")])
        self.assertEqual(pairs, {})
        self.assertEqual(len(out), 1)
        self.assertIn("no allowance applies", out[0])
        self.assertFalse(out[0].startswith(CB.NOTICE))

    def test_a_same_target_row_traded_across_domains_still_fails(self) -> None:
        # why: agents/act.py is Factory and a/x.py is domain a; the trade would add the pair agents -> b
        traded = ("agents/act.py", "b/data.csv", "path")
        pairs, out = checked([traded], [OLD])
        self.assertEqual(pairs, {})
        self.assertEqual(len(out), 1)
        self.assertIn("no allowance applies", out[0])
        self.assertFalse(out[0].startswith(CB.NOTICE))
        gone_file = {"a/gone.py": 'P = "b/data.csv"\n'}
        self.assertEqual(
            CB.moves([NEW], [("a/gone.py", "b/data.csv", "path")], gone_file, REPO, MANIFEST.owner),
            {NEW: ("a/gone.py", "b/data.csv", "path")},
        )
        self.assertEqual(CB.moves([traded], [("a/gone.py", "b/data.csv", "path")], gone_file, REPO, MANIFEST.owner), {})

    def test_a_renamed_files_old_row_is_not_a_removal(self) -> None:
        listed = [("a/x.py", "b/data.csv", "path")]
        base = frozenset({("a/old.py", "b/data.csv", "path"), ("a/z.py", "b/data.csv", "path")})
        with (
            mock.patch.object(CB.ratchet_base, "resolve", return_value="0123456789abcdef"),
            mock.patch.object(CB.ratchet_base, "sources", return_value={"a/x.py": "a/old.py"}),
            mock.patch.object(CB.ratchet_base, "texts", return_value={"a/z.py": "P = 1\n"}),
        ):
            gone, copies = CB.removed(listed, base)
        self.assertEqual(gone, [("a/z.py", "b/data.csv", "path")])
        self.assertEqual(copies, {"a/z.py": "P = 1\n"})


if __name__ == "__main__":
    unittest.main()
