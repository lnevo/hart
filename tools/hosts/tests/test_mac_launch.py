# why: a real mac_launch.sh run reaches the live broker; temp folders only, fakes lead PATH (pgrep reads state files)

from __future__ import annotations

import hashlib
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
LIVE_ID = "My_JMRI_Railroad.3ef75bfd"
TABLES = "jmri/layouts/hart/output/tables.xml"
COPIED = (
    "tools/hosts/mac_launch.sh",
    "tools/hosts/profile_tables_guard.sh",
    "tools/hosts/panelpro_session.sh",
    "tools/hosts/panelpro_profile.py",
    "tools/hosts/operating.sh",
    "tools/hosts/pi/jmri_profile_match.sh",
    "tools/env/repo_python.sh",
)
PROFILE_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<auxiliary-configuration xmlns="http://www.netbeans.org/ns/auxiliary-configuration/1">
    <connections xmlns="http://jmri.org/xml/schema/auxiliary-configuration/connections-2-9-6.xsd">
        <connection xmlns="" address="broker.invalid" class="jmri.jmrix.mqtt.configurexml.MqttConnectionConfigXml" disabled="no" port="1883" userName="MQTT"/>
        <connection xmlns="" address="old.invalid" class="jmri.jmrix.mqtt.configurexml.MqttConnectionConfigXml" disabled="yes" port="1883" userName="MQTT2"/>
    </connections>
</auxiliary-configuration>
"""
FAKE_PGREP = """\
#!/bin/bash
pattern="${@: -1}"
if [[ "$pattern" == *PanelPro* && "$pattern" == *Crandic* ]]; then
  [[ -f "$FAKE_STATE/panelpro" || -f "$FAKE_STATE/cats" || -f "$FAKE_STATE/decoderpro" ]] && exit 0
elif [[ "$pattern" == *DecoderPro* ]]; then
  [[ -f "$FAKE_STATE/decoderpro" ]] && exit 0
elif [[ "$pattern" == *Crandic* ]]; then
  [[ -f "$FAKE_STATE/cats" ]] && exit 0
