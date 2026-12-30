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
import run_tests  # noqa: E402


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
