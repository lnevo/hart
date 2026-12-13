"""verdict.py: the shared end of the factory/audit/check_*.py mains (wiki/projects/repo-trim.md, S1-Fd)."""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from collections.abc import Callable
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import verdict as V  # noqa: E402


def captured(call: Callable[[], int]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = call()
    return code, out.getvalue(), err.getvalue()


class VerdictTest(unittest.TestCase):
    def test_no_finding_prints_ok_and_returns_0(self) -> None:
        self.assertEqual(captured(lambda: V.verdict([], "OK: clean", "hint")), (0, "OK: clean\n", ""))

    def test_findings_print_after_fail_then_the_hint_and_return_1(self) -> None:
        self.assertEqual(captured(lambda: V.verdict(["a", "b"], "OK", "fix it")), (1, "FAIL a\nFAIL b\nfix it\n", ""))

    def test_no_hint_prints_only_the_findings(self) -> None:
        self.assertEqual(captured(lambda: V.verdict(["a"], "OK")), (1, "FAIL a\n", ""))

    def test_a_callable_hint_sees_the_findings(self) -> None:
        got = captured(lambda: V.verdict(["a", "b"], "OK", lambda found: f"{len(found)} place(s)"))
        self.assertEqual(got, (1, "FAIL a\nFAIL b\n2 place(s)\n", ""))

    def test_a_callable_hint_is_not_called_when_clean(self) -> None:
        def hint(found: object) -> str:
            raise AssertionError("called")

        self.assertEqual(captured(lambda: V.verdict([], "OK", hint)), (0, "OK\n", ""))

    def test_run_reports_what_find_returns(self) -> None:
        self.assertEqual(captured(lambda: V.run(lambda: ["a"], OSError, "OK", "h")), (1, "FAIL a\nh\n", ""))
        self.assertEqual(captured(lambda: V.run(list, OSError, "OK")), (0, "OK\n", ""))

    def test_run_prints_a_named_error_as_fail_and_returns_1(self) -> None:
        def broken() -> list[str]:
            raise OSError("no git")

        self.assertEqual(captured(lambda: V.run(broken, (ValueError, OSError), "OK", "h")), (1, "FAIL no git\n", ""))

    def test_run_lets_an_unnamed_error_through(self) -> None:
        def broken() -> list[str]:
            raise KeyError("x")

        with self.assertRaises(KeyError):
            V.run(broken, OSError, "OK")


if __name__ == "__main__":
    unittest.main()
