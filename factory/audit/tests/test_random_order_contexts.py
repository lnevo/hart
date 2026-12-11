"""factory/ci/random_order.py --contexts: per-test coverage contexts for wiki/projects/repo-trim.md (T0)."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/ci")
import random_order  # noqa: E402

CONTEXT_LINE = "dynamic_context = test_function"


class Contexts(unittest.TestCase):
    def test_the_default_rc_records_no_contexts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text = random_order.coverage_rc(Path(tmp), Path(tmp)).read_text(encoding="utf-8")
        self.assertNotIn("dynamic_context", text)
        self.assertIn("core = sysmon", text)

    def test_contexts_add_the_test_function_line_to_the_run_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text = random_order.coverage_rc(Path(tmp), Path(tmp), contexts=True).read_text(encoding="utf-8")
        run = text.split("[run]\n", 1)[1]
        self.assertIn(CONTEXT_LINE + "\n", run)
        self.assertNotIn("[", run)

    def test_main_passes_contexts_and_the_timeout_to_each_suite(self) -> None:
        seen: list[tuple[str, float]] = []

        def fake(suite: str, seed: int, rc: Path | None, root: Path = random_order.ROOT, timeout: float = 0.0):
            assert rc is not None
            seen.append((rc.read_text(encoding="utf-8"), timeout))
            return random_order.Outcome(suite, 0, 0.0, "")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(random_order, "run_suite", fake):
            with redirect_stdout(io.StringIO()):
                code = random_order.main(
                    ["--seed", "1", "--coverage", tmp, "--contexts", "--timeout", "7", "factory/ci/tests"]
                )
        self.assertEqual(code, 0)
        self.assertEqual(len(seen), 1)
        self.assertIn(CONTEXT_LINE, seen[0][0])
        self.assertEqual(seen[0][1], 7.0)

    def test_main_without_contexts_keeps_the_suite_timeout(self) -> None:
        seen: list[float] = []

        def fake(suite: str, seed: int, rc: Path | None, root: Path = random_order.ROOT, timeout: float = 0.0):
            seen.append(timeout)
            return random_order.Outcome(suite, 0, 0.0, "")

        with mock.patch.object(random_order, "run_suite", fake), redirect_stdout(io.StringIO()):
            random_order.main(["--seed", "1", "factory/ci/tests"])
        self.assertEqual(seen, [random_order.SUITE_TIMEOUT])

    def test_contexts_without_coverage_is_refused(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            random_order.main(["--contexts", "factory/ci/tests"])
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("--contexts needs --coverage", err.getvalue())

    def test_branch_adds_the_branch_line_and_needs_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text = random_order.coverage_rc(Path(tmp), Path(tmp), branch=True).read_text(encoding="utf-8")
            plain = random_order.coverage_rc(Path(tmp), Path(tmp)).read_text(encoding="utf-8")
        self.assertIn("branch = true\n", text.split("[run]\n", 1)[1])
        self.assertNotIn("branch", plain)
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            random_order.main(["--branch", "factory/ci/tests"])
        self.assertIn("--branch needs --coverage", err.getvalue())


if __name__ == "__main__":
    unittest.main()
