from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import capacity  # noqa: E402
import ready_github  # noqa: E402
import ready_tools  # noqa: E402
from ready_text import ReadyError  # noqa: E402

STEPS = (
    ready_tools.Step("make static", ("make", "static")),
    ready_tools.Step("data tests", (sys.executable, "factory/ci/data_tests.py", "--git")),
)


def mac(load1: float) -> capacity.Snapshot:
    return capacity.Snapshot(
        cores=8, load1=load1, load5=load1, claude=0, max_agents=8, heavy_slots=1, heavy_busy=0, busy_load=None
    )


def box(state: str, busy: int = 0) -> capacity.Remote:
    return capacity.Remote(state, 2, busy, 8, "box")  # type: ignore[arg-type]


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.said: list[str] = []
        self.local_runs: list[list[str]] = []
        self.remote_runs: list[list[str]] = []
        self.remote_out = ready_github.CHECKS_PASSED
        self.remote_code = 0

    def remote(self, _repo: Path, argv: Sequence[str], log: Path) -> int:
        self.remote_runs.append(list(argv))
        log.write_text(self.remote_out + "\n", encoding="utf-8")
        return self.remote_code

    def run_checks(self, load1: float, remote: capacity.Remote, sendable: str = "") -> None:
        probes = capacity.HeavyProbes(mac=lambda: mac(load1), box=lambda: remote, sendable=lambda: sendable)
        tools = ready_tools.Tools(log_dir=self.tmp, probes=probes, remote_checks=self.remote, say=self.said.append)
        ready_github.run_checks(
            self.tmp, tools, STEPS, set(), lambda steps: self.local_runs.append([s.name for s in steps])
        )


class Placement(Case):
    def test_busy_mac_with_a_free_slot_goes_to_windows(self) -> None:
        self.run_checks(11.0, box("up"))
        self.assertEqual(self.local_runs, [])
        self.assertEqual(len(self.remote_runs), 1)
        argv = self.remote_runs[0]
        self.assertTrue(argv[0].endswith("tools/hosts/win_run.sh"), argv)
        self.assertIn("python3 factory/ci/data_tests.py --git", argv[-1])
        self.assertNotIn(sys.executable, argv[-1])
        self.assertTrue(any("running on Windows" in line for line in self.said), self.said)

    def test_busy_mac_with_windows_unreachable_runs_here_with_one_line(self) -> None:
        self.run_checks(11.0, box("unreachable"))
        self.assertEqual(self.local_runs, [["make static", "data tests"]])
        self.assertEqual(self.remote_runs, [])
        lines = [line for line in self.said if "running on the Mac" in line]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn("did not answer", lines[0])

    def test_busy_mac_with_windows_down_at_ssh_runs_here_with_one_line(self) -> None:
        self.remote_code = capacity.EXIT_BOX_DOWN
        self.remote_out = "win_run.sh: setup on Windows failed; run the command on the Mac."
        self.run_checks(11.0, box("up"))
        self.assertEqual(len(self.remote_runs), 1)
        self.assertEqual(self.local_runs, [["make static", "data tests"]])
        self.assertEqual(len([line for line in self.said if "running on the Mac" in line]), 1, self.said)

    def test_idle_mac_stays_here_without_asking_windows(self) -> None:
        def no_box() -> capacity.Remote:
            raise AssertionError("the Windows probe ran while the Mac was idle")

        probes = capacity.HeavyProbes(mac=lambda: mac(1.0), box=no_box, sendable=lambda: "")
        tools = ready_tools.Tools(log_dir=self.tmp, probes=probes, remote_checks=self.remote, say=self.said.append)
        ready_github.run_checks(self.tmp, tools, STEPS, set(), lambda s: self.local_runs.append([x.name for x in s]))
        self.assertEqual(self.local_runs, [["make static", "data tests"]])
        self.assertEqual((self.remote_runs, self.said), ([], []))

    def test_busy_mac_with_no_free_slot_stays_here(self) -> None:
        self.run_checks(11.0, box("up", busy=2))
        self.assertEqual(self.local_runs, [["make static", "data tests"]])
        self.assertEqual(self.remote_runs, [])
        self.assertTrue(any("no Windows slot is free" in line for line in self.said), self.said)

    def test_uncommitted_files_are_never_sent(self) -> None:
        self.run_checks(11.0, box("up"), sendable="uncommitted or untracked changes here would not be sent")
        self.assertEqual(self.remote_runs, [])
        self.assertEqual(self.local_runs, [["make static", "data tests"]])
        self.assertTrue(any("not sent to Windows" in line for line in self.said), self.said)

    def test_no_probes_runs_here(self) -> None:
        tools = ready_tools.Tools(log_dir=self.tmp, remote_checks=self.remote)
        ready_github.run_checks(self.tmp, tools, STEPS, set(), lambda s: self.local_runs.append([x.name for x in s]))
        self.assertEqual(self.local_runs, [["make static", "data tests"]])

    def test_a_step_with_outputs_keeps_the_run_here(self) -> None:
        steps = (*STEPS, ready_tools.Step("regen", ("python3", "x.py"), ("out.txt",)))
        probes = capacity.HeavyProbes(mac=lambda: mac(11.0), box=lambda: box("up"), sendable=lambda: "")
        tools = ready_tools.Tools(log_dir=self.tmp, probes=probes, remote_checks=self.remote)
        ready_github.run_checks(self.tmp, tools, steps, set(), lambda s: self.local_runs.append([x.name for x in s]))
        self.assertEqual(self.remote_runs, [])
        self.assertEqual(len(self.local_runs), 1)


