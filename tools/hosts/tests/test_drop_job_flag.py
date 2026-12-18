# why: drop_job.sh and the operating flag: a lost claim is refused without touching the other holder's flag, and once the
# job file may have been renamed on the Pi the flag stays whatever the connection does.
from __future__ import annotations

import os
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
DROP = ROOT / "jmri/layouts/hart/scripts/speedmatch/drop_job.sh"
OPERATING = ROOT / "tools/hosts/operating.sh"
SSH = """#!/bin/bash
cmd="${@: -1}"
case "$cmd" in
  *"mv /tmp/jmri_cmd.py.tmp"*) [[ -f "$STUB/mv_drops" ]] && exit 255; exit 0 ;;
  "test -f /tmp/jmri_cmd.py"|"test -f /tmp/speedrun.kill"|"test -f /tmp/speedrun.active") exit 1 ;;
  "cat /tmp/jmri_cmd.out") echo started; exit 0 ;;
esac
exit 0
"""
# why: runs once inside `operating.sh on`, after drop_job.sh has seen the flag clear: another Yardmaster takes it first
DATE = """#!/bin/bash
if [[ -f "$STUB/race" ]]; then
  rm -f "$STUB/race"
  "$OPERATING" on --by owner "taken first" >/dev/null
fi
exec /bin/date "$@"
"""


class DropJobFlag(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.dir)])
        self.stub = self.dir / "bin"
        self.stub.mkdir()
        for name, body in (("ssh", SSH), ("date", DATE)):
            (self.stub / name).write_text(body, encoding="utf-8")
            (self.stub / name).chmod(0o755)
        for name, rc in (("scp", 0), ("sleep", 0)):
            (self.stub / name).write_text(f"#!/bin/sh\nexit {rc}\n", encoding="utf-8")
            (self.stub / name).chmod(0o755)
        self.flag = self.dir / "operating"
        self.job = self.dir / "job.py"
        self.job.write_text("pass\n", encoding="utf-8")
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith(("HART_", "_hart"))},
            "PATH": f"{self.stub}:{os.environ['PATH']}",
            "STUB": str(self.stub),
            "OPERATING": str(OPERATING),
            "HART_OPERATING_FLAG": str(self.flag),
            "HART_ENV_FILE": str(self.dir / "no-hart.env"),
            "HART_PI_SSH": "pi.example.invalid",
        }

    def drop(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(DROP), str(self.job)], env=self.env, capture_output=True, text=True, cwd=self.dir, timeout=60
        )

    def test_a_job_that_starts_leaves_the_flag_set(self) -> None:
        done = self.drop()
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertTrue(self.flag.exists())

    def test_a_flag_taken_first_is_refused_and_left_alone(self) -> None:
        (self.stub / "race").touch()
        done = self.drop()
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("another Yardmaster", done.stderr)
        self.assertIn("by=owner", self.flag.read_text(encoding="utf-8"))

    def test_a_dropped_connection_at_the_rename_keeps_the_flag(self) -> None:
        (self.stub / "mv_drops").touch()
        done = self.drop()
        self.assertNotEqual(0, done.returncode)
        self.assertTrue(self.flag.exists(), "the flag was cleared though the job may have started")
        self.assertIn("by=speedmatch", self.flag.read_text(encoding="utf-8"))

    def test_a_failed_copy_clears_the_flag_again(self) -> None:
        (self.stub / "scp").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        done = self.drop()
        self.assertNotEqual(0, done.returncode)
        self.assertFalse(self.flag.exists())
        self.assertIn("the job did not start", done.stderr)


if __name__ == "__main__":
    unittest.main()
