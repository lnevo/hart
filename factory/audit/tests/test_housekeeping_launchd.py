from __future__ import annotations

import contextlib
import io
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from test_housekeeping import HK, new_repo  # noqa: E402


class Recorder:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")


class Launchd(unittest.TestCase):
    def test_plist_runs_make_housekeeping_hourly_in_the_main_checkout(self) -> None:
        data = plistlib.loads(HK.plist(Path("/repo"), "/opt/bin:/usr/bin", Path("/home/u/.cache/hart/housekeeping")))
        self.assertEqual(data["Label"], HK.LABEL)
        self.assertEqual(data["ProgramArguments"], ["/usr/bin/make", "-C", "/repo", "housekeeping"])
        self.assertEqual(data["WorkingDirectory"], "/repo")
        self.assertEqual(data["StartInterval"], 3600)
        self.assertEqual(data["EnvironmentVariables"], {"PATH": "/opt/bin:/usr/bin"})
        self.assertEqual(data["StandardOutPath"], "/home/u/.cache/hart/housekeeping/housekeeping.log")
        self.assertEqual(data["StandardErrorPath"], data["StandardOutPath"])

    def test_install_and_uninstall_write_and_remove_the_file(self) -> None:
        run = Recorder()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(os.path.realpath(tmp))
            repo = new_repo(base)
            agents, logs = base / "LaunchAgents", base / "logs"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(HK.install(repo, run, agents, logs), 0)
            target = agents / f"{HK.LABEL}.plist"
            self.assertEqual(plistlib.loads(target.read_bytes())["ProgramArguments"][2], str(repo))
            self.assertTrue(logs.is_dir())
            domain = f"gui/{os.getuid()}"
            self.assertEqual(
                run.calls,
                [["launchctl", "bootout", f"{domain}/{HK.LABEL}"], ["launchctl", "bootstrap", domain, str(target)]],
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(HK.uninstall(repo, run, agents), 0)
            self.assertFalse(target.exists())
            self.assertEqual(run.calls[-1], ["launchctl", "bootout", f"{domain}/{HK.LABEL}"])

    def test_install_refuses_when_git_cannot_name_the_main_checkout(self) -> None:
        run = Recorder()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(os.path.realpath(tmp))
            agents, err = base / "LaunchAgents", io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(HK.install(base / "not-a-repo", run, agents, base / "logs"), 1)
            self.assertFalse((agents / f"{HK.LABEL}.plist").exists())
        self.assertEqual(run.calls, [], "the loaded job stays as it was")
        self.assertIn("housekeeping install refused: cannot find the main checkout", err.getvalue())


if __name__ == "__main__":
    unittest.main()
