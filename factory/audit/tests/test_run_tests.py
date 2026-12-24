from __future__ import annotations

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

hartlib.root.use("factory/agent", "factory/pipeline")
import capacity  # noqa: E402
import run_tests  # noqa: E402
import timing_rows  # noqa: E402
import unit_timings  # noqa: E402

PATHS = ["tools/hosts/tests", "factory/audit/tests/test_capacity.py"]


def mac(load1: float) -> capacity.Snapshot:
    return capacity.Snapshot(cores=8, load1=load1, load5=load1, claude=0, max_agents=8, heavy_slots=1, heavy_busy=0)


def box(state: str = "up", busy: int = 0) -> capacity.Remote:
    return capacity.Remote(state, 2, busy, 8, "box")  # type: ignore[arg-type]


class Route(unittest.TestCase):
    def setUp(self) -> None:
        self.remote: list[list[str]] = []
        self.local: list[list[str]] = []
        self.lines: list[str] = []
        self.box_asked = 0

    def route(self, load1: float, remote: capacity.Remote, pushed: str = "", local: bool = False) -> int:
        def probe_box() -> capacity.Remote:
            self.box_asked += 1
            return remote

        def run(argv: list[str]) -> int:
            self.remote.append(argv)
            return 4

        def on_mac(cmd: list[str]) -> int:
            self.local.append(cmd)
            return 0

        probes = capacity.HeavyProbes(lambda: mac(load1), probe_box, lambda: pushed)
        return run_tests.route(PATHS, local, self.lines.append, probes, run=run, on_mac=on_mac)

    def test_mac_room_runs_the_tests_on_the_mac(self) -> None:
        self.assertEqual(self.route(0.5, box()), 0)
        self.assertEqual(self.local, [run_tests.slot_command(PATHS)])
        self.assertEqual(self.remote, [])

    def test_no_mac_room_and_a_free_windows_slot_runs_them_on_the_box(self) -> None:
        self.assertEqual(self.route(9.5, box()), 4)
        self.assertEqual(self.remote, [capacity.make_remote_argv(run_tests.slot_command(PATHS))])
        self.assertEqual(self.remote[0][-1], "python3 factory/agent/run_tests.py --here " + " ".join(PATHS))
        self.assertEqual(self.local, [])

    def test_no_mac_room_and_no_windows_slot_waits_on_the_mac(self) -> None:
        for remote in (box(busy=2), box("unreachable"), box("operating"), box("unset")):
            self.local.clear()
            self.assertEqual(self.route(9.5, remote), 0)
            self.assertEqual(self.local, [run_tests.slot_command(PATHS)])
        self.assertEqual(self.remote, [])

    def test_uncommitted_work_runs_on_the_mac(self) -> None:
        self.assertEqual(self.route(9.5, box(), pushed="uncommitted or untracked changes here would not be sent"), 0)
        self.assertEqual((len(self.local), self.remote), (1, []))
        self.assertIn("running on the Mac", self.lines[-1])

    def test_a_load_under_the_cores_keeps_them_on_the_mac(self) -> None:
        self.assertEqual(self.route(7.0, box()), 0)
        self.assertEqual((len(self.local), self.remote), (1, []))

    def test_local_never_asks_the_box(self) -> None:
        self.assertEqual(self.route(9.5, box(), local=True), 0)
        self.assertEqual((len(self.local), self.remote, self.box_asked), (1, [], 0))


