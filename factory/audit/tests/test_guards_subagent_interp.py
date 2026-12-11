from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, load  # noqa: E402

GUARD = load(ROOT / ".claude/hooks/subagent_guard.py", "hart_subagent_guard_interp_test")
import subagent_interp as interp  # noqa: E402


class GuardUsesModule(unittest.TestCase):
    def test_guard_names_are_the_module_names(self) -> None:
        for name in ("SOURCES", "expands", "inline_code", "plain", "reads_stdin", "script_expansion", "script_index"):
            self.assertIs(getattr(GUARD, name), getattr(interp, name), name)


class ScriptIndex(unittest.TestCase):
    def test_script_after_options_with_values(self) -> None:
        self.assertEqual(interp.script_index("python3", ["-W", "ignore", "-u", "run.py"]), 3)
        self.assertEqual(interp.script_index("perl", ["-lI", "lib", "s.pl"]), 2)
        self.assertEqual(interp.script_index("node", ["-r", "mod", "app.js"]), 2)

    def test_code_and_stdin(self) -> None:
        self.assertEqual(interp.script_index("python3", ["-c", "print(1)"]), -1)
        self.assertEqual(interp.script_index("ruby", ["-e", "p 1"]), -1)
        self.assertIsNone(interp.script_index("python3", ["-u", "-"]))
        self.assertIsNone(interp.script_index("python3", ["-W", "ignore"]))

    def test_reads_stdin(self) -> None:
        self.assertTrue(interp.reads_stdin("perl", ["-I", "lib"]))
        self.assertFalse(interp.reads_stdin("python3", ["run.py"]))


class Cluster(unittest.TestCase):
    def test_letters(self) -> None:
        self.assertEqual(interp.cluster("-uc", "python"), ("code", 2))
        self.assertEqual(interp.cluster("-W", "python"), ("next", 1))
        self.assertEqual(interp.cluster("-u", "python"), ("", 0))


class Expansion(unittest.TestCase):
    def test_script_and_module_expansions_block(self) -> None:
        self.assertEqual(interp.script_expansion("python3", ["$s"])[0], "expansion-program")
        self.assertEqual(interp.script_expansion("source", ["$f"])[0], "expansion-program")
        self.assertEqual(interp.script_expansion("python3", ["-X", "dev", "-m", "$m"])[0], "expansion-program")

    def test_written_out_module_passes(self) -> None:
        self.assertIsNone(interp.script_expansion("python3", ["-m", "unittest", "$t"]))
        self.assertEqual(interp.module_words(["-u", "-m", "unittest"]), ["unittest"])
        self.assertEqual(interp.module_word("node", ["-m", "x"]), "")

    def test_inline_code(self) -> None:
        self.assertEqual(interp.inline_code(["-c", "print(1)"], "body"), "body print(1)")


if __name__ == "__main__":
    unittest.main()
