"""factory/audit/check_hand_tables.py on a small checkout against a base commit: a new railroad table fails, code words
and sentences pass, a grown railroad table fails when the railroad total rises, entries moved between files pass, a
railroad table renamed with its file passes, no base stops the check with exit 2, and the real repo passes."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
SPEC = importlib.util.spec_from_file_location("check_hand_tables", ROOT / "factory/audit/check_hand_tables.py")
assert SPEC is not None and SPEC.loader is not None
CHT = importlib.util.module_from_spec(SPEC)
sys.modules["check_hand_tables"] = CHT
SPEC.loader.exec_module(CHT)

ENTITIES = "kind,key,master\nstation,station_id,data/stations.csv\nnot a csv,id,data/notes.json\n"
STATIONS = "station_id,station,notes\nsouth_yard,South Yard,\neast_end,East End,\nbarn,Barn,two words\n"
NAMES_PY = 'STOPS = {"South Yard": 1, "East End": 2, "Barn": 3, "west": 4}\n'
WORDS_PY = 'COLUMNS = ("id", "name", "level", "notes", "area", "cp", "role", "node")\n'
TEXT_PY = 'HELP = ["one long line of words", "two long lines of words", "three", "four", "five", "six", "7", "8"]\n'


def text(n: int, name: str = "HELP") -> str:
    """An unclear table of n entries (n >= 4): rows of a sentence and a number."""
    return f"{name} = [" + ", ".join(f'("line {i} of some words", {i})' for i in range(n)) + "]\n"


def rail(n: int, name: str) -> str:
    return f"{name} = [" + ", ".join(f'("South Yard", "East End", {i})' for i in range(n)) + "]\n"


def rules(n: int) -> str:
    return "RULES = {" + ", ".join(f'"rule{i}": "A sentence that says what rule {i} blocks."' for i in range(n)) + "}\n"


class Checkout(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.write("factory/data/entities.csv", ENTITIES)
        self.write("data/stations.csv", STATIONS)
        self.git("init", "-q")
        env = {k: v for k, v in os.environ.items() if k != "CHECK_BASE"}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(self.root), *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def base(self) -> None:
        """Commit what is written so far and make it the base commit."""
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        os.environ["CHECK_BASE"] = self.git("rev-parse", "HEAD")

    def run_check(self, *args: str, stage: bool = True) -> tuple[int, str]:
        if stage:
            self.git("add", "-A")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = CHT.main(list(args), root=self.root)
        return code, out.getvalue()

    def test_a_new_table_of_railroad_names_fails(self):
        self.base()
        self.write("tools/stops.py", NAMES_PY)
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("tools/stops.py:1: STOPS is a new railroad table (3 railroad names (station))", out)

    def test_a_railroad_table_at_the_base_passes_and_may_not_grow(self):
        self.write("tools/stops.py", NAMES_PY)
        self.base()
        self.assertEqual(self.run_check()[0], 0)
        grown = NAMES_PY.replace('"west": 4', '"west": 4, "north": 5')
        self.assertNotEqual(grown, NAMES_PY)
        self.write("tools/stops.py", grown)
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("tools/stops.py:1: STOPS has 5 entries, 4 at the base", out)

    def test_a_railroad_table_may_not_be_added_even_when_one_goes(self):
        self.write("tools/stops.py", NAMES_PY)
        self.base()
        (self.root / "tools/stops.py").unlink()
        self.write("tools/other.py", NAMES_PY + "".join(f"x{i} = {i}\n" for i in range(40)))  # not a rename
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("tools/other.py:1: STOPS is a new railroad table", out)

    def test_a_railroad_table_renamed_with_its_file_passes(self):
        self.write("tools/stops.py", NAMES_PY + "\n# the rest of the file\n" * 3)
        self.base()
        self.git("mv", "tools/stops.py", "tools/moved.py")
        code, out = self.run_check()
        self.assertEqual(code, 0, out)

    def test_an_untracked_script_counts_as_new(self):
        self.write(".gitignore", "ignored/\n")
        self.base()
        self.write("tools/new.py", text(6, "NEW"))
        self.write("ignored/skip.py", NAMES_PY)
        code, out = self.run_check(stage=False)
        self.assertEqual(code, 1, out)
        self.assertIn("tools/new.py:1: NEW has 6 entries, 0 at the base", out)
        self.assertNotIn("ignored/", out)
        self.write("tools/new.py", NAMES_PY)
        code, out = self.run_check(stage=False)
        self.assertIn("tools/new.py:1: STOPS is a new railroad table", out)

    def test_code_words_pass_and_new_table_entries_fail(self):
        self.base()
        self.write("tools/cols.py", WORDS_PY)
        self.assertEqual(self.run_check()[0], 0)
        self.write("tools/help.py", TEXT_PY)
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("tools/help.py:1: HELP has 8 entries, 0 at the base", out)

    def test_a_list_of_repo_paths_may_grow(self):
        for name in "abcdefghi":
            self.write(f"tools/site/{name}.py", "")
        listed = lambda n: (
            "TOOLS = (" + ", ".join(f'"tools/site/{c}.py"' for c in "abcdefghi"[:n]) + ', "tools/site")\n'
        )
        self.write("tools/inputs.py", listed(8))
        self.base()
        self.write("tools/inputs.py", listed(9))
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("tools/inputs.py:1\tTOOLS\tpaths", self.run_check("--list")[1])

    def test_a_list_with_one_string_that_is_no_path_is_not_paths(self):
        for name in "abcdefgh":
            self.write(f"tools/site/{name}.py", "")
        listed = lambda n: (
            "TOOLS = (" + ", ".join(f'"tools/site/{c}.py"' for c in "abcdefgh"[:n]) + ', "tools/site/gone.py")\n'
        )
        self.write("tools/inputs.py", listed(7))
        self.base()
        self.write("tools/inputs.py", listed(8))
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("tools/inputs.py:1: TOOLS has 9 entries, 8 at the base", out)

    def test_a_guard_rules_dict_of_sentences_may_grow(self):
        self.write("tools/guard.py", rules(4))
        self.base()
        self.write("tools/guard.py", rules(9))
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("0 problems", out)
        code, out = self.run_check("--list")
        self.assertIn("tools/guard.py:1\tRULES\tsentences", out)

    def test_a_rules_dict_of_records_of_sentences_may_grow(self):
        def records(n: int) -> str:
            return (
                "RULES = {"
                + ", ".join(
                    f'"r{i}": Rule("Rule {i} blocks this kind of command.", f"run {{CMD}} {i} instead of it", {i})'
                    for i in range(n)
                )
                + "}\n"
            )

        self.write("tools/guard.py", records(4))
        self.base()
        self.write("tools/guard.py", records(9))
        code, out = self.run_check()
        self.assertEqual(code, 0, out)

    def test_descriptions_with_a_few_short_ones_may_grow(self):
        def described(n: int) -> str:
            short = {1: "the parked features", 3: "their control-point masts"}
            return (
                "OTHER = {"
                + ", ".join(f'"m{i}": "{short.get(i, f"the {i} things this module reads")}"' for i in range(n))
                + "}\n"
            )

        self.write("tools/guide.py", described(8))
        self.base()
        self.write("tools/guide.py", described(9))
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        code, out = self.run_check("--list")
        self.assertIn("tools/guide.py:1\tOTHER\tsentences", out)

    def test_one_word_or_mostly_short_values_are_not_sentences(self):
        tables = {
            t.name: t.sentences
            for t in CHT.py_tables(
                "x.py",
                (
                    'ONE = {"a": "one two three four", "b": "word", "c": "one two three four", "d": "five six seven eight"}\n'
                    'SHORT = {"a": "two words", "b": "two more", "c": "and two", "d": "one two three four"}\n'
                    'NUMS = {"a": 1, "b": 2, "c": 3, "d": 4}\n'
                    'WORDS = {"a": "x", "b": "y", "c": "z", "d": "w"}\n'
                ),
            )
        }
        self.assertEqual(tables, {"ONE": False, "SHORT": False, "NUMS": False, "WORDS": False})

    def test_more_than_one_title_case_name_is_not_sentences(self):
        long = '"the {} things this module reads"'
        body = ", ".join(f'"m{i}": {long.format(i)}' for i in range(6))
        src = (
            f'ONE = {{{body}, "x": "South Yard"}}\n'
            f'TWO = {{{body}, "x": "South Yard", "y": "East End Siding"}}\n'
            f'LOWER = {{{body}, "x": "the parked features", "y": "their control-point masts"}}\n'
        )
        tables = {t.name: t.sentences for t in CHT.py_tables("x.py", src)}
        self.assertEqual(tables, {"ONE": True, "TWO": False, "LOWER": True})
        js = f'const J = {{a: {long.format(1)}, b: {long.format(2)}, c: "South Yard", d: "East End"}};\n'
        self.assertEqual([t.sentences for t in CHT.js_tables("x.js", js)], [False])

    def test_a_long_tuple_of_numbers_may_not_grow(self):
        def numbers(n: int) -> str:
            return "OFFSETS = (" + ", ".join(f"({i}, {i * 2})" for i in range(n)) + ")\n"

        self.write("tools/offsets.py", numbers(200))
        self.base()
        self.write("tools/offsets.py", numbers(201))
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("tools/offsets.py:1: OFFSETS has 201 entries, 200 at the base", out)

    def test_a_railroad_table_that_drops_its_names_still_counts_as_railroad(self):
        def ids(names: list[str]) -> str:
            return "STOPS = (" + ", ".join(f'"{n}"' for n in names) + ")\n"

        self.write("tools/stops.py", ids(["south_yard", "east_end", "barn", "w1", "w2", "w3", "w4", "w5"]))
        self.base()
        self.write("tools/stops.py", ids([f"s{i}" for i in range(8)]))
        self.assertEqual(self.run_check()[0], 0)
        self.write("tools/stops.py", ids([f"s{i}" for i in range(9)]))
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("tools/stops.py:1: STOPS has 9 entries, 8 at the base", out)
        code, out = self.run_check("--list")
        self.assertIn("tools/stops.py:1\tSTOPS\tsetting", out)

    def test_a_table_that_gains_names_is_classed_by_the_head(self):
        self.write("tools/stops.py", 'STOPS = ("a", "b", "c", "d", "e", "f", "g", "h")\n')
        self.base()
        self.write("tools/stops.py", 'STOPS = ("south_yard", "east_end", "c", "d", "e", "f", "g", "h")\n')
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn("tools/stops.py:1: STOPS is a new railroad table", out)

    def test_entries_moved_between_railroad_tables_in_two_files_pass(self):
        self.write("tools/a.py", rail(6, "A"))
        self.write("tools/b.py", rail(5, "B"))
        self.base()
        self.write("tools/a.py", rail(5, "A"))
        self.write("tools/b.py", rail(6, "B"))
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn("0 problems", out)
        self.write("tools/b.py", rail(7, "B"))
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("tools/b.py:1: B has 7 entries, 5 at the base", out)

    def test_a_table_that_shrinks_passes(self):
        self.write("tools/a.py", rail(6, "A"))
        self.base()
        self.write("tools/a.py", rail(4, "A"))
        self.assertEqual(self.run_check()[0], 0)

    def test_no_base_stops_with_exit_2(self):
        self.write("tools/a.py", text(6))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "c")
        code, out = self.run_check()
        self.assertEqual(code, 2)
        self.assertIn("no base commit", out)
        os.environ["CHECK_BASE"] = "nope"
        code, out = self.run_check()
        self.assertEqual(code, 2)
        self.assertIn("CHECK_BASE=nope is not a commit", out)

    def test_list_needs_no_base(self):
        self.write("tools/stops.py", NAMES_PY)
        code, out = self.run_check("--list")
        self.assertEqual(code, 0)
        self.assertIn("tools/stops.py:1\tSTOPS\trailroad", out)

    def test_javascript_tables_and_tests_and_archive(self):
        self.base()
        self.write(
            "www/play/game.js",
            'const STN = [\n  "South Yard", // a comment, with commas\n  "East End",'
            ' `Barn`, "x", "y", "z", 1, 2];\nfunction f() { return {a: 1}; }\n',
        )
        self.write("archive/old.py", NAMES_PY)
        self.write("archive/code/parked/nx.py", NAMES_PY)
        self.write("tools/tests/test_x.py", NAMES_PY)
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("www/play/game.js:1: STN is a new railroad table", out)
        self.assertNotIn("archive/", out)
        self.assertNotIn("parked/", out)
        self.assertNotIn("tests/", out)

    def test_a_name_assigned_twice_counts_its_largest_copy(self):
        self.write("tools/a.py", rail(6, "A") + rail(4, "A"))
        self.base()
        self.write("tools/a.py", rail(4, "A") + rail(6, "A"))
        self.assertEqual(self.run_check()[0], 0)
        self.write("tools/a.py", rail(4, "A") + rail(7, "A"))
        self.assertEqual(self.run_check()[0], 1)

    def test_words_that_explain_a_key_pick_no_column(self):
        self.write("factory/data/entities.csv", ENTITIES + "override,station_id by kind (split rows),data/over.csv\n")
        self.write("data/over.csv", "station_id,kind\nwest_yard,split\nnorth_yard,track\n")
        self.base()
        self.write("tools/cols.py", 'COLUMNS = ("split", "track", "level", "kind", "id", "name", "role", "node")\n')
        self.assertEqual(self.run_check()[0], 0)


class JavaScript(unittest.TestCase):
    def tables(self, src: str) -> dict[str, tuple[int, tuple[str, ...]]]:
        return {t.name: (t.entries, t.strings) for t in CHT.js_tables("x.js", src)}

    def test_a_regex_literal_is_one_token(self):
        got = self.tables('const R = [/[(]/, "a"];\nconst S = ["q", "r"];\nconst D = [a / 2, b];\n')
        self.assertEqual(got["R"], (2, ("a",)))
        self.assertEqual(got["S"], (2, ("q", "r")))
        self.assertEqual(got["D"], (2, ()))

    def test_an_object_or_list_of_sentences_is_sentences(self):
        src = (
            'const S = {a: "one two three four", "b": \'five six seven eight\'};\n'
            'const L = ["one two three four", `five six seven eight`];\n'
            'const N = {a: "one two three four", b: 4};\nconst W = ["one two three four", "short one"];\n'
        )
        got = {t.name: t.sentences for t in CHT.js_tables("x.js", src)}
        self.assertEqual(got, {"S": True, "L": True, "N": False, "W": False})

    def test_a_trailing_comma_adds_no_entry(self):
        self.assertEqual(self.tables('const A = ["a", "b", "c",];\n')["A"], (3, ("a", "b", "c")))

    def test_bare_keys_and_a_wrapper_call_are_seen(self):
        got = self.tables(
            'const B = Object.freeze({\n  SouthYard: "x", EastEnd: "y",\n});\n'
            'const M = new Map([["a", 1], ["b", 2]]);\n'
        )
        self.assertEqual(got["B"], (2, ("SouthYard", "x", "EastEnd", "y")))
        self.assertEqual(got["M"], (2, ("a", "b")))


class Repo(unittest.TestCase):
    def test_the_repo_passes(self):
        env = dict(os.environ)
        # why: a detached tree with no origin/main (CI's trim-measure) has no merge base; the tables are then checked against HEAD
        if (
            "CHECK_BASE" not in env
            and subprocess.run(["git", "merge-base", "HEAD", "origin/main"], cwd=ROOT, capture_output=True).returncode
        ):
            env["CHECK_BASE"] = "HEAD"
        done = subprocess.run(
            [sys.executable, str(ROOT / "factory/audit/check_hand_tables.py")],
            cwd=ROOT,
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