class Paths(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "t/tests").mkdir(parents=True)
        (self.root / "t/tests/test_a.py").write_text("")
        (self.root / "t/notes.md").write_text("")
        self.log = self.root / "timings.tsv"  # why: run_here records each path's seconds; never the shared log
        self.unit_log = self.root / "unit.tsv"  # why: the child's per-test recorder inherits this; never the real log
        self.outer_log = unit_timings.store()  # why: the log this run would write, resolved before the override
        env = mock.patch.dict(
            os.environ, {timing_rows.LOG_ENV: str(self.log), unit_timings.LOG_ENV: str(self.unit_log)}
        )
        env.start()
        self.addCleanup(env.stop)

    def test_paths_are_made_relative_to_the_repo_root(self) -> None:
        got = run_tests.repo_paths(["tests", str(self.root / "t/tests/test_a.py")], self.root, self.root / "t")
        self.assertEqual(got, ["t/tests", "t/tests/test_a.py"])

    def test_a_path_outside_the_repo_or_not_a_test_is_refused(self) -> None:
        for bad in ("/", "t/notes.md", "t/missing"):
            with self.assertRaises(run_tests.PathError):
                run_tests.repo_paths([bad], self.root, self.root)

    def test_a_folder_runs_every_test_and_a_file_is_discovered_in_its_folder(self) -> None:
        head = ["py", "-c", unit_timings.UNIT_CODE, "unit"]
        self.assertEqual(run_tests.unittest_argv("t/tests", "py", self.root), [*head, "t/tests", "test_*.py"])
        self.assertEqual(
            run_tests.unittest_argv("t/tests/test_a.py", "py", self.root, past=41.6),
            [*head, "t/tests", "test_a.py", "42"],
        )

    def test_a_run_prints_tenths_and_records_its_seconds_for_the_next_eta(self) -> None:
        (self.root / "t/tests/test_a.py").write_text(
            "import unittest\n\n\nclass A(unittest.TestCase):\n"
            + "".join(f"    def test_{k}(self):\n        pass\n" for k in range(4))
        )
        done = subprocess.run(
            run_tests.unittest_argv("t/tests", sys.executable, self.root), cwd=self.root, capture_output=True, text=True
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        progress = [line for line in done.stderr.splitlines() if line.startswith(timing_rows.PREFIX)]
        self.assertEqual(progress[0], "progress: make test t/tests 0 of 4 tests (0%); ETA unknown (no past runs)")
        self.assertEqual(progress[-1], "progress: make test t/tests 4 of 4 tests (100%); ETA unknown (no past runs)")
        self.assertIn("Ran 4 tests", done.stderr)
        quiet = lambda argv: subprocess.run(argv, cwd=self.root, capture_output=True).returncode  # noqa: E731
        self.assertEqual(run_tests.run_here(["t/tests"], quiet, self.root), 0)
        self.assertFalse(self.log.exists())  # why: a tree outside this checkout records no seconds

    def test_fixture_runs_write_per_test_rows_to_the_test_log_not_the_outer_one(self) -> None:
        probe = "test_leak_probe_9f3c1d"  # why: a name no other run writes, so another process cannot make this fail
        (self.root / "t/tests/test_a.py").write_text(
            f"import unittest\n\n\nclass A(unittest.TestCase):\n    def {probe}(self):\n        pass\n"
        )
        self.assertEqual(run_tests.run_here(["t/tests"], root=self.root), 0)
        self.assertTrue(self.unit_log.exists(), "the child's recorder wrote nothing to the test's own log")
        self.assertIn(probe, self.unit_log.read_text())
        if self.outer_log is not None and self.outer_log.exists():
            self.assertNotIn(probe, self.outer_log.read_text())  # why: the inherited log must not gain fixture rows

    def test_a_run_here_records_its_seconds_for_the_next_eta(self) -> None:
        self.assertEqual(run_tests.run_here(["factory/audit/tests/test_run_tests.py"], lambda argv: 0), 0)
        self.assertIn("factory-audit-tests-test-run-tests-py", timing_rows.past("unit", self.log))

    def test_every_suite_row_of_one_run_carries_the_same_run_id_and_the_suite_count(self) -> None:
        suites = ["factory/audit/tests/test_run_tests.py", "factory/audit/tests/test_timing_rows.py"]
        self.assertEqual(run_tests.run_here(suites, lambda argv: 0), 0)
        rows = [line.split("\t") for line in self.log.read_text().splitlines()]
        words = [timing_rows.detail_words(cols) for cols in rows]
        self.assertEqual([w["suites"] for w in words], ["2", "2"])
        self.assertEqual(len({w["unit-run"] for w in words}), 1)

    def test_a_file_that_imports_a_sibling_helper_passes(self) -> None:
        (self.root / "t/tests/helper_b.py").write_text("VALUE = 2\n")
        (self.root / "t/tests/test_b.py").write_text(
            "import unittest\nfrom helper_b import VALUE\n\n\n"
            "class B(unittest.TestCase):\n    def test_value(self):\n        self.assertEqual(VALUE, 2)\n"
        )
        self.assertEqual(run_tests.run_here(["t/tests/test_b.py"], root=self.root), 0)

    def test_run_here_runs_every_path_and_fails_when_one_fails(self) -> None:
        seen: list[list[str]] = []

        def run(argv: list[str]) -> int:
            seen.append(argv)
            return 1 if argv[-1] == "test_a.py" else 0

        self.assertEqual(run_tests.run_here(["t/tests"], run, self.root), 0)
        self.assertEqual(run_tests.run_here(["t/tests", "t/tests/test_a.py"], run, self.root), 1)
        self.assertEqual(len(seen), 3)

    def test_a_bad_path_exits_with_usage(self) -> None:
        self.assertEqual(run_tests.main(["--here", "/"]), capacity.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