class RemoteResult(Case):
    def test_a_failed_step_on_windows_stops_the_run_naming_it(self) -> None:
        self.remote_code = 1
        self.remote_out = "--- make static\n--- make static FAILED"
        with self.assertRaises(ReadyError) as caught:
            self.run_checks(11.0, box("up"))
        self.assertIn("failed: make static", str(caught.exception))
        self.assertEqual(self.local_runs, [])

    def test_exit_zero_without_the_pass_line_fails_closed(self) -> None:
        self.remote_out = "--- make static"
        with self.assertRaises(ReadyError):
            self.run_checks(11.0, box("up"))


class Script(unittest.TestCase):
    def test_each_step_named_and_stops_at_the_first_failure(self) -> None:
        script = ready_github.remote_script(STEPS)
        self.assertNotIn("$", script)  # why: make remote's CMD would expand it
        done = subprocess.run(
            ["bash", "-c", ready_github.remote_script((ready_tools.Step("no", ("false",)), STEPS[0]))],
            capture_output=True,
            text=True,
        )
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout.splitlines(), ["--- no", "--- no FAILED"])

    def test_portable_maps_this_interpreter_to_python3(self) -> None:
        self.assertEqual(ready_github.portable([sys.executable, "a.py"]), ["python3", "a.py"])
        self.assertEqual(ready_github.portable(["make", "static"]), ["make", "static"])


class Sendable(unittest.TestCase):
    def test_an_untracked_file_in_the_worktree_is_not_sendable(self) -> None:
        repo = Path(tempfile.mkdtemp())
        for args in (
            ["init", "-q"],
            ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"],
        ):
            subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
        self.assertEqual(ready_github.check_probes(repo).sendable(), "")
        (repo / "new.txt").write_text("x", encoding="utf-8")
        self.assertIn("uncommitted", ready_github.check_probes(repo).sendable())


hartlib.root.use("factory/audit/tests")
from ready_case import R, ReadyCase  # noqa: E402


class Order(ReadyCase):
    def test_a_failed_ux_page_check_stops_before_the_data_tests(self) -> None:
        self.change()
        marker = self.tmp / "data-tests-ran"
        data = R.Step("data tests", ("touch", str(marker)))
        refuse = R.Step("ux changed pages", ("false",))
        with self.assertRaisesRegex(ReadyError, "ux changed pages failed"):
            self.ship(ux_changed=refuse, data_tests=(data,))
        self.assertFalse(marker.exists())

    def test_regenerated_outputs_are_committed_so_the_checks_can_go_to_windows(self) -> None:
        self.change()
        sent: list[str] = []
        probes = capacity.HeavyProbes(
            mac=lambda: mac(11.0), box=lambda: box("up"), sendable=ready_github.check_probes(self.wt).sendable
        )

        def remote(_repo: Path, argv: Sequence[str], log: Path) -> int:
            sent.append(argv[-1])
            log.write_text(ready_github.CHECKS_PASSED + "\n", encoding="utf-8")
            return 0

        self.ship(probes=probes, remote_checks=remote)
        self.assertEqual(len(sent), 1, "the checks stayed on the Mac")
        self.assertIn("gen.txt", R.git(self.wt, "show", "--name-only", "HEAD"))


