from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import check_layout_runner as runner  # noqa: E402
from hartlib.layout import paths, tables  # noqa: E402

NAMES = [
    "panel-contracts",
    "sml-invariants",
    "wiring-crosswalk",
    "layout-facts",
    "railroad-facts",
    "devices",
    "parked",
    "phase02",
]


def quiet(func, *args):  # type: ignore[no-untyped-def]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = func(*args)
    return code, out.getvalue(), err.getvalue()


class LayoutRunnerTest(unittest.TestCase):
    def test_the_eight_checks_in_order(self) -> None:
        self.assertEqual([n for n, _ in runner.CHECKS], NAMES)

    def test_repo_checks_pass_with_their_own_lines(self) -> None:
        # why: panel-contracts needs the schematic-maps submodule, which a bare worktree lacks
        names = [n for n in NAMES if n != "panel-contracts"]
        code, out, err = quiet(runner.run, names)
        self.assertEqual((code, err), (0, ""), out)
        for name in names:
            self.assertIn(f"== {name} ==", out)
        self.assertIn("SML destinationMast entries:", out)
        self.assertIn("wired heads match tables.xml", out)
        self.assertIn("layout facts: ", out)
        self.assertIn("railroad facts: ", out)
        self.assertIn("ok: tables.xml holds no parked element or name", out)
        self.assertIn("PASS hart phase 0–2 checks", out)
        self.assertTrue(out.rstrip().endswith("layout runner: 7 checks, 0 failed"), out)

    def test_tables_xml_is_parsed_once(self) -> None:
        names = [n for n in NAMES if n != "panel-contracts"]
        with mock.patch.object(tables, "_parse", wraps=tables._parse) as parse:
            quiet(runner.run, names)
        self.assertEqual(parse.call_count, 1)

    def test_reads_are_shared_only_while_the_runner_runs(self) -> None:
        original = tables.read
        with runner.shared_tables_read():
            self.assertIs(tables.read(paths.TABLES_XML), tables.read(paths.TABLES_XML))
            self.assertIs(tables.read(), tables.read(paths.TABLES_XML))
        self.assertIs(tables.read, original)

    def test_a_failing_check_does_not_stop_the_rest(self) -> None:
        calls: list[str] = []

        def make(name: str, code: int):  # type: ignore[no-untyped-def]
            def check() -> int:
                calls.append(name)
                print(f"message of {name}")
                return code

            return check

        fake = (("a", make("a", 0)), ("b", make("b", 1)), ("c", make("c", 2)), ("d", make("d", 0)))
        with mock.patch.object(runner, "CHECKS", fake):
            code, out, _ = quiet(runner.run, None)
        self.assertEqual((code, calls), (2, ["a", "b", "c", "d"]))
        self.assertIn("message of b", out)
        self.assertIn("layout runner: 4 checks, 2 failed: b (exit 1), c (exit 2)", out)

    def test_an_exit_or_a_crash_is_that_checks_failure(self) -> None:
        def leaves() -> int:
            raise SystemExit(2)

        def leaves_with_text() -> int:
            raise SystemExit("no tools/hartlib/src")

        def crashes() -> int:
            raise ValueError("boom")

        self.assertEqual(quiet(runner.run_one, "x", leaves)[0], 2)
        code, _, err = quiet(runner.run_one, "x", leaves_with_text)
        self.assertEqual((code, err), (1, "no tools/hartlib/src\n"))
        code, _, err = quiet(runner.run_one, "x", crashes)
        self.assertEqual(code, 1)
        self.assertIn("ValueError: boom", err)


if __name__ == "__main__":
    unittest.main()
