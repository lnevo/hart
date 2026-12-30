"""The cleanup of the PanelPro wrappers' shared run lifecycle (tools/hosts/panelpro_session.sh): a run that succeeds,
one that times out, a signal to the wrapper, and the restore after a SIGKILL or a JMRI that cannot be stopped, run against
a fake StartJMRI.

The sandbox (a temporary checkout, HOME and PATH with no MQTT client) and the test base class come from
test_panelpro_wrappers.py, whose docstring says what the sandbox keeps away from the live profile.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import unittest

# its folder is on sys.path under discover
from test_panelpro_wrappers import SCRIPTS, Sandbox, WrapperCase, _default_signals


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


def _wait_for(check, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.1)
    return check()


def _group_commands(pgid: int) -> str:
    """The command lines of the processes in process group PGID, one per line."""
    out = subprocess.run(["ps", "-A", "-o", "pgid=,command="], capture_output=True, text=True, check=True).stdout
    return "\n".join(
        line.split(None, 1)[1]
        for line in out.splitlines()
        if len(line.split(None, 1)) == 2 and line.split(None, 1)[0] == str(pgid)
    )


def _wrapper_shells(box: Sandbox, wrapper: str, pgid: int) -> int:
    """How many processes in group PGID run WRAPPER's command line: its shell, and its wait helper (a fork)."""
    return _group_commands(pgid).splitlines().count(" ".join(box.cmd(wrapper)))


def _kill_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass


