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


def quiet(func, *args):  # type: ignore[no-untyped-def]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = func(*args)
    return code, out.getvalue(), err.getvalue()


class LayoutRunnerTest(unittest.TestCase):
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
