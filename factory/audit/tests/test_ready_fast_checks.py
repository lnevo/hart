"""make ready fast_checks: lane FC of wiki/projects/ci-repeat-work.md."""

from __future__ import annotations

import contextlib
import sys
import unittest
from collections.abc import Iterator
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ready  # noqa: E402
import ready_github  # noqa: E402
import ready_tools  # noqa: E402
from ready_text import ReadyError  # noqa: E402
from ready_tools import Step  # noqa: E402

HERE = Path(".")
RUFF = Step("ruff ratchet", ("sh", "-c", "echo 'E501 line too long'; exit 1"))
PASSES = Step("py sizes", ("true",))


class FastChecks(unittest.TestCase):
    def setUp(self) -> None:
        self.said: list[str] = []
        self.rows: list[str] = []

    def check(self, touched: set[str], light: tuple[Step, ...] = (), ux: Step | None = None) -> None:
        @contextlib.contextmanager
        def substep(name: str) -> Iterator[None]:
            self.rows.append(name)
            yield

        tools = ready_tools.Tools(say=self.said.append, light=light, ux_changed=ux, substep=substep)
        ready_github.fast_checks(
            HERE, tools, touched, lambda steps: ready.run_every(HERE, steps, touched, self.said.append, lambda _t: None)
        )

    def test_a_ux_page_failure_warns_and_the_light_steps_run(self) -> None:
        ux = Step("ux changed pages", ("sh", "-c", "echo 'work fell 9.4 -> 9.3'; exit 1"), only_if_changed="www/")
        self.check({"www/p.html"}, (PASSES,), ux)
        self.assertIn("work fell 9.4 -> 9.3", "\n".join(self.said))
        self.assertEqual(["ux changed pages", "py sizes"], self.rows)

    def test_a_step_that_is_not_due_runs_nothing_and_writes_no_row(self) -> None:
        self.check({"a.txt"}, ux=Step("ux changed pages", ("false",), only_if_changed="www/"))
        self.assertEqual(([], []), (self.said, self.rows))

    def test_a_failed_light_step_stops_the_run_after_every_step_ran(self) -> None:
        leak = Step("public text", ("sh", "-c", "echo 'a name leaked'; exit 1"))
        with self.assertRaisesRegex(ReadyError, "(?s)nothing was pushed.*a name leaked"):
            self.check({"a.txt"}, (leak, PASSES))
        self.assertEqual(["public text", "py sizes"], self.rows)


class RunEvery(unittest.TestCase):
    def test_every_step_runs_and_each_failure_is_named_a_missing_program_too(self) -> None:
        seen: list[str] = []
        gone = Step("gone", ("/nonexistent/fc-no-such-program",))
        with self.assertRaises(ready_tools.Failures) as caught:
            ready.run_every(HERE, [gone, PASSES, RUFF], set(), seen.append, seen.append)
        heads = [p.splitlines()[0] for p in caught.exception.parts]
        self.assertTrue(heads[0].startswith("gone did not start:"), heads)
        self.assertEqual("ruff ratchet failed (1):", heads[1])
        self.assertEqual(3, len(seen))


class OnePlace(unittest.TestCase):
    # why: owner 12-20 Q4, each check in one place; CI holds ruff, mypy, the ratchets and the static jobs
    def test_make_ready_runs_no_check_ci_holds_and_keeps_r26(self) -> None:
        # why: lead 12-21; boundaries runs in CI's guards and on make land's merged tree, not here
        scripts = [s.argv[1] for s in ready_tools.LIGHT]
        self.assertEqual(["factory/audit/check_public_text.py"], scripts)


if __name__ == "__main__":
    unittest.main()