class Cleanup(WrapperCase):
    def test_success_waits_for_jmri_to_quit_then_restores(self) -> None:
        env = self.box.env(FAKE_MODE="marker", FAKE_MARKER_FROM="HART_PANELPRO_SMOKE_MARKER")
        done = self.box.run("run_panelpro_smoke_test.sh", env)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("PanelPro smoke: ok", done.stdout)
        self.assertNotIn("Stopping", done.stderr)
        self.assert_restored()

    def test_timeout_stops_java_even_when_it_ignores_term(self) -> None:
        env = self.box.env(
            FAKE_MODE="hang", FAKE_IGNORE_TERM="1", HART_PANELPRO_TIMEOUT="2", HART_PANELPRO_KILL_WAIT="1"
        )
        started = time.monotonic()
        done = self.box.run("run_panelpro_smoke_test.sh", env)
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("did not produce a marker", done.stderr)
        self.assertIn("PanelPro ignored TERM; killing", done.stderr)
        self.assertFalse(_alive(self.box.java_pid()))
        self.assertLess(time.monotonic() - started, 30)
        self.assert_restored()

    def signal_run(
        self, box: Sandbox, wrapper: str, sig: signal.Signals, ready=None, **extra: str
    ) -> tuple[int, str, bool]:
        """Start WRAPPER with a hanging java, send SIG to the wrapper's pid alone once java runs and READY(pgid)
        holds (by default: the wait helper runs beside the wrapper's shell, so the shell has only builtins left
        before its `wait`, no foreground step), and return (exit code, stderr, whether java still ran when the wrapper had exited).
        The run is its own process group, so nothing it started outlives the test; a run that does not exit is
        a failure that shows its output."""
        env = box.env(**{"FAKE_MODE": "hang", "HART_PANELPRO_TIMEOUT": "60", **extra})
        proc = subprocess.Popen(
            box.cmd(wrapper),
            env=env,
            cwd=box.tmp,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            preexec_fn=_default_signals,
            start_new_session=True,
        )
        try:
            java = box.java_pid()
            self.assertIn(b'enabled="no"', box.profile.read_bytes())  # patched while running
            ready = ready or (lambda pgid: _wrapper_shells(box, wrapper, pgid) >= 2)
            self.assertTrue(_wait_for(lambda: ready(proc.pid), 20), "the run never got ready for the signal")
            proc.send_signal(sig)
            try:
                _out, err = proc.communicate(timeout=30)
                java_left = _alive(java)  # before the group kill below can hide a java left running
            except subprocess.TimeoutExpired:
                _kill_group(proc.pid)
                _out, err = proc.communicate()
                self.fail(f"{wrapper} still ran 30 s after {sig.name}; its stderr:\n{err}")
        finally:
            _kill_group(proc.pid)  # also a java or helper a failed run left
            if proc.returncode is None:
                proc.communicate()
        return proc.returncode, err, java_left

    def test_sigterm_sigint_and_sighup_stop_java_and_restore(self) -> None:
        # Each signal on its own sandbox: a run that fails cannot leave a backup that fails the next.
        for sig, code in ((signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)):
            with self.subTest(signal=sig.name):
                box = self.new_box()
                rc, err, java_left = self.signal_run(box, "run_sml_discover.sh", sig)
                self.assertEqual(code, rc, err)
                self.assertIn("Stopping the PanelPro this run started", err)
                self.assertFalse(java_left, err)
                self.assert_restored(box.profile, box.original)

    def test_after_sigkill_the_next_run_refuses_and_restore_recovers(self) -> None:
        env = self.box.env(FAKE_MODE="hang", HART_PANELPRO_TIMEOUT="60")
        proc = subprocess.Popen(
            self.box.cmd("run_sml_discover.sh"),
            env=env,
            cwd=self.box.tmp,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            preexec_fn=_default_signals,
        )
        java = self.box.java_pid()
        proc.kill()
        proc.wait(timeout=10)
        os.kill(java, signal.SIGKILL)  # the owner quits the PanelPro it left
        bak = self.box.profile.with_name("profile.xml.hart-run.bak")
        self.assertEqual(self.box.original, bak.read_bytes())
        self.assertNotEqual(self.box.original, self.box.profile.read_bytes())

        (self.box.state / "launch_arg").unlink()
        again = self.box.run("run_panelpro_smoke_test.sh", self.box.env())
        self.assertEqual(1, again.returncode)
        self.assertIn(f"restore --profile {self.box.profile}", again.stderr)
        self.assertFalse((self.box.state / "launch_arg").exists())

        restore = [
            sys.executable,
            str(self.box.root / "tools/hosts/panelpro_profile.py"),
            "restore",
            "--profile",
            str(self.box.profile),
        ]
        busy = subprocess.run(restore, capture_output=True, text=True, env={**env, "HART_GUARD_JMRI_RUNNING": "1"})
        self.assertNotEqual(0, busy.returncode)
        self.assertIn("running", busy.stderr)
        fixed = subprocess.run(restore, capture_output=True, text=True, env=env)
        self.assertEqual(0, fixed.returncode, fixed.stderr)
        self.assert_restored()
        self.assertFalse(self.box.profile.with_name("profile.xml.hart-run.sha256").exists())

    def test_cleanup_keeps_the_backup_when_the_started_jmri_cannot_be_stopped(self) -> None:
        script = self.box.tmp / "stuck.sh"
        script.write_text(
            f"""set -euo pipefail
ROOT={self.box.root}
source "$ROOT/tools/hosts/panelpro_session.sh"
pp_profile
pp_begin "$ROOT/{SCRIPTS}/panelpro_smoke_test.py"
pp_stop_jmri() {{ echo "Could not stop pids 99999" >&2; return 1; }}
exit 1
""",
            encoding="utf-8",
        )
        done = subprocess.run(
            ["/bin/bash", str(script)],
            env=self.box.env(),
            capture_output=True,
            text=True,
            preexec_fn=_default_signals,
            timeout=60,
        )
        self.assertEqual(1, done.returncode)
        self.assertIn("PROFILE NOT RESTORED: quit that PanelPro, then run: python3", done.stderr)
        self.assertIn(f"restore --profile {self.box.profile}", done.stderr)
        self.assertTrue(self.box.profile.with_name("profile.xml.hart-run.bak").exists())
        self.assertNotEqual(self.box.original, self.box.profile.read_bytes())


if __name__ == "__main__":
    unittest.main()
