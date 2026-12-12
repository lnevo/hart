"""make ready's trim gate, lane F42 of wiki/projects/process-followups.md."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import capacity  # noqa: E402
import ready_github  # noqa: E402
import ready_tools  # noqa: E402
from ready_case import R, ReadyCase  # noqa: E402

STEPS = (
    ready_tools.Step("mypy ratchet", (sys.executable, "factory/audit/check_mypy.py")),
    ready_tools.Step(ready_tools.HABITS_STEP, (sys.executable, "factory/audit/check_habits.py")),
    ready_tools.Step("make static", ready_tools.STATIC),
)
FELL = ready_tools.TrimPlan(True, False, "b" * 40)
FELL_WITH_RECORDS = ready_tools.TrimPlan(True, True, "b" * 40)


def mac(load1: float) -> capacity.Snapshot:
    return capacity.Snapshot(
        cores=8, load1=load1, load5=load1, claude=0, max_agents=8, heavy_slots=1, heavy_busy=0, busy_load=None
    )


class RunChecks(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.local: list[list[str]] = []
        self.sent: list[str] = []

    def remote(self, _repo: Path, argv: Sequence[str], log: Path) -> int:
        self.sent.append(argv[-1])
        log.write_text(ready_github.CHECKS_PASSED + "\n", encoding="utf-8")
        return 0

    def run_checks(self, trim: ready_tools.TrimPlan, busy: bool) -> str:
        probes = capacity.HeavyProbes(
            mac=lambda: mac(11.0 if busy else 1.0),
            box=lambda: capacity.Remote("up", 2, 0, 8, "box"),  # type: ignore[arg-type]
            sendable=lambda: "",
        )
        tools = ready_tools.Tools(
            log_dir=self.tmp, probes=probes, remote_checks=self.remote, say=lambda _l: None, trim_plan=trim
        )
        local = lambda steps: self.local.append([" ".join(s.argv[1:]) for s in steps])  # noqa: E731
        return ready_github.run_checks(self.tmp, tools, STEPS, set(), local)

    def test_fell_with_the_checks_sent_to_windows_drops_habits_and_names_ci(self) -> None:
        line = self.run_checks(FELL_WITH_RECORDS, busy=True)
        self.assertEqual([], self.local)
        self.assertNotIn("check_habits.py", self.sent[0])
        self.assertNotIn("make static", self.sent[0].replace("--- make static", ""))
        self.assertIn("factory/agent/ready_tools.py static-without habits", self.sent[0])
        self.assertIn("check_mypy.py", self.sent[0])
        self.assertIn("not run on Windows", line)
        self.assertIn("left to CI's trim-measure and habits jobs", line)

    def test_fell_false_keeps_habits(self) -> None:
        self.assertEqual("", self.run_checks(ready_tools.TrimPlan(base="b" * 40), busy=True))
        self.assertIn("factory/audit/check_habits.py", self.sent[0])
        self.assertNotIn("static-without", self.sent[0])

    def test_fell_with_both_records_here_keeps_habits_on_the_mac(self) -> None:
        self.assertEqual("", self.run_checks(FELL_WITH_RECORDS, busy=False))
        self.assertEqual([["factory/audit/check_mypy.py", "factory/audit/check_habits.py", "static"]], self.local)

    def test_fell_without_records_drops_habits_on_the_mac(self) -> None:
        line = self.run_checks(FELL, busy=False)
        self.assertEqual(
            [["factory/audit/check_mypy.py", "factory/agent/ready_tools.py static-without habits"]], self.local
        )
        self.assertIn("not run on the Mac", line)

    def test_steps_without_habits_leave_nothing_to_ci(self) -> None:
        kept, left = ready_tools.without_habits(STEPS[:1])
        self.assertEqual((list(STEPS[:1]), False), (kept, left))


class DefaultTrim(unittest.TestCase):
    def trim(self, out: str, table_code: int) -> tuple[ready_tools.TrimPlan, list[Any]]:
        calls: list[Any] = []

        def table(argv: Sequence[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
            calls.append(list(argv))
            return subprocess.CompletedProcess(argv, table_code, "", "")

        with mock.patch.object(ready_tools, "run", return_value=out), mock.patch.object(subprocess, "run", table):
            return ready_tools.default_trim(Path("."), "b" * 40, lambda _l: None), calls

    def test_fell_true_asks_for_both_records(self) -> None:
        plan, calls = self.trim("fell=true\n", 0)
        self.assertEqual(ready_tools.TrimPlan(True, True, "b" * 40), plan)
        self.assertEqual(["--table", "b" * 40, "HEAD"], calls[0][-3:])

    def test_a_missing_record_is_not_here(self) -> None:
        self.assertFalse(self.trim("fell=true\n", 1)[0].records_here)

    def test_fell_false_reads_no_record(self) -> None:
        plan, calls = self.trim("fell=false\n", 0)
        self.assertEqual((False, []), (plan.fell, calls))

    def test_a_failed_gate_stops_make_ready(self) -> None:
        with mock.patch.object(ready_tools, "run", side_effect=R.ReadyError("trim_coverage.py failed")):
            with self.assertRaises(R.ReadyError):
                ready_tools.default_trim(Path("."), "b" * 40, lambda _l: None)


class StaticWithout(unittest.TestCase):
    def test_the_regex_is_make_statics_less_the_dropped_job(self) -> None:
        seen: dict[str, str] = {}

        def check(argv: Sequence[str], **kw: Any) -> subprocess.CompletedProcess[str]:
            seen["only"] = kw["env"]["CHECK_ONLY"]
            return subprocess.CompletedProcess(argv, 0, "", "")

        jobs = "ruff x\npanels-tables y\nhabits z\nrulings w\n"
        with mock.patch.object(ready_tools, "run", return_value=jobs), mock.patch.object(subprocess, "run", check):
            self.assertEqual(0, ready_tools.static_without(Path("."), ["habits"]))
        self.assertEqual("^(ruff|rulings)$", seen["only"])

    def test_a_job_not_in_the_static_group_fails(self) -> None:
        with mock.patch.object(ready_tools, "run", return_value="ruff x\n"):
            self.assertEqual(2, ready_tools.static_without(Path("."), ["habits"]))

    def test_the_real_static_group_has_habits(self) -> None:
        jobs = ready_tools.run(
            hartlib.root.REPO_ROOT, ready_tools.PY, "factory/pipeline/manifest.py", "jobs", "check", "--group", "static"
        )
        self.assertIn(ready_tools.HABITS_JOB, {line.split()[0] for line in jobs.splitlines() if line.strip()})


class ReadyLeavesHabitsToCi(ReadyCase):
    def test_the_skip_line_names_habits_and_check_sh_skips_the_guards(self) -> None:
        said: list[str] = []
        sent: list[list[str]] = []
        self.gate = "github: nothing private"

        def remote_checks(_repo: Path, argv: Sequence[str], log: Path) -> int:
            sent.append(list(argv))
            log.write_text("ALL PASSED\n")
            return 0

        self.change()
        self.ship(
            say=said.append,
            checks=(R.Step(ready_tools.HABITS_STEP, ("false",)), R.Step("ok", ("true",))),
            trim=lambda repo, base, say: ready_tools.TrimPlan(True, False, base),
            heavy_place=lambda repo: "",
            remote_checks=remote_checks,
        )
        self.assertTrue(any(s.startswith("habits ratchet: not run on the Mac") for s in said), said)
        line = next(s for s in said if s.startswith("CI checks make ready skipped"))
        self.assertIn("habits: the test count fell against", line)
        self.assertEqual([ready_tools.win_run_argv(guards_ran=True)], sent)
        self.assertIn("CHECK_GUARDS=elsewhere ./factory/check.sh", sent[0][-1])

    def test_the_remote_gate_skips_the_guards_on_a_fall(self) -> None:
        said: list[str] = []
        self.change()
        self.ship(
            say=said.append,
            checks=(R.Step(ready_tools.HABITS_STEP, ("false",)), R.Step("ok", ("true",))),
            trim=lambda repo, base, say: ready_tools.TrimPlan(True, False, base),
        )
        self.assertEqual([ready_tools.heavy_cmd(True)], self.remote_cmds)
        self.assertTrue(any("make remote CMD=env CHECK_GUARDS=elsewhere ./factory/check.sh" in s for s in said), said)
        line = next(s for s in said if s.startswith("CI checks make ready skipped"))
        self.assertIn("habits: the test count fell against", line)

    def test_the_remote_gate_keeps_the_guards_without_a_fall(self) -> None:
        self.change()
        self.ship(trim=lambda repo, base, say: ready_tools.TrimPlan(base=base))
        self.assertEqual([(ready_tools.HEAVY_CMD,)], self.remote_cmds)

    def test_default_remote_sends_the_command_it_is_given(self) -> None:
        sent: list[list[str]] = []

        def stream(_repo: Path, argv: Sequence[str], _log: Path, _timeout: float | None) -> int:
            sent.append(list(argv))
            return 0

        with mock.patch.object(ready_tools, "stream_logged", stream):
            ready_tools.default_remote(Path("."), self.tmp / "a.log", ready_tools.heavy_cmd(True))
            ready_tools.default_remote(Path("."), self.tmp / "b.log")
        self.assertEqual([ready_tools.win_run_argv(True), ready_tools.win_run_argv()], sent)

    def test_the_mac_fallback_of_the_remote_gate_skips_the_guards(self) -> None:
        ran: list[list[str]] = []

        def mac_run(_repo: Path, argv: Sequence[str], log: Path) -> int:
            ran.append(list(argv))
            log.write_text("ALL PASSED\n")
            return 0

        def box_down(_repo: Path, log: Path, _cmd: Sequence[str]) -> int:
            log.write_text("win_run.sh: could not reach the box; run the command on the Mac.\n")
            return ready_tools.EXIT_BOX_DOWN

        self.remote = box_down  # type: ignore[method-assign]
        self.change()
        self.ship(
            mac_slot=lambda: "",
            mac_run=mac_run,
            checks=(R.Step("ok", ("true",)),),
            trim=lambda repo, base, say: ready_tools.TrimPlan(True, True, base),
        )
        self.assertEqual([list(ready_tools.heavy_cmd(True))], ran)

    def test_no_fall_keeps_the_habits_step(self) -> None:
        self.change()
        with self.assertRaisesRegex(R.ReadyError, "habits ratchet failed"):
            self.ship(
                checks=(R.Step(ready_tools.HABITS_STEP, ("false",)),),
                trim=lambda repo, base, say: ready_tools.TrimPlan(base=base),
            )


if __name__ == "__main__":
    unittest.main()
