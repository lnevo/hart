"""The Operations files install as one set or not at all: docs/hosts/DEPLOY.md."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

SCRIPT = root.REPO_ROOT / "cats/scripts/install_ops_files.sh"
FILES = (
    "Operations.xml",
    "OperationsCarRoster.xml",
    "OperationsEngineRoster.xml",
    "OperationsLocationRoster.xml",
    "OperationsRouteRoster.xml",
    "OperationsTrainRoster.xml",
)


class InstallOpsFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src, self.dest = self.tmp / "src", self.tmp / "dest"
        self.src.mkdir()
        self.dest.mkdir()
        for name in FILES:
            (self.src / name).write_text(f"new {name}")
            (self.dest / name).write_text(f"old {name}")

    def run_install(self, bin_dir: Path | None = None) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ, HART_OVERWRITE_OPS="1")
        if bin_dir is not None:
            env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
        return subprocess.run(
            ["bash", str(SCRIPT), str(self.src), str(self.dest), "--guard"],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def installed(self) -> dict[str, str]:
        return {n: (self.dest / n).read_text() for n in FILES if (self.dest / n).exists()}

    def test_a_package_missing_one_file_changes_nothing(self) -> None:
        (self.src / "OperationsTrainRoster.xml").unlink()
        done = self.run_install()
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertEqual({n: f"old {n}" for n in FILES}, self.installed())
        self.assertFalse((self.dest / "backups").exists(), "nothing was saved or written")

    def test_a_failed_copy_restores_the_whole_old_set(self) -> None:
        (self.dest / "OperationsRouteRoster.xml").unlink()
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        cp = bin_dir / "cp"
        cp.write_text(
            "#!/bin/bash\n"
            '[[ "$*" != */backups/* && "${@: -1}" == */dest/OperationsTrainRoster.xml ]] && exit 1\n'
            'exec /bin/cp "$@"\n',
            encoding="utf-8",
        )
        cp.chmod(0o755)
        done = self.run_install(bin_dir)
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("restored", done.stderr)
        want = {n: f"old {n}" for n in FILES if n != "OperationsRouteRoster.xml"}
        self.assertEqual(want, self.installed())

    def test_a_file_missing_from_package_and_destination_is_not_stamped_current(self) -> None:
        (self.src / "OperationsTrainRoster.xml").unlink()
        (self.dest / "OperationsTrainRoster.xml").unlink()
        for name in FILES[:-1]:
            (self.dest / name).write_text(f"new {name}")
        done = self.run_install()
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn("the package lacks", done.stderr)
        self.assertFalse((self.dest / ".deployed.sha256").exists())

    def test_two_installs_in_the_same_second_keep_separate_backups(self) -> None:
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        date = bin_dir / "date"
        date.write_text("#!/bin/sh\necho 20261218_000000\n", encoding="utf-8")
        date.chmod(0o755)
        (self.dest / "OperationsTrainRoster.xml").unlink()
        self.assertEqual(0, self.run_install(bin_dir).returncode)
        for name in FILES:
            (self.src / name).write_text(f"newer {name}")
        self.assertEqual(0, self.run_install(bin_dir).returncode)
        backups = sorted((self.dest / "backups").iterdir())
        self.assertEqual(2, len(backups), backups)
        self.assertEqual(1, sum((b / "OperationsTrainRoster.xml.absent").exists() for b in backups))

    def test_a_good_install_saves_all_six_first(self) -> None:
        done = self.run_install()
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual({n: f"new {n}" for n in FILES}, self.installed())
        (backup,) = (self.dest / "backups").iterdir()
        self.assertEqual({n: f"old {n}" for n in FILES}, {n: (backup / n).read_text() for n in FILES})


if __name__ == "__main__":
    unittest.main()
