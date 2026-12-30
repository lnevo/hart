from __future__ import annotations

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

    def route(self, load1: float, remote: capacity.Remote, pushed: str = "") -> int:
        def run(argv: list[str]) -> int:
            self.remote.append(argv)
            return 4

        def on_mac(cmd: list[str]) -> int:
            self.local.append(cmd)
            return 0

        probes = capacity.HeavyProbes(lambda: mac(load1), lambda: remote, lambda: pushed)
        return run_tests.route(PATHS, False, self.lines.append, probes, run=run, on_mac=on_mac)

    def test_uncommitted_work_runs_on_the_mac(self) -> None:
        self.assertEqual(self.route(9.5, box(), pushed="uncommitted or untracked changes here would not be sent"), 0)
        self.assertEqual((len(self.local), self.remote), (1, []))
        self.assertIn("running on the Mac", self.lines[-1])


class Paths(unittest.TestCase):
    def test_run_here_runs_every_path_and_fails_when_one_fails(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))  # a tree outside this checkout records no seconds
        (root / "t/tests").mkdir(parents=True)
        (root / "t/tests/test_a.py").write_text("")
        seen: list[list[str]] = []

        def run(argv: list[str]) -> int:
            seen.append(argv)
            return 1 if argv[-1] == "test_a.py" else 0

        self.assertEqual(run_tests.run_here(["t/tests"], run, root), 0)
        self.assertEqual(run_tests.run_here(["t/tests", "t/tests/test_a.py"], run, root), 1)
        self.assertEqual(len(seen), 3)

    @unittest.skipUnless(sys.platform == "darwin", "only macOS has the launcher")
    def test_the_real_git_comes_right_before_the_macos_launcher(self) -> None:
        folder = subprocess.run(["xcrun", "-f", "git"], capture_output=True, text=True).stdout.strip()[: -len("/git")]
        self.assertEqual(run_tests.real_git_first("/a:/usr/bin:/bin"), f"/a:{folder}:/usr/bin:/bin")
        with mock.patch.object(run_tests.subprocess, "run", side_effect=OSError):
            self.assertEqual(run_tests.real_git_first("/a:/usr/bin:/bin"), "/a:/usr/bin:/bin")


if __name__ == "__main__":
    unittest.main()
