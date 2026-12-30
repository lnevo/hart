"""win_run.sh: the run's exit code and log, and a status line that never runs the command it shows."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_win_run import ROOT, WIN_RUN, block_of, stand_in


class WinRunLog(unittest.TestCase):
    # why: the log block, the Mac's half, run alone with a stand-in remote_script and a stand-in ssh

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.block = self.tmp / "log.sh"
        self.block.write_text(
            'set -euo pipefail\nremote_script() { echo "the script"; }\n'
            f'{block_of(WIN_RUN.read_text(), "log")}\nset +e\n"$@"\n'  # set +e: as win_run.sh calls run_logged
        )
        self.ssh = self.tmp / "fake-ssh"

    def fake_ssh(self, body: str) -> None:
        stand_in(self.ssh, f"#!/bin/bash\n{body}\n")

    def bash(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["/bin/bash", str(self.block), *args], capture_output=True, text=True, timeout=30)

    def run_logged(self, log: Path) -> subprocess.CompletedProcess:
        return self.bash("run_logged", str(log), "header line", str(self.ssh))

    def test_the_whole_stream_and_stderr_go_to_the_log_and_the_exit_code_stays(self) -> None:
        self.fake_ssh(
            'read -r got; echo "ran: $got"; echo "--- unit-a (3s)"; echo "--- unit-b FAILED (4s)"\n'
            'echo "oops" >&2; exit 1'
        )
        log = self.tmp / "one.log"
        done = self.run_logged(log)
        self.assertEqual(done.returncode, 1, done.stderr)
        text = log.read_text()
        for line in ("header line", "ran: the script", "--- unit-b FAILED (4s)", "oops", "win_run.sh: exit 1"):
            self.assertIn(line, text)
        self.assertIn("--- unit-b FAILED (4s)", done.stdout)  # why: still shown as it runs

    def test_unreachable_keeps_255(self) -> None:
        self.fake_ssh("cat >/dev/null; exit 255")
        self.assertEqual(self.run_logged(self.tmp / "gone.log").returncode, 255)

    def test_end_log_of_a_failed_run_with_no_failed_job_names_the_exit_code(self) -> None:
        log = self.tmp / "z.log"
        log.write_text("win_run.sh: setup on Windows failed\n")
        self.assertEqual(
            self.bash("end_log", str(log), "3").stdout.splitlines(), [f"log: {log} (failed: exit 3, no job named)"]
        )


class WinRunStatusLine(unittest.TestCase):
    def status_line(self, script: str) -> str:
        return next(ln for ln in script.splitlines() if ln.startswith('echo "win_run.sh: ') and "jobs):" in ln)

    def test_a_newline_command_with_substitution_is_not_expanded_by_the_echo(self) -> None:
        # why: %q writes a newline as $'..\n..' and leaves $( bare there, so the double-quoted echo would run it
        for verbose in ("0", "1"):
            env = dict(os.environ, HART_WIN_SSH="nobody@example.invalid", WIN_RUN_VERBOSE=verbose)
            script = subprocess.run(
                ["bash", str(WIN_RUN), "--print-script", "--", "bash", "-c", "echo hi\necho $(touch /x) `id`"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            ).stdout
            line = self.status_line(script)
            self.assertNotIn("$(touch", line)
            self.assertNotIn("`id`", line)
            self.assertIn("touch /x", script.split(line, 1)[1])
