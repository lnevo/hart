from __future__ import annotations

import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status")
import work_load  # noqa: E402


class Runner:
    def __init__(self, ssh_out: str | None = "1.5 8 2\n", env_out: str = "user@box 2222\n") -> None:
        self.calls: list[list[str]] = []
        self.ssh_out, self.env_out = ssh_out, env_out

    def __call__(self, cmd: list[str], **kw: Any) -> SimpleNamespace:
        self.calls.append(cmd)
        if cmd[0] == "ps":
            return SimpleNamespace(stdout="claude\nzsh\nclaude\n")
        if cmd[0] == "bash":
            self.cwd = kw["cwd"]
            return SimpleNamespace(stdout=self.env_out)
        if self.ssh_out is None:
            raise subprocess.TimeoutExpired(cmd, 30)
        return SimpleNamespace(stdout=self.ssh_out)


class Cores(unittest.TestCase):
    def test_mac_cores_follow_hart_cores_like_make_capacity(self) -> None:
        with unittest.mock.patch.dict("os.environ", {"HART_CORES": "6"}):
            self.assertEqual(work_load.sample(Path("/repo"), Runner(), minute=3)["mac_cpus"], 6)
        with (
            unittest.mock.patch.dict("os.environ", {"HART_CORES": ""}),
            unittest.mock.patch("os.cpu_count", return_value=8),
        ):
            self.assertEqual(work_load.sample(Path("/repo"), Runner(), minute=3)["mac_cpus"], 8)


class Sample(unittest.TestCase):
    def test_off_the_five_minute_mark_only_the_mac_is_read(self) -> None:
        run = Runner()
        got = work_load.sample(Path("/repo"), run, minute=3)
        self.assertEqual(got["sessions"], 2)
        self.assertNotIn("win_load1", got)
        self.assertEqual([c[0] for c in run.calls], ["ps"])

    def test_on_the_five_minute_mark_the_windows_box_is_read_from_the_repo(self) -> None:
        run = Runner()
        got = work_load.sample(Path("/repo"), run, minute=10)
        self.assertEqual((got["win_load1"], got["win_cpus"], got["win_remote_runs"]), (1.5, 8, 2))
        self.assertEqual(run.cwd, "/repo")

    def test_no_ssh_settings_or_a_failed_ssh_gives_no_windows_figures(self) -> None:
        self.assertEqual(work_load.win_load(Runner(env_out=""), Path("/repo")), {})
        self.assertEqual(work_load.win_load(Runner(ssh_out=None), Path("/repo")), {})
        self.assertEqual(work_load.win_load(Runner(ssh_out="x"), Path("/repo")), {})


if __name__ == "__main__":
    unittest.main()
