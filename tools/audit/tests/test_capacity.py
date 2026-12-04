from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agent"))
import capacity  # noqa: E402

SCRIPT = Path(capacity.__file__)


def snap(cores: int = 8, load1: float = 0.0, claude: int = 0, max_agents: int | None = None, slots: int = 1,
         busy: int = 0) -> capacity.Snapshot:
    return capacity.Snapshot(cores=cores, load1=load1, load5=load1, claude=claude,
                             max_agents=cores if max_agents is None else max_agents, heavy_slots=slots,
                             heavy_busy=busy)


class Slots(unittest.TestCase):
    def test_an_idle_mac_takes_twice_as_many_read_only_agents_as_editing_ones(self) -> None:
        self.assertEqual((snap(load1=2.0).free_light, snap(load1=2.0).free_edit), (8, 6))

    def test_more_cores_raise_every_limit_with_no_rule_edit(self) -> None:
        small, big = snap(cores=8, load1=4.0), snap(cores=16, load1=4.0)
        self.assertGreater(big.free_edit, small.free_edit)
        self.assertGreater(big.free_heavy + 1, small.free_heavy)

    def test_the_agent_ceiling_caps_slots_even_with_idle_cores(self) -> None:
        self.assertEqual(snap(cores=32, claude=8, max_agents=8).free_light, 0)

    def test_a_load_over_the_core_count_leaves_no_slot(self) -> None:
        busy = snap(load1=9.5)
        self.assertEqual((busy.free_light, busy.free_edit, busy.free_heavy), (0, 0, 0))

    def test_a_heavy_job_needs_half_the_cores_and_a_free_lock(self) -> None:
        self.assertEqual(snap(load1=3.0).free_heavy, 1)
        self.assertEqual(snap(load1=5.0).free_heavy, 0)
        self.assertEqual(snap(load1=0.0, busy=1).free_heavy, 0)

    def test_a_hold_names_its_reason(self) -> None:
        self.assertIn("heavy slot(s) taken", snap(busy=1).can("heavy")[1])
        self.assertIn("ceiling", snap(claude=8).can("light")[1])
        self.assertIn("load leaves", snap(load1=8.0).can("edit")[1])
        self.assertTrue(snap().can("edit")[0])


class Counting(unittest.TestCase):
    def test_the_caller_and_its_ancestors_are_not_counted(self) -> None:
        ps = "100 1 claude\n200 100 python3\n500 100 claude\n600 1 /usr/local/bin/claude\n"
        self.assertEqual(capacity.count_claude(ps, 200), 2)


class HeavyLocks(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"HART_HEAVY_DIR": str(self.dir), "HART_HEAVY_SLOTS": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_a_held_slot_shows_busy_to_another_process(self) -> None:
        with capacity.heavy_slot(self.dir, 1, say=lambda _: None):
            probe = subprocess.run([sys.executable, str(SCRIPT), "--can", "heavy"], capture_output=True, text=True,
                                   env=os.environ | {"HART_CORES": "64"})
        self.assertEqual(probe.returncode, capacity.EXIT_HOLD, probe.stdout)
        self.assertIn("heavy slot(s) taken", probe.stdout)
        self.assertEqual(capacity.heavy_busy(self.dir, 1), 0)

    def test_run_heavy_returns_the_command_exit_code_and_frees_the_slot(self) -> None:
        free = lambda: snap(cores=64)  # noqa: E731
        code = capacity.run_heavy([sys.executable, "-c", "raise SystemExit(3)"], say=lambda _: None, snap=free)
        self.assertEqual(code, 3)
        self.assertEqual(capacity.heavy_busy(self.dir, 1), 0)

    def test_the_child_keeps_the_slot_if_the_wrapper_dies(self) -> None:
        probe = "import fcntl,sys; f=open(sys.argv[1],'a+'); fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB)"
        code = capacity.run_heavy([sys.executable, "-c", probe, str(self.dir / "slot-0.lock")], say=lambda _: None,
                                  snap=lambda: snap(cores=64))
        self.assertNotEqual(code, 0)

    def test_run_heavy_runs_anyway_after_the_load_wait(self) -> None:
        lines: list[str] = []
        with mock.patch.dict(os.environ, {"HART_HEAVY_MAX_LOAD_WAIT": "30"}):
            code = capacity.run_heavy([sys.executable, "-c", "pass"], say=lines.append, sleep=lambda _: None,
                                      snap=lambda: snap(load1=8.0))
        self.assertEqual(code, 0)
        self.assertTrue(any("running anyway" in line for line in lines), lines)


class Cli(unittest.TestCase):
    def test_the_one_line_report_and_json(self) -> None:
        with mock.patch.object(capacity, "snapshot", return_value=snap(load1=2.0)):
            out = io.StringIO()
            self.assertEqual(capacity.main([], out), 0)
            self.assertIn("6 editing free", out.getvalue())
            out = io.StringIO()
            capacity.main(["--json"], out)
            self.assertIn('"free_edit": 6', out.getvalue())

    def test_can_exits_one_on_hold(self) -> None:
        with mock.patch.object(capacity, "snapshot", return_value=snap(load1=8.0)):
            self.assertEqual(capacity.main(["--can", "edit"], io.StringIO()), capacity.EXIT_HOLD)

    def test_heavy_without_a_command_is_a_usage_error(self) -> None:
        self.assertEqual(capacity.main(["heavy", "--"]), capacity.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
