"""factory/repo/orient.py: the "waiting to ingest" lines never read a failed check as nothing waiting, and the
session-start hook's short form.

gh, the hosts and the operating flag are replaced, so nothing here touches the network or the real worktrees.
"""

from __future__ import annotations

import importlib.util
import os
import re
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

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


hartlib.root.use("factory/audit/tests", "factory/repo")
from host_case import fake_worktrees  # noqa: E402
import orient_deploy as OD  # noqa: E402

OR = load(ROOT / "factory/repo/orient.py", "hart_orient_test")
HOOK = load(ROOT / ".claude/hooks/worktree_sweep.py", "hart_sweep_hook_for_orient_test")


class IngestTest(unittest.TestCase):
    """make orient's "waiting to ingest" lines, from stubbed checks; nothing here runs a check or reaches a host."""

    OK = (0, "", "")
    DOWN = (255, "", "ssh: connect to host pi.example.invalid port 22: Operation timed out\n")

    def lines(self, pi=OK, mac=(0, "nothing\n", "")):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"STS_PI_COPY": tmp}):
            sts = OD.last_sts_pull(OR.ROOT_MAIN)
            return dict(line.split(": ", 1) for line in OD.ingest_lines(pi, mac, sts))

    def test_an_unreachable_pi_is_one_line_per_source(self):
        got = self.lines(pi=self.DOWN)
        down = "Pi unreachable, not checked (ssh: connect to host pi.example.invalid port 22: Operation timed out)"
        self.assertEqual(got["JMRI tables, Pi"], f"{down} (make tables-pull-pi)")
        self.assertEqual(got["Operations Pro, Pi"], f"{down} (make ops-pull)")
        self.assertEqual(got["DecoderPro roster, Pi"], f"{down} (make roster-pull)")
        self.assertEqual(got["JMRI tables, Mac"], "nothing waiting (make tables-pull)")  # the Mac is still read

    def test_not_checked(self):
        hung = (None, "", "timed out after 40 s")
        got = self.lines(pi=hung, mac=(1, "", "Could not check it; nothing pulled.\n"))
        self.assertEqual(got["JMRI tables, Pi"], "Pi check timed out after 40 s, not checked (make tables-pull-pi)")
        self.assertEqual(
            got["JMRI tables, Mac"], "cannot check (exit 1: Could not check it; nothing pulled.) (make tables-pull)"
        )
        self.assertEqual(got["DecoderPro roster, Pi"], "Pi check timed out after 40 s, not checked (make roster-pull)")
        self.assertIn(
            "cannot read the check's answer 'tables junk'",
            self.lines(pi=(0, "tables junk\n", ""))["Operations Pro, Pi"],
        )
        self.assertTrue(self.lines()["STS, Pi"].startswith("not checked: "))

    def test_the_checks_are_the_reused_read_only_ones(self):
        calls = []

        def fake(cmd, timeout):
            calls.append((cmd, timeout))
            return 0, "nothing\n", ""

        with mock.patch.object(OR, "run", side_effect=fake):
            OR.pi_unpulled(), OR.mac_tables()
        self.assertEqual([c[0][1:] for c in calls], [[], ["--status"]])
        self.assertEqual(
            [Path(c[0][0]).relative_to(OR.ROOT).as_posix() for c in calls],
            ["tools/hosts/deploy/pi_unpulled.sh", "jmri/scripts/pull_tables.sh"],
        )
        self.assertTrue(all(t == OR.NET_TIMEOUT for _, t in calls))
        self.assertTrue(all(os.access(c[0][0], os.X_OK) for c in calls), calls)  # run directly, so executable


class HookTest(unittest.TestCase):
    def proc(self, code: str) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_lines_failure_and_timeout(self):
        import time

        got = HOOK.orient_lines(self.proc("print('Leads: none named')"), time.monotonic())
        self.assertEqual(got[1:], ["Leads: none named"])
        got = HOOK.orient_lines(
            self.proc("import sys; print('orient: git broke', file=sys.stderr); sys.exit(2)"), time.monotonic()
        )
        self.assertEqual(got, ["Orient failed: orient: git broke; run make orient"])
        got = HOOK.orient_lines(self.proc("int('x')"), time.monotonic())
        self.assertEqual(
            got, ["Orient failed: ValueError: invalid literal for int() with base 10: 'x'; run make orient"]
        )
        with mock.patch.object(HOOK, "ORIENT_TIMEOUT", 0.5):
            got = HOOK.orient_lines(self.proc("import time; time.sleep(30)"), time.monotonic())
        self.assertEqual(got, ["Orient took over 0.5 s and was stopped; run make orient"])
        self.assertEqual(
            HOOK.orient_lines("Orient did not start (x); run make orient", 0.0),
            ["Orient did not start (x); run make orient"],
        )

    def test_old_checkout_and_start_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(HOOK.start_orient(tmp, tmp))
        with mock.patch.object(HOOK.subprocess, "Popen", side_effect=OSError("no python")):
            line, _ = HOOK.start_orient(str(ROOT), str(ROOT))
        self.assertEqual(line, "Orient did not start (no python); run make orient")

    def test_the_real_short_form_runs_fast_and_without_network_or_the_hosts_worktrees(self):
        import time

        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            agent = os.path.join(os.path.realpath(tmp), "agent-x")
            os.mkdir(agent)
            trees = [(str(ROOT), head, None), (agent, head, "agent/claude/x", True, "claude agent agent-x (pid 4242)")]
            with (
                fake_worktrees(OR, trees),
                mock.patch.object(OR.subprocess, "run", wraps=subprocess.run) as run,
            ):
                start = time.monotonic()
                lines = OR.report(short=True, here=str(ROOT))
                took = time.monotonic() - start
        self.assertTrue(any(re.fullmatch(r"Worktrees in progress: \d+; make orient", l) for l in lines), lines)
        self.assertLess(took, HOOK.ORIENT_TIMEOUT)
        programs = {call.args[0][0] for call in run.call_args_list}
        self.assertLessEqual(programs, {"git"})
        self.assertFalse(any("fetch" in call.args[0] for call in run.call_args_list))


if __name__ == "__main__":
    unittest.main()
