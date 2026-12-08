"""backup_pi_pull.sh and backup_win_push.sh, run against local folders (no host is reached): dated snapshots that
share unchanged files, retention, a stopped run never counted, replaced files kept, a missing folder reported and
the last-ok stamps written only after a full run (ADR-035)."""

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

ROOT = root.REPO_ROOT
PULL = ROOT / "tools/hosts/backup_pi_pull.sh"
PUSH = ROOT / "tools/hosts/backup_win_push.sh"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.backups = self.tmp / "Backups"

    def run_script(self, script: Path, **env: str) -> subprocess.CompletedProcess:
        full = dict(os.environ, HART_BACKUP_DIR=str(self.backups), HART_ENV_FILE=str(self.tmp / "none.env"), **env)
        full.pop("_hart_env_loaded", None)
        return subprocess.run(["bash", str(script)], cwd=ROOT, env=full, capture_output=True, text=True, timeout=120)


class PiPull(Base):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.tmp / "pi"
        write(self.home / ".jmri/profile/prefs.xml", "prefs")
        write(self.home / "JMRI_UserFiles/roster/roster.xml", "roster")
        write(self.home / "speedmatch/ledger.csv", "ledger")
        for folder in ("Desktop", ".java", ".local/share/applications", "jmrihelp"):
            write(self.home / folder / "f", folder)

    def pull(self, **env: str) -> subprocess.CompletedProcess:
        return self.run_script(
            PULL, BACKUP_PI_HOST="", BACKUP_PI_SKIP_STS="1", HART_PI_USERFILES=str(self.home / "JMRI_UserFiles"), **env
        )

    def snapshots(self) -> list[Path]:
        return sorted(p for p in (self.backups / "pi").iterdir() if p.is_dir())

    def test_a_snapshot_holds_all_three_folders_and_stamps_last_ok(self) -> None:
        r = self.pull()
        self.assertEqual(r.returncode, 0, r.stderr)
        [snap] = self.snapshots()
        self.assertEqual((snap / "jmri/profile/prefs.xml").read_text(), "prefs")
        self.assertEqual((snap / "JMRI_UserFiles/roster/roster.xml").read_text(), "roster")
        self.assertEqual((snap / "speedmatch/ledger.csv").read_text(), "ledger")
        for folder, name in ((".java", "java"), (".local/share/applications", "applications"), ("Desktop", "Desktop")):
            self.assertEqual((snap / name / "f").read_text(), folder)
        self.assertTrue((self.backups / "pi/last-ok").exists())

    def test_an_unchanged_file_is_a_hard_link_to_the_last_snapshot(self) -> None:
        self.assertEqual(self.pull().returncode, 0)
        write(self.home / "speedmatch/ledger.csv", "ledger 2")
        os.utime(self.home / "speedmatch/ledger.csv", (1, 1))  # a different time as well as content
        r = self.pull()
        self.assertEqual(r.returncode, 0, r.stderr)
        first, second = self.snapshots()  # two runs in one second still make two snapshots
        self.assertEqual(
            (first / "jmri/profile/prefs.xml").stat().st_ino, (second / "jmri/profile/prefs.xml").stat().st_ino
        )
        self.assertEqual((first / "speedmatch/ledger.csv").read_text(), "ledger")
        self.assertEqual((second / "speedmatch/ledger.csv").read_text(), "ledger 2")

    def test_only_the_newest_keep_snapshots_stay(self) -> None:
        for _ in range(3):  # within one second too: each run gets its own name
            self.assertEqual(self.pull(BACKUP_PI_KEEP="2").returncode, 0)
        self.assertEqual(len(self.snapshots()), 2)

    def test_a_missing_folder_fails_leaves_no_snapshot_and_no_last_ok(self) -> None:
        shutil.rmtree(self.home / "speedmatch")
        r = self.pull()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual([p.name for p in self.snapshots() if not p.name.endswith(".part")], [])
        self.assertFalse((self.backups / "pi/last-ok").exists())
        # the stopped run's .part folder is removed by the next run and never linked to
        write(self.home / "speedmatch/ledger.csv", "ledger")
        self.assertEqual(self.pull().returncode, 0)
        self.assertEqual([p.name.endswith(".part") for p in self.snapshots()], [False])

    def test_a_failed_optional_folder_warns_but_keeps_the_snapshot(self) -> None:
        shutil.rmtree(self.home / "jmrihelp")
        r = self.pull()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARNING jmrihelp", r.stderr)
        [snap] = self.snapshots()
        self.assertEqual((snap / "jmri/profile/prefs.xml").read_text(), "prefs")
        self.assertTrue((self.backups / "pi/last-ok").exists())

    def test_a_bad_keep_is_refused(self) -> None:
        r = self.pull(BACKUP_PI_KEEP="0")
        self.assertEqual(r.returncode, 2)
        self.assertIn("BACKUP_PI_KEEP", r.stderr)


