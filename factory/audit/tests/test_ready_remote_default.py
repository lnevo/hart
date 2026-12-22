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
import ready_tools  # noqa: E402

COLD = "jmri/layouts/hart/data/schematic/preferences.json"


class RemoteRunner(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_output_goes_to_the_log_with_the_commands_exit(self) -> None:
        log = self.tmp / "checks.log"
        code = ready_tools.stream_logged(Path("."), ["sh", "-c", "echo one; exit 5"], log, 60)
        self.assertEqual((5, "one\n"), (code, log.read_text(encoding="utf-8")))

    def test_the_timeout_stop_runs_win_run_sh_s_exit_trap_and_frees_the_slot(self) -> None:
        lock = self.tmp / "remote.lock"
        text = (hartlib.root.REPO_ROOT / "tools/hosts/win_run.sh").read_text()
        block = text[text.index("# --- mac lock") : text.index("# --- end mac lock")]
        script = self.tmp / "run.sh"
        script.write_text(
            f"set -euo pipefail\nslots=1\nWIN_RUN_LOCK={lock}\n{block}\n"
            "trap release_lock EXIT\ntrap 'exit 143' TERM\ntake_lock some/branch\necho \"TAKEN $lock_dir\"\n"
            "sleep 30 | cat\n"
        )
        code = ready_tools.stream_logged(self.tmp, ["/bin/bash", str(script)], self.tmp / "run.log", 1.5)
        self.assertEqual(code, ready_tools.TIMED_OUT)
        self.assertIn(f"TAKEN {lock}.1", (self.tmp / "run.log").read_text(encoding="utf-8"))
        self.assertFalse(Path(f"{lock}.1").exists(), "the EXIT trap did not release the slot")


class RemoteTimeout(unittest.TestCase):
    def limit(self, code: int, changed: str) -> float | None:
        seen: list[float | None] = []

        def stream(_repo: Path, _argv: Sequence[str], _log: Path, timeout: float | None) -> int:
            seen.append(timeout)
            return 0

        diff = subprocess.CompletedProcess([], code, changed, "")
        with (
            mock.patch.object(ready_tools.subprocess, "run", return_value=diff),
            mock.patch.object(ready_tools, "cold_paths", return_value={COLD}),
            mock.patch.object(ready_tools, "stream_logged", stream),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            ready_tools.default_remote_checks(Path("."), ["true"], Path("log"))
        return seen[0]

    def test_a_plugin_cache_input_or_an_unread_diff_gets_the_cold_limit(self) -> None:
        self.assertEqual(ready_tools.REMOTE_CHECKS_TIMEOUT, self.limit(0, "factory/agent/x.py\n"))
        self.assertEqual(ready_tools.COLD_TIMEOUT, self.limit(0, f"factory/agent/x.py\n{COLD}\n"))
        self.assertEqual(ready_tools.COLD_TIMEOUT, self.limit(128, ""))

    def test_the_schematic_preferences_are_a_plugin_cache_input(self) -> None:
        self.assertIn(COLD, ready_tools.cold_paths())


if __name__ == "__main__":
    unittest.main()
