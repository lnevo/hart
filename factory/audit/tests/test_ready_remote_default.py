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


class Placement(unittest.TestCase):
    # why: D1220-2b96 A; at any load and with a free Windows slot, the checks and tests run here, one step at a time
    def test_an_overloaded_mac_with_a_free_windows_slot_still_runs_them_here(self) -> None:
        def no_box(*_args: object, **_kw: object) -> capacity.Remote:
            raise AssertionError("the Windows box was asked")

        local: list[list[str]] = []
        with (
            mock.patch.object(capacity, "remote_snapshot", no_box),
            mock.patch.object(capacity, "run_heavy_or_remote", no_box),
        ):
            ready_github.run_checks(
                Path("."),
                ready_tools.Tools(say=lambda _l: None),
                STEPS,
                set(),
                lambda s: local.append([x.name for x in s]),
            )
        self.assertEqual(local, [["make static"], ["data tests"]])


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

    def test_regenerated_outputs_are_committed_before_the_checks(self) -> None:
        self.change()
        check = R.Step("tree", ("sh", "-c", f"git status --porcelain > {self.tmp / 'status.txt'}"))
        self.ship(checks=(check,))
        seen = (self.tmp / "status.txt").read_text().splitlines()
        self.assertEqual(seen, [], "the checks saw uncommitted files")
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