class WinPush(Base):
    def setUp(self) -> None:
        super().setUp()
        self.a = self.tmp / "mac/media"
        self.b = self.tmp / "mac/NMRA AP"  # a space in the name
        write(self.a / "photo.jpg", "one")
        write(self.b / "form.pdf", "form")
        self.target = self.tmp / "win"

    def push(self, *folders: Path, **env: str) -> subprocess.CompletedProcess:
        lines = "\n".join(f"{p.name.replace(' ', '-')}|{p}" for p in (folders or (self.a, self.b)))
        return self.run_script(
            PUSH, BACKUP_WIN_HOST="", BACKUP_WIN_DIR=str(self.target), BACKUP_WIN_FOLDERS=lines, **env
        )

    def test_folders_are_mirrored_and_last_ok_is_stamped(self) -> None:
        r = self.push()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.target / "media/photo.jpg").read_text(), "one")
        self.assertEqual((self.target / "NMRA-AP/form.pdf").read_text(), "form")
        self.assertTrue((self.backups / "win-last-ok").exists())

    def test_each_folder_s_regular_file_count_is_recorded_links_not_counted(self) -> None:
        write(self.a / "sub/second.jpg", "two")
        (self.a / "link.jpg").symlink_to(self.a / "photo.jpg")
        (self.a / "linked-dir").symlink_to(self.b)
        r = self.push()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.backups / "win-last-counts").read_text(), "media 2\nNMRA-AP 1\n")
        self.assertRegex((self.backups / "win-last-ok").read_text(), r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\n$")

    def test_a_changed_or_deleted_file_is_kept_under_replaced(self) -> None:
        self.assertEqual(self.push().returncode, 0)
        write(self.a / "photo.jpg", "two!")
        (self.b / "form.pdf").unlink()
        r = self.push()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.target / "media/photo.jpg").read_text(), "two!")
        self.assertFalse((self.target / "NMRA-AP/form.pdf").exists())
        kept = {
            p.relative_to(self.target / "replaced").parts[1:]: p.read_text()
            for p in (self.target / "replaced").rglob("*")
            if p.is_file()
        }
        self.assertEqual(kept, {("media", "photo.jpg"): "one", ("NMRA-AP", "form.pdf"): "form"})

    def test_a_missing_folder_is_reported_the_rest_copied_and_last_ok_not_stamped(self) -> None:
        r = self.push(self.tmp / "mac/gone", self.a)
        self.assertEqual(r.returncode, 1)
        self.assertIn("MISSING", r.stderr)
        self.assertTrue((self.target / "media/photo.jpg").exists())
        self.assertFalse((self.target / "gone").exists())
        self.assertFalse((self.backups / "win-last-ok").exists())
        self.assertFalse((self.backups / "win-last-counts").exists())

    def test_a_windows_name_with_a_space_is_refused(self) -> None:
        r = self.run_script(
            PUSH, BACKUP_WIN_HOST="", BACKUP_WIN_DIR=str(self.target), BACKUP_WIN_FOLDERS=f"NMRA AP|{self.b}"
        )
        self.assertEqual(r.returncode, 2)
        self.assertIn("space", r.stderr)

    def test_hard_links_stay_hard_links_on_the_far_side(self) -> None:
        (self.a / "same.jpg").hardlink_to(self.a / "photo.jpg")
        self.assertEqual(self.push(self.a).returncode, 0)
        self.assertEqual(
            (self.target / "media/photo.jpg").stat().st_ino, (self.target / "media/same.jpg").stat().st_ino
        )

    def test_a_single_file_entry_lands_in_its_own_folder(self) -> None:
        env = self.tmp / "mac/.env.local"
        write(env, "KEY=1")
        r = self.run_script(
            PUSH, BACKUP_WIN_HOST="", BACKUP_WIN_DIR=str(self.target), BACKUP_WIN_FOLDERS=f"secrets-env|{env}"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.target / "secrets-env/.env.local").read_text(), "KEY=1")
        self.assertNotIn("KEY=1", r.stdout + r.stderr)  # a secret's contents are never printed

    def test_default_list_keeps_the_host_settings(self) -> None:
        self.assertIn('"secrets-hart-env|$MAIN/tools/env/hart.env"', PUSH.read_text())

    def test_secrets_are_owner_only_and_so_are_their_replaced_copies(self) -> None:
        keys = self.tmp / "mac/pi-os"
        write(keys / "wifi.txt", "psk")
        write(keys / "tool.sh", "#!/bin/sh\n")
        (keys / "wifi.txt").chmod(0o644)
        (keys / "tool.sh").chmod(0o755)
        keys.chmod(0o755)
        (self.a / "photo.jpg").chmod(0o644)
        lines = f"secrets-pi-os|{keys}\nmedia|{self.a}"

        def push() -> None:
            r = self.run_script(PUSH, BACKUP_WIN_HOST="", BACKUP_WIN_DIR=str(self.target), BACKUP_WIN_FOLDERS=lines)
            self.assertEqual(r.returncode, 0, r.stderr)

        push()
        mode = lambda p: p.stat().st_mode & 0o777
        self.assertEqual(mode(self.target / "secrets-pi-os") & 0o077, 0)
        self.assertEqual(mode(self.target / "secrets-pi-os/wifi.txt"), 0o600)
        self.assertEqual(mode(self.target / "secrets-pi-os/tool.sh"), 0o700)  # the owner's bits are kept
        self.assertEqual(mode(self.target / "media/photo.jpg"), 0o644)  # other folders are not touched
        write(keys / "wifi.txt", "psk2")
        (keys / "wifi.txt").chmod(0o644)
        push()
        [old] = list((self.target / "replaced").rglob("wifi.txt"))
        self.assertEqual(old.read_text(), "psk")
        for p in [old, *old.parents]:
            if p == self.target / "replaced":
                break
            if "secrets-" in str(p.relative_to(self.target)):
                self.assertEqual(mode(p) & 0o077, 0, p)

    def test_a_missing_secret_warns_but_the_rest_still_counts_as_done(self) -> None:
        lines = f"secrets-net|{self.tmp / 'mac/net-gone'}\nmedia|{self.a}"
        r = self.run_script(PUSH, BACKUP_WIN_HOST="", BACKUP_WIN_DIR=str(self.target), BACKUP_WIN_FOLDERS=lines)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARNING secret source", r.stderr)
        self.assertTrue((self.backups / "win-last-ok").exists())

    def test_a_linked_secret_file_is_copied_as_the_file(self) -> None:
        real = self.tmp / "elsewhere/.env.local"
        write(real, "KEY=2")
        link = self.tmp / "mac/.env.local"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(real)
        r = self.run_script(
            PUSH, BACKUP_WIN_HOST="", BACKUP_WIN_DIR=str(self.target), BACKUP_WIN_FOLDERS=f"secrets-env|{link}"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        copy = self.target / "secrets-env/.env.local"
        self.assertFalse(copy.is_symlink())
        self.assertEqual(copy.read_text(), "KEY=2")
        self.assertEqual((self.target / "secrets-env").stat().st_mode & 0o077, 0)

    def test_a_relative_target_is_refused(self) -> None:
        r = self.run_script(PUSH, BACKUP_WIN_HOST="", BACKUP_WIN_DIR="backups/mac", BACKUP_WIN_FOLDERS=f"m|{self.a}")
        self.assertEqual(r.returncode, 2)
        self.assertIn("absolute", r.stderr)

    def test_no_windows_host_and_no_backup_host_stops_before_the_local_folder_mode(self) -> None:
        full = dict(os.environ, HART_BACKUP_DIR=str(self.backups), HART_ENV_FILE=str(self.tmp / "none.env"))
        for name in ("_hart_env_loaded", "BACKUP_WIN_HOST", "HART_WIN_SSH"):
            full.pop(name, None)
        full.update(BACKUP_WIN_DIR=str(self.target), BACKUP_WIN_FOLDERS=f"media|{self.a}")
        r = subprocess.run(["bash", str(PUSH)], cwd=ROOT, env=full, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("HART_WIN_SSH not set on this machine", r.stderr)
        self.assertFalse(self.target.exists())
        self.assertFalse((self.backups / "win-last-ok").exists())


AGENTS = ROOT / "tools/hosts/backup_launchagents.sh"


@unittest.skipUnless(
    sys.platform == "darwin", "LaunchAgents, plutil and BSD date are macOS only; the jobs run on the Mac"
)
class LaunchAgents(Base):
    def test_both_plists_are_valid_and_run_the_main_checkouts_scripts(self) -> None:
        r = self.run_script(AGENTS)  # no command: usage
        self.assertEqual(r.returncode, 2)
        out = subprocess.run(
            ["bash", str(AGENTS), "plist"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
        plists = ["<?xml" + part for part in out.split("<?xml")[1:]]
        self.assertEqual(len(plists), 2)
        for text in plists:
            path = self.tmp / "p.plist"
            path.write_text(text)
            subprocess.run(["plutil", "-lint", "-s", str(path)], check=True)
            self.assertIn("/opt/homebrew/bin", text)
        self.assertIn("backup_pi_pull.sh", plists[0])
        self.assertIn("<key>Weekday</key><integer>0</integer>", plists[1])

    def status(self) -> str:
        r = subprocess.run(
            ["bash", str(AGENTS), "status"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            env=dict(os.environ, HART_BACKUP_DIR=str(self.backups)),
        )
        return r.stdout

    def test_status_says_overdue_unreadable_or_fine_and_reports_both_jobs(self) -> None:
        write(self.backups / "pi/last-ok", "")  # an interrupted write
        write(self.backups / "win-last-ok", "2026-01-01 00:00:00")
        out = self.status()
        self.assertIn("com.hart.backup-pi", out)
        self.assertIn("unreadable", out)
        self.assertIn("OVERDUE", out)  # the Windows job, still reported after the Pi one failed to parse
        write(
            self.backups / "pi/last-ok",
            subprocess.run(["date", "+%Y-%m-%d %H:%M:%S"], capture_output=True, text=True).stdout.strip(),
        )
        pi_line = next(l for l in self.status().splitlines() if "backup-pi" in l)
        self.assertNotIn("OVERDUE", pi_line)
        self.assertNotIn("unreadable", pi_line)


if __name__ == "__main__":
    unittest.main()
