"""crew_call_backup.sh against local folders, php stubbed (archive/history/wiki/projects/session-host.md, lane SH-L4)."""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

SCRIPT = root.REPO_ROOT / "tools/hosts/web/crew_call_backup.sh"
PHP_STUB = '#!/bin/sh\ncp "$3" "$4"\n'


class CrewCallBackup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.data, self.out, bin_dir = self.tmp / "data", self.tmp / "backups", self.tmp / "bin"
        self.data.mkdir()
        bin_dir.mkdir()
        (bin_dir / "php").write_text(PHP_STUB)
        (bin_dir / "php").chmod(0o755)
        self.path = f"{bin_dir}:{os.environ['PATH']}"

    def run_on(self, day: str) -> None:
        env = {**os.environ, "PATH": self.path, "CREWCALL_TODAY": day}
        subprocess.run(["bash", str(SCRIPT), str(self.data), str(self.out)], check=True, env=env)

    def names(self, sub: str) -> list[str]:
        return sorted(p.name for p in (self.out / sub).iterdir())

    def test_no_database_yet_makes_no_backup(self):
        self.run_on("2026-12-06")
        self.assertFalse(self.out.exists())

    def test_a_daily_holds_the_database_and_the_password_file(self):
        (self.data / "crewcall.sqlite").write_text("db")
        (self.data / "config.php").write_text("hash")
        self.run_on("2026-12-07")
        with tarfile.open(self.out / "daily/2026-12-07.tar.gz") as t:
            self.assertEqual(sorted(t.getnames()), ["config.php", "crewcall.sqlite"])
        self.assertEqual(self.names("weekly"), [])
        self.assertEqual(oct((self.out / "daily/2026-12-07.tar.gz").stat().st_mode & 0o777), "0o600")

    def test_keeps_seven_dailies_and_four_sunday_weeklies(self):
        (self.data / "crewcall.sqlite").write_text("db")
        # why: a full history laid down by hand, so only the last week, one Sunday in it, runs the script
        dailies = ["11-29", "11-30", "12-01", "12-02", "12-03", "12-04", "12-05"]
        weeklies = ["11-08", "11-15", "11-22", "11-29"]
        for sub, days in (("daily", dailies), ("weekly", weeklies)):
            (self.out / sub).mkdir(parents=True)
            for day in days:
                (self.out / sub / f"2026-{day}.tar.gz").write_bytes(b"")
        for d in range(6, 13):
            self.run_on(f"2026-12-{d:02d}")
        self.assertEqual(self.names("daily"), [f"2026-12-{d:02d}.tar.gz" for d in range(6, 13)])
        self.assertEqual(
            self.names("weekly"), [f"{d}.tar.gz" for d in ("2026-11-15", "2026-11-22", "2026-11-29", "2026-12-06")]
        )


if __name__ == "__main__":
    unittest.main()
