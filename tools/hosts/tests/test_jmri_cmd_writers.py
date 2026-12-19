# why: every script that drops a command at /tmp/jmri_cmd.py is listed, so a new one fails until its flag check is decided (R74)
from __future__ import annotations

import hashlib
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
# why: layout.py only reads (one bus message); the others act and refuse while the flag is held, each by its own test
WRITERS = (
    "factory/status/layout.py",
    "jmri/layouts/hart/scripts/speedmatch/drop_job.sh",
    "ops/hart-ops/bin/cs105.sh",
    "ops/hart-ops/bin/loco_roster_import.sh",
    "tools/hosts/pi_quit_panelpro.sh",
)
READER = "jmri/layouts/hart/scripts/jmri_cmd_watcher.py"
CODE = (".sh", ".py")
DROP_NAMES = ("jmri_cmd.py", "jmri_cmd.out", "jmri_watcher.ready")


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
        if path.is_file() and any(name in path.read_text(encoding="utf-8", errors="replace") for name in DROP_NAMES):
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


class ImportDropIsStamped(unittest.TestCase):
    def test_the_plan_job_goes_out_stamped_for_the_watcher(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            (tmpdir / "bin").mkdir()
            stubs = {
                "ssh": '#!/bin/bash\ncase "${@: -1}" in\n  "test -f /tmp/jmri_cmd.py") exit 1 ;;\n'
                '  "cat /tmp/jmri_cmd.out") echo ok ;;\nesac\nexit 0\n',
                "scp": f'#!/bin/bash\ncp "${{@: -2:1}}" "{tmpdir}/dropped.py"\n',
            }
            for name, text in stubs.items():
                (tmpdir / "bin" / name).write_text(text, encoding="utf-8")
                (tmpdir / "bin" / name).chmod(0o755)
            env = {
                **{k: v for k, v in os.environ.items() if not k.startswith(("HART_", "_hart"))},
                "PATH": f"{tmpdir / 'bin'}:{os.environ['PATH']}",
                "HART_OPERATING_FLAG": str(tmpdir / "operating"),
                "HART_ENV_FILE": str(tmpdir / "no-hart.env"),
                "HART_PI_SSH": "fakepi.invalid",
            }
            done = subprocess.run(
                ["bash", str(ROOT / "ops/hart-ops/bin/loco_roster_import.sh")],
                capture_output=True,
                text=True,
                env=env,
                timeout=60,
            )
            self.assertEqual(0, done.returncode, done.stderr)
            stamp, body = (tmpdir / "dropped.py").read_bytes().split(b"\n", 1)
        self.assertEqual(
            stamp.decode(), f"# hart-job writer=loco_roster_import sha256={hashlib.sha256(body).hexdigest()}"
        )
        self.assertTrue(body.startswith(b"LOCO_IMPORT_APPLY=False\n"))


if __name__ == "__main__":
    unittest.main()
