"""The speed-match and CS-105 shell helpers take the Pi host from load_env.sh (environment,
hart.env, default "pi"), not from a private default.

A stub `ssh` on PATH fails at once and the script says which host it tried, so nothing here
touches the network."""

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
SCRIPTS = {
    "drop_job": ROOT / "jmri/layouts/hart/scripts/speedmatch/drop_job.sh",
    "cs105_reboot": ROOT / "ops/hart-ops/bin/cs105.sh",
    "cs105_roster_sync": ROOT / "ops/hart-ops/bin/cs105.sh",
    "loco_roster_import": ROOT / "ops/hart-ops/bin/loco_roster_import.sh",
}
# arguments after the script: drop_job.sh takes the job file; cs105.sh takes its subcommand
ARGS = {"cs105_reboot": ["reboot", "--force"], "cs105_roster_sync": ["roster-sync"]}
# why: a reboot needs a holder (R74); --force under the owner's flag is the one that needs no worktree
FLAGS = {"cs105_reboot": "by=owner\nsince=now\nreason=session\n"}
CLEAR = ("HART_PI_SSH", "PI_HOST", "HART_ENV_FILE", "HART_REPO_ROOT", "_hart_env_loaded")


def run(name: str, env: dict[str, str], file_text: str | None):
    """Run the script with a failing ssh stub; return its stderr."""
    with tempfile.TemporaryDirectory() as name_:
        tmp = Path(name_)
        stub = tmp / "bin"
        stub.mkdir()
        (stub / "ssh").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (stub / "ssh").chmod(0o755)
        (stub / "scp").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (stub / "scp").chmod(0o755)
        env_file = tmp / "hart.env"
        if file_text is not None:
            env_file.write_text(file_text, encoding="utf-8")
        job = tmp / "job.py"
        job.write_text("pass\n", encoding="utf-8")
        if name in FLAGS:
            (tmp / "operating").write_text(FLAGS[name], encoding="utf-8")
        base = {k: v for k, v in os.environ.items() if k not in CLEAR}
        base.update(
            env, HART_ENV_FILE=str(env_file), PATH=f"{stub}:/usr/bin:/bin", HART_OPERATING_FLAG=str(tmp / "operating")
        )  # drop_job.sh sets it; never the real one
        args = [str(job)] if name == "drop_job" else ARGS.get(name, [])
        done = subprocess.run(["bash", str(SCRIPTS[name]), *args], env=base, capture_output=True, text=True, cwd=tmp)
        return done.returncode, done.stderr


class PiHost(unittest.TestCase):
    def check(self, name: str) -> None:
        for env, file_text, want in (
            ({}, None, "running on pi (JMRI up?)"),
            (
                {"HART_PI_SSH": "envpi.example.invalid"},
                "HART_PI_SSH=filepi.example.invalid\n",
                "running on envpi.example.invalid (",
            ),
            ({}, "HART_PI_SSH=filepi.example.invalid\n", "running on filepi.example.invalid ("),
        ):
            rc, err = run(name, env, file_text)
            if name == "cs105_roster_sync" and "git submodule update --init" in err:
                self.skipTest("external/jmri-cs105-roster-sync is not checked out here")
            self.assertEqual(rc, 1, err)  # reached the stub ssh
            self.assertIn(want, err)

    def test_drop_job(self) -> None:
        self.check("drop_job")

    def test_cs105_reboot(self) -> None:
        self.check("cs105_reboot")

    def test_cs105_roster_sync(self) -> None:
        self.check("cs105_roster_sync")

    def test_loco_roster_import(self) -> None:
        self.check("loco_roster_import")


if __name__ == "__main__":
    unittest.main()
