"""make ready fast_checks: lane FC of wiki/projects/ci-repeat-work.md."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import R, ReadyCase, sh  # noqa: E402

import capacity  # noqa: E402
import ready_github  # noqa: E402
import ready_tools  # noqa: E402

RUFF = R.Step("ruff ratchet", ("sh", "-c", "echo 'E501 line too long'; exit 1"))
CEILING = R.Step("make static", ("sh", "-c", "echo 'factory-ceiling: 12 over 10'; exit 1"))
PASSES = R.Step("py sizes", ("true",))


def marker(path: Path, name: str) -> R.Step:
    return R.Step(name, (sys.executable, "-c", f"open({str(path)!r}, 'a').write({name!r} + '\\n')"))


class Ship(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        self.ran = self.tmp / "ran.txt"
        self.golden: list[str] = []

    def ship_with(self, checks: Sequence[R.Step], **over: object) -> object:
        self.change()
        return self.ship(
            checks=tuple(checks),
            data_tests=(marker(self.ran, "changed tests"),),
            golden=lambda repo, base, body, say: self.golden.append(base),
            **over,
        )

    def ran_steps(self) -> list[str]:
        return self.ran.read_text().splitlines() if self.ran.exists() else []

    def test_two_failing_fast_checks_both_show_with_their_log_lines(self) -> None:
        with self.assertRaises(R.ReadyError) as caught:
            self.ship_with((RUFF, PASSES, CEILING))
        text = str(caught.exception)
        self.assertIn("2 fast check(s) failed (ruff ratchet failed (1):; make static failed (1):)", text)
        self.assertIn("E501 line too long", text)
        self.assertIn("factory-ceiling: 12 over 10", text)

    def test_nothing_slow_runs_after_a_fast_failure(self) -> None:
        with self.assertRaises(R.ReadyError):
            self.ship_with((RUFF,))
        self.assertEqual([], self.ran_steps())
        self.assertEqual([], self.golden)
        self.assertEqual([], self.remote_calls)
        self.assertEqual("", sh("git", "ls-remote", "origin", "agent/claude/topic", cwd=self.wt))

    def test_a_check_failure_and_a_report_card_failure_show_together(self) -> None:
        refuse = R.Step("report cards gate", ("sh", "-c", "echo 'project fell 9.448 -> 9.446'; exit 1"))
        with self.assertRaises(R.ReadyError) as caught:
            self.ship_with((CEILING,), report_cards=refuse, light=(marker(self.ran, "public-text"),))
        text = str(caught.exception)
        self.assertIn("factory-ceiling: 12 over 10", text)
        self.assertIn("project fell 9.448 -> 9.446", text)
        self.assertEqual(["public-text"], self.ran_steps())  # why: the light step ran after both failures

    def test_all_passing_runs_the_tests_golden_and_remote_as_before(self) -> None:
        shipped = self.ship_with((PASSES, marker(self.ran, "make static")))
        self.assertEqual(["make static", "changed tests"], self.ran_steps())
        self.assertEqual(1, len(self.golden))
        self.assertEqual([shipped.log], self.remote_calls)  # type: ignore[attr-defined]


class RunEvery(unittest.TestCase):
    def test_every_step_runs_and_failures_name_each(self) -> None:
        seen: list[str] = []
        with self.assertRaises(ready_tools.Failures) as caught:
            R.run_every(Path("."), [RUFF, PASSES, CEILING], set(), seen.append, seen.append)
        self.assertEqual(["ruff ratchet failed (1):", "make static failed (1):"],
                         [p.splitlines()[0] for p in caught.exception.parts])  # fmt: skip
        self.assertEqual(3, len(seen))  # why: one command line per step, the passing one included


class KeepGoingScript(unittest.TestCase):
    def run_script(self, steps: Sequence[R.Step]) -> subprocess.CompletedProcess[str]:
        script = ready_github.remote_script(steps, keep_going=True)
        self.assertNotIn("$", script)  # why: make remote's CMD would expand it
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def test_two_failures_both_named_exit_one_and_no_pass_line(self) -> None:
        done = self.run_script([R.Step("a", ("false",)), R.Step("b", ("true",)), R.Step("c", ("false",))])
        self.assertEqual(1, done.returncode)
        self.assertEqual(["--- a", "--- a FAILED", "--- b", "--- c", "--- c FAILED"], done.stdout.splitlines())

    def test_all_passing_prints_the_pass_line(self) -> None:
        done = self.run_script([R.Step("a", ("true",)), R.Step("b", ("true",))])
        self.assertEqual(0, done.returncode)
        self.assertEqual(["--- a", "--- b", ready_github.CHECKS_PASSED], done.stdout.splitlines())


class OnWindows(unittest.TestCase):
    def test_windows_failures_and_a_mac_step_failure_show_together(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        scripts: list[str] = []

        def remote(_repo: Path, argv: Sequence[str], log: Path) -> int:
            scripts.append(argv[-1])
            log.write_text("--- ruff ratchet\n--- ruff ratchet FAILED\n--- make static\n--- make static FAILED\n")
            return 1

        busy = capacity.Snapshot(
            cores=8, load1=11.0, load5=11.0, claude=0, max_agents=8, heavy_slots=1, heavy_busy=0, busy_load=None
        )
        probes = capacity.HeavyProbes(
            mac=lambda: busy, box=lambda: capacity.Remote("up", 2, 0, 8, "box"), sendable=lambda: ""
        )
        local: list[list[str]] = []

        def on_mac(steps: Sequence[R.Step]) -> None:
            local.append([s.name for s in steps])
            raise ready_tools.Failures(["report cards gate failed (1):\nproject fell"])

        tools = ready_tools.Tools(
            log_dir=tmp,
            probes=probes,
            remote_checks=remote,
            say=lambda _: None,
            checks=(RUFF, CEILING),
            light=(),
            ux_changed=None,
            report_cards=R.Step("report cards gate", ("false",)),
        )
        with self.assertRaises(R.ReadyError) as caught:
            ready_github.fast_checks(tmp, tools, set(), on_mac)
        text = str(caught.exception)
        self.assertIn("failed: ruff ratchet, make static", text)
        self.assertIn("project fell", text)
        self.assertIn("ok() { true; }", scripts[0])  # why: the Windows script keeps going past a failed step
        self.assertEqual([["report cards gate"]], local)


if __name__ == "__main__":
    unittest.main()
