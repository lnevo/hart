"""gitignored_data_status.py: wiki/decisions/ADR-035-backups.md."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

root.use("tools/hosts")
import gitignored_data_status as status  # noqa: E402

DAY = 86400
T0 = 1_780_000_000


def touch(path: Path, when: float, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, (when, when))


class ReportTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.main, self.backups, self.sts = self.tmp / "main", self.tmp / "backups", self.tmp / "sts"

    def lines(self) -> list[str]:
        return status.report(status.data_sets(self.main, self.backups, self.sts))

    def section(self, name: str) -> list[str]:
        lines = self.lines()
        start = next(i for i, line in enumerate(lines) if line.startswith(f"{name}:"))
        end = next((i for i in range(start + 1, len(lines)) if not lines[i].startswith("  ")), len(lines))
        return lines[start:end]

    def test_no_stamp_is_no_backup(self) -> None:
        touch(self.main / "ops/car-cards/card.pdf", T0)
        self.assertEqual(self.section("car-cards")[1:], ["  Windows weekly push: none", "  NO BACKUP"])

    def test_a_stamp_after_the_newest_file_is_clean_and_one_before_flags_it(self) -> None:
        touch(self.main / "media/a.png", T0)
        self.backups.mkdir()
        (self.backups / "win-last-ok").write_text("2030-01-01 00:00:00\n", encoding="utf-8")
        self.assertEqual(self.section("media")[1:], ["  Windows weekly push: 2030-01-01 00:00"])
        (self.backups / "win-last-ok").write_text("2000-01-01 00:00:00\n", encoding="utf-8")
        self.assertEqual(
            self.section("media")[1:],
            ["  Windows weekly push: 2000-01-01 00:00", "  CHANGED SINCE the newest backup (2000-01-01 00:00)"],
        )

    def test_a_fresh_pi_dump_does_not_hide_an_old_windows_push(self) -> None:
        self.backups.mkdir()
        (self.backups / "win-last-ok").write_text("2000-01-01 00:00:00\n", encoding="utf-8")
        touch(self.sts / "pi/db/sts_db3_20260101-000000.sql.gz", T0)
        touch(self.sts / "pi/backups/web.sql", T0)
        self.assertEqual(self.section("sts-pi (live STS)")[-1], "  CHANGED SINCE the newest backup (2000-01-01 00:00)")

    def test_a_file_count_other_than_at_the_push_is_flagged(self) -> None:
        touch(self.main / "media/a.png", T0)
        touch(self.main / "media/b.png", T0)
        (self.main / "media/link.png").symlink_to(self.main / "media/a.png")
        self.backups.mkdir()
        (self.backups / "win-last-ok").write_text("2030-01-01 00:00:00\n", encoding="utf-8")
        (self.backups / "win-last-counts").write_text("media 2\ncar-cards 3\n", encoding="utf-8")
        self.assertEqual(self.section("media")[1:], ["  Windows weekly push: 2030-01-01 00:00"])
        (self.main / "media/b.png").unlink()
        self.assertEqual(
            self.section("media")[1:],
            ["  Windows weekly push: 2030-01-01 00:00", "  CHANGED SINCE the Windows weekly push: 2 files then, 1 now"],
        )

    def test_the_mac_database_newer_than_its_backups_is_flagged(self) -> None:
        touch(self.sts / "backups/sts.sql", T0)
        touch(self.sts / "database/ibdata1", T0 + DAY)
        lines = self.section("sts-mac database")
        self.assertTrue(lines[-1].startswith("  CHANGED SINCE"), lines)


class CommandTest(unittest.TestCase):
    def test_runs_read_only_and_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "HART_BACKUP_DIR": tmp, "STS_DATA_ROOT": tmp}
            done = subprocess.run(
                [sys.executable, str(root.REPO_ROOT / "tools/hosts/gitignored_data_status.py")],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("sts-mac database: MISSING", done.stdout)
            self.assertEqual(os.listdir(tmp), [])


if __name__ == "__main__":
    unittest.main()