class RemoteRunner(unittest.TestCase):
    def test_output_goes_to_the_log_and_the_terminal(self) -> None:
        log = Path(tempfile.mkdtemp()) / "checks.log"
        code = ready_tools.default_remote_checks(Path("."), ["sh", "-c", "echo one; exit 5"], log)
        self.assertEqual(code, 5)
        self.assertEqual(log.read_text(encoding="utf-8"), "one\n")

    def test_a_hung_run_is_stopped_after_the_timeout(self) -> None:
        log = Path(tempfile.mkdtemp()) / "checks.log"
        code = ready_tools.default_remote_checks(Path("."), ["sh", "-c", "sleep 30 & wait"], log, timeout=0.5)
        self.assertEqual(code, ready_tools.TIMED_OUT)
        self.assertIn("ran past 0.5 s", log.read_text(encoding="utf-8"))

    def test_the_timeout_stop_runs_win_run_sh_s_exit_trap_and_frees_the_slot(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        lock = tmp / "remote.lock"
        text = (hartlib.root.REPO_ROOT / "tools/hosts/win_run.sh").read_text()
        block = text[text.index("# --- mac lock") : text.index("# --- end mac lock")]
        script = tmp / "run.sh"
        script.write_text(
            f"set -euo pipefail\nslots=1\nWIN_RUN_LOCK={lock}\n{block}\n"
            "trap release_lock EXIT\ntrap 'exit 143' TERM\ntake_lock some/branch\necho \"TAKEN $lock_dir\"\n"
            "sleep 30 | cat\n"
        )
        code = ready_tools.stream_logged(tmp, ["/bin/bash", str(script)], tmp / "run.log", 1.5)
        self.assertEqual(code, ready_tools.TIMED_OUT)
        self.assertIn(f"TAKEN {lock}.1", (tmp / "run.log").read_text(encoding="utf-8"))
        self.assertFalse(Path(f"{lock}.1").exists(), "the EXIT trap did not release the slot")


class RemoteTimeout(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Path(tempfile.mkdtemp())
        for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.invalid"]):
            subprocess.run(["git", *args], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=self.repo, check=True)
        self.commit("README.md")
        subprocess.run(["git", "branch", "base"], cwd=self.repo, check=True)

    def commit(self, name: str) -> None:
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")
        subprocess.run(["git", "add", name], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", name], cwd=self.repo, check=True)

    def test_a_change_outside_the_plugin_cache_inputs_gets_the_warm_limit(self) -> None:
        self.commit("factory/agent/x.py")
        self.assertEqual(ready_tools.remote_timeout(self.repo, "base"), ready_tools.REMOTE_CHECKS_TIMEOUT)

    def test_a_schematic_preferences_change_gets_the_cold_limit(self) -> None:
        self.commit("jmri/layouts/hart/data/schematic/preferences.json")
        self.assertEqual(ready_tools.remote_timeout(self.repo, "base"), ready_tools.COLD_TIMEOUT)

    def test_an_unread_diff_gets_the_cold_limit(self) -> None:
        self.assertEqual(ready_tools.remote_timeout(self.repo, "no-such-base"), ready_tools.COLD_TIMEOUT)

    def test_default_remote_checks_passes_the_chosen_limit_on(self) -> None:
        self.commit("jmri/layouts/hart/data/schematic/plan_overrides.json")
        seen: list[float | None] = []

        def stream(_repo: Path, _argv: Sequence[str], _log: Path, timeout: float | None) -> int:
            seen.append(timeout)
            return 0

        real = ready_tools.remote_timeout
        with (
            mock.patch.object(ready_tools, "stream_logged", stream),
            mock.patch.object(ready_tools, "remote_timeout", lambda repo: real(repo, "base")),
        ):
            ready_tools.default_remote_checks(self.repo, ["true"], self.repo / "log")
        self.assertEqual(seen, [ready_tools.COLD_TIMEOUT])

    def test_default_remote_checks_on_a_warm_cache_keeps_the_usual_limit_and_says_nothing(self) -> None:
        seen: list[float | None] = []

        def stream(_repo: Path, _argv: Sequence[str], _log: Path, timeout: float | None) -> int:
            seen.append(timeout)
            return 0

        out = io.StringIO()
        with (
            mock.patch.object(ready_tools, "stream_logged", stream),
            mock.patch.object(ready_tools, "remote_timeout", lambda repo: ready_tools.REMOTE_CHECKS_TIMEOUT),
            contextlib.redirect_stdout(out),
        ):
            ready_tools.default_remote_checks(self.repo, ["true"], self.repo / "log")
        self.assertEqual(seen, [ready_tools.REMOTE_CHECKS_TIMEOUT])
        self.assertNotIn("rebuild the plugin cache cold", out.getvalue())


if __name__ == "__main__":
    unittest.main()