fi
exit 1
"""
FAKE_OSASCRIPT = """\
#!/bin/bash
echo "$*" >>"$FAKE_STATE/osascript.log"
[[ -n "${FAKE_DIALOG:-}" ]] || rm -f "$FAKE_STATE/panelpro"
"""
FAKE_OPEN = '#!/bin/bash\necho "$*" >>"$FAKE_STATE/open.log"\n'
SHIP_MAC = '#!/bin/bash\necho ran >>"$FAKE_STATE/ship_mac.log"\n'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Sandbox:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.state = tmp / "state"
        self.state.mkdir()
        self.home = tmp / "home"
        self.bin = tmp / "bin"
        self.bin.mkdir()
        for name, text in (("pgrep", FAKE_PGREP), ("osascript", FAKE_OSASCRIPT), ("open", FAKE_OPEN)):
            (self.bin / name).write_text(text, encoding="utf-8")
            (self.bin / name).chmod(0o755)
        (self.bin / "python3").symlink_to(sys.executable)
        jmri = tmp / "jmri/PanelPro.app/Contents/MacOS"
        jmri.mkdir(parents=True)
        (jmri / "StartJMRI").write_text("#!/bin/bash\nexit 3\n", encoding="utf-8")
        (jmri / "StartJMRI").chmod(0o755)
        self.origin = tmp / "origin.git"
        self.main = tmp / "checkout"
        self._make_repos()
        folder = self.home / "Library/Preferences/JMRI/My_JMRI_Railroad.jmri/profile"
        folder.mkdir(parents=True)
        (folder / "profile.properties").write_text(
            f"profile.name=My_JMRI_Railroad\nprofile.id={LIVE_ID}\n"
            "jmri-implementation.user-files=home\\:JMRI_UserFiles/\n",
            encoding="utf-8",
        )
        (folder / "profile.xml").write_text(PROFILE_XML, encoding="utf-8")
        self.user_files = self.home / "JMRI_UserFiles"
        self.user_files.mkdir()
        shutil.copy(self.main / TABLES, self.user_files / "tables.xml")
        (self.user_files / ".tables_deployed.sha256").write_text(sha(self.main / TABLES) + "\n", encoding="utf-8")

    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=cwd, env=self.git_env(), check=True, capture_output=True, text=True
        ).stdout.strip()

    @staticmethod
    def git_env() -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="t",
            GIT_AUTHOR_EMAIL="t@example.invalid",
            GIT_COMMITTER_NAME="t",
            GIT_COMMITTER_EMAIL="t@example.invalid",
        )
        return env

    def _make_repos(self) -> None:
        seed = self.tmp / "seed"
        for rel in COPIED:
            (seed / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, seed / rel)
        ship = seed / "tools/hosts/deploy/ship_mac.sh"
        ship.parent.mkdir(parents=True)
        ship.write_text(SHIP_MAC, encoding="utf-8")
        (seed / TABLES).parent.mkdir(parents=True)
        (seed / TABLES).write_text("<layout-config>old</layout-config>\n", encoding="utf-8")
        (seed / ".gitignore").write_text("tools/hartlib/\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], env=self.git_env(), check=True)
        self.git(seed, "add", "-A")
        self.git(seed, "commit", "-qm", "seed")
        self.git(self.tmp, "clone", "-q", "--bare", str(seed), str(self.origin))
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.main))
        shutil.copytree(
            ROOT / "tools/hartlib/src", self.main / "tools/hartlib/src", ignore=shutil.ignore_patterns("__pycache__")
        )
        other = self.tmp / "other"
        self.git(self.tmp, "clone", "-q", str(self.origin), str(other))
        (other / TABLES).write_text("<layout-config>new</layout-config>\n", encoding="utf-8")
        self.git(other, "commit", "-qam", "new tables")
        self.git(other, "push", "-q", "origin", "main")
        self.new_head = self.git(other, "rev-parse", "HEAD")

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in self.git_env().items() if not k.startswith(("JMRI_", "HART_", "FAKE_", "DRY"))}
        env.update(
            HOME=str(self.home),
            PATH=f"{self.bin}:/usr/bin:/bin",
            JMRI_HOME=str(self.tmp / "jmri"),
            FAKE_STATE=str(self.state),
            HART_OPERATING_FLAG=str(self.tmp / "flag"),
            HART_MAC_LAUNCH_QUIT_WAIT="4",
            HART_PANELPRO_POLL="0.1",
            HART_PULLED_DIR=str(self.tmp / "pulled"),
            PY="python3",
        )
        env.update(extra)
        return env

    def run(self, cwd: Path | None = None, **extra: str) -> subprocess.CompletedProcess[str]:
        where = cwd or self.main
        return subprocess.run(
            ["/bin/bash", str(where / "tools/hosts/mac_launch.sh")],
            cwd=where,
            env=self.env(**extra),
            capture_output=True,
            text=True,
            timeout=60,
        )

    def opened(self) -> bool:
        return (self.state / "open.log").exists()

    def installed(self) -> str:
        return (self.user_files / "tables.xml").read_text(encoding="utf-8")


class MacLaunchTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.box = Sandbox(Path(os.path.realpath(tmp.name)))

    def assert_untouched(self, done: subprocess.CompletedProcess[str]) -> None:
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertFalse(self.box.opened())
        self.assertIn("old", self.box.installed())
        self.assertFalse((self.box.state / "ship_mac.log").exists())

    def test_success_quits_installs_prints_the_broker_and_opens(self) -> None:
        (self.box.state / "panelpro").touch()
        (self.box.main / "www").mkdir()
        (self.box.main / "www/build-times.json").write_text("{}\n", encoding="utf-8")
        done = self.box.run()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.box.git(self.box.main, "rev-parse", "HEAD"), self.box.new_head)
        self.assertIn("quit", (self.box.state / "osascript.log").read_text(encoding="utf-8"))
        self.assertIn("new", self.box.installed())
        uf = self.box.user_files
        self.assertEqual((uf / ".tables_deployed.sha256").read_text(encoding="utf-8").strip(), sha(uf / "tables.xml"))
        self.assertIn("old", (uf / "tables.xml.mac-launch.bak").read_text(encoding="utf-8"))
        self.assertTrue((self.box.state / "ship_mac.log").exists())
        self.assertIn("broker.invalid:1883", done.stdout)
        self.assertNotIn("old.invalid", done.stdout)
        self.assertIn(sha(uf / "tables.xml"), done.stdout)
        self.assertIn("-a", (self.box.state / "open.log").read_text(encoding="utf-8"))
        self.assertTrue((self.box.main / "www/build-times.json").exists())

    def test_one_backup_is_kept(self) -> None:
        self.assertEqual(self.box.run().returncode, 0)
        self.assertEqual(
            sorted(p.name for p in self.box.user_files.glob("tables.xml*")), ["tables.xml", "tables.xml.mac-launch.bak"]
        )

    def test_cats_running_refuses(self) -> None:
        (self.box.state / "cats").touch()
        done = self.box.run()
        self.assertIn("CATS is running", done.stderr)
        self.assert_untouched(done)
        self.assertNotEqual(self.box.git(self.box.main, "rev-parse", "HEAD"), self.box.new_head)

    def test_decoderpro_alone_refuses_without_asking_osascript(self) -> None:
        (self.box.state / "decoderpro").touch()
        done = self.box.run()
        self.assertIn("other than PanelPro", done.stderr)
        self.assert_untouched(done)
        self.assertFalse((self.box.state / "osascript.log").exists())

    def test_not_on_main_refuses(self) -> None:
        self.box.git(self.box.main, "checkout", "-qb", "side")
        done = self.box.run()
        self.assertIn("not main", done.stderr)
        self.assert_untouched(done)

    def test_an_unpulled_store_refuses_and_the_override_passes(self) -> None:
        (self.box.user_files / "tables.xml").write_text("<layout-config>stored</layout-config>\n", encoding="utf-8")
        done = self.box.run()
        self.assertIn("a Store has not been pulled: run make tables-pull", done.stderr)
        self.assertFalse(self.box.opened())
        self.assertIn("stored", self.box.installed())
        done = self.box.run(HART_OVERWRITE_PROFILE_TABLES="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("new", self.box.installed())
        kept = list((self.box.tmp / "pulled").glob("mac-*.xml"))
        self.assertEqual(len(kept), 1)
        self.assertIn("stored", kept[0].read_text(encoding="utf-8"))

    def test_a_dry_value_other_than_0_or_1_refuses(self) -> None:
        done = self.box.run(DRY="true")
        self.assertIn("DRY=true", done.stderr)
        self.assert_untouched(done)

    def test_a_hook_override_does_not_hide_cats(self) -> None:
        (self.box.state / "cats").touch()
        done = self.box.run(HART_GUARD_JMRI_RUNNING="0")
        self.assertIn("CATS is running", done.stderr)
        self.assert_untouched(done)

    def test_a_store_dialog_still_open_stops_before_installing(self) -> None:
        (self.box.state / "panelpro").touch()
        done = self.box.run(FAKE_DIALOG="1")
        self.assertIn("still running", done.stderr)
        self.assert_untouched(done)

    def test_the_merge_leaves_a_worktree_alone(self) -> None:
        wt = self.box.tmp / "wt"
        self.box.git(self.box.main, "worktree", "add", "-q", "-b", "topic", str(wt))
        before = self.box.git(wt, "rev-parse", "HEAD")
        (wt / "notes.txt").write_text("work in progress\n", encoding="utf-8")
        self.assertEqual(self.box.run().returncode, 0)
        self.assertEqual(self.box.git(wt, "rev-parse", "HEAD"), before)
        self.assertEqual(self.box.git(wt, "symbolic-ref", "--short", "HEAD"), "topic")
        self.assertIn("old", (wt / TABLES).read_text(encoding="utf-8"))
        self.assertTrue((wt / "notes.txt").exists())

    def test_a_run_from_a_worktree_refuses(self) -> None:
        wt = self.box.tmp / "wt"
        self.box.git(self.box.main, "worktree", "add", "-q", "-b", "topic", str(wt))
        shutil.copytree(self.box.main / "tools/hartlib", wt / "tools/hartlib")
        done = self.box.run(cwd=wt)
        self.assertIn("main checkout", done.stderr)
        self.assert_untouched(done)

    def test_dry_run_checks_and_changes_nothing(self) -> None:
        (self.box.state / "panelpro").touch()
        head = self.box.git(self.box.main, "rev-parse", "HEAD")
        stamp = (self.box.user_files / ".tables_deployed.sha256").read_text(encoding="utf-8")
        done = self.box.run(DRY="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("broker.invalid:1883", done.stdout)
        self.assertEqual(self.box.git(self.box.main, "rev-parse", "HEAD"), head)
        self.assertTrue((self.box.state / "panelpro").exists())
        self.assertFalse((self.box.state / "osascript.log").exists())
        self.assert_untouched_after_dry(stamp)

    def assert_untouched_after_dry(self, stamp: str) -> None:
        self.assertFalse(self.box.opened())
        self.assertIn("old", self.box.installed())
        self.assertFalse((self.box.user_files / "tables.xml.mac-launch.bak").exists())
        self.assertEqual((self.box.user_files / ".tables_deployed.sha256").read_text(encoding="utf-8"), stamp)
        self.assertFalse((self.box.state / "ship_mac.log").exists())

    def test_dry_run_still_refuses_an_unpulled_store(self) -> None:
        (self.box.user_files / "tables.xml").write_text("<layout-config>stored</layout-config>\n", encoding="utf-8")
        done = self.box.run(DRY="1")
        self.assertIn("a Store has not been pulled", done.stderr)


if __name__ == "__main__":
    unittest.main()
