# why: every script that drops a command at /tmp/jmri_cmd.py is listed with a class, and an acting one holds the operating-flag check (R74)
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

ROOT = root.REPO_ROOT
# why: "reads" sends one harmless bus message or only reads; "acts" is guarded by the check named, and the watcher is no writer
WRITERS = {
    "factory/status/layout.py": ("reads", ""),
    "jmri/layouts/hart/scripts/speedmatch/drop_job.sh": ("acts", "operating.sh"),
    "ops/hart-ops/bin/cs105.sh": ("acts", "refuse_while_operating"),
    "ops/hart-ops/bin/loco_roster_import.sh": ("acts", 'operating.sh" guard'),
    "tools/hosts/pi_quit_panelpro.sh": ("acts", "operating.sh"),
}
READER = "jmri/layouts/hart/scripts/jmri_cmd_watcher.py"
CODE = (".sh", ".py")


def tracked_code_naming_the_drop() -> list[str]:
    files = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\0")
    found = []
    for rel in files:
        if not rel.endswith(CODE) or rel.startswith(("archive/", "external/")):
            continue
        if "/tests/" in rel or Path(rel).name.startswith("test_"):
            continue
        path = ROOT / rel
        if path.is_file() and "jmri_cmd.py" in path.read_text(encoding="utf-8", errors="replace"):
            found.append(rel)
    return found


class WritersAreKnown(unittest.TestCase):
    def test_every_script_that_names_the_drop_is_listed(self) -> None:
        unknown = [rel for rel in tracked_code_naming_the_drop() if rel not in WRITERS and rel != READER]
        self.assertEqual(
            [], unknown, "a new writer to /tmp/jmri_cmd.py: add it to WRITERS with its class and its check"
        )

    def test_the_list_names_only_scripts_that_exist_and_write(self) -> None:
        self.assertEqual([], [rel for rel in WRITERS if rel not in tracked_code_naming_the_drop()])


class ImportApplyWaitsForTheFlag(unittest.TestCase):
    def run_import(self, flag_text: str | None, *args: str) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            (tmpdir / "bin").mkdir()
            ssh = tmpdir / "bin/ssh"
            ssh.write_text(f'#!/bin/bash\necho "$@" >> "{tmpdir}/ssh.log"\nexit 1\n', encoding="utf-8")
            ssh.chmod(0o755)
            flag = tmpdir / "operating"
            if flag_text is not None:
                flag.write_text(flag_text, encoding="utf-8")
            env = {
                **os.environ,
                "PATH": f"{tmpdir / 'bin'}:{os.environ['PATH']}",
                "HART_OPERATING_FLAG": str(flag),
                "HART_PI_SSH": "fakepi.invalid",
            }
            done = subprocess.run(
                ["bash", str(ROOT / "ops/hart-ops/bin/loco_roster_import.sh"), *args],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
            )
            log = tmpdir / "ssh.log"
            done.ssh_calls = log.read_text(encoding="utf-8") if log.exists() else ""  # type: ignore[attr-defined]
            return done

    def test_apply_is_refused_while_the_owner_holds_the_layout(self) -> None:
        done = self.run_import("by=owner\nsince=now\nreason=session\n", "--apply")
        self.assertEqual(3, done.returncode, done.stderr)
        self.assertEqual("", done.ssh_calls)  # type: ignore[attr-defined]

    def test_the_plan_still_reaches_the_pi_while_the_owner_holds_the_layout(self) -> None:
        done = self.run_import("by=owner\nsince=now\nreason=session\n")
        self.assertNotEqual(3, done.returncode, done.stderr)
        self.assertNotEqual("", done.ssh_calls)  # type: ignore[attr-defined]


if __name__ == "__main__":
    unittest.main()
