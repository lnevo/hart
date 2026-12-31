# why: a lost flag claim is refused and a lost answer at the rename keeps the flag (drop_job.sh)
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
# why: a call is a new connection unless a call before it opened a master on the same ControlPath
SSH = r"""#!/bin/bash
cmd="${@: -1}" path=""
for a in "$@"; do [[ "$a" == ControlPath=* ]] && path="${a#ControlPath=}"; done
if [[ -z "$path" || ! -e "$path.master" ]]; then echo "$cmd" >>"$STUB/connections"; [[ -z "$path" ]] || : >"$path.master"; fi
echo "$cmd" >>"$STUB/calls"
[[ "$cmd" == *"cat > "* && -f "$STUB/copy_fails" ]] && exit 255
if [[ "$cmd" == "mv "* ]]; then
  [[ -f "$STUB/mv_drops" ]] && { mv "$PI/jmri_cmd.py.tmp" "$PI/jmri_cmd.py"; exit 255; }
  if [[ -f "$STUB/wait_drops" ]]; then
    mv "$PI/jmri_cmd.py.tmp" "$PI/jmri_cmd.py"; echo renamed; rm -f "$path.master"; printf 'ok\nstarted\n' >"$PI/jmri_cmd.out"; exit 255
  fi
  [[ -f "$STUB/silent" ]] || printf 'ok\nstarted\n' >"$PI/jmri_cmd.out"
fi
eval "${cmd//\/tmp\//$PI/}"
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
        for name, rc in (("scp", 1), ("sleep", 0)):
            (self.stub / name).write_text(f"#!/bin/sh\nexit {rc}\n", encoding="utf-8")
            (self.stub / name).chmod(0o755)
        self.pi = self.dir / "pi"
        self.pi.mkdir()
        (self.pi / "jmri_watcher.ready").touch()
        self.flag = self.dir / "operating"
        self.job = self.dir / "job.py"
        self.job.write_text("pass\n", encoding="utf-8")
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith(("HART_", "_hart"))},
            "PATH": f"{self.stub}:{os.environ['PATH']}",
            "STUB": str(self.stub),
            "PI": str(self.pi),
            "OPERATING": str(OPERATING),
            "HART_OPERATING_FLAG": str(self.flag),
            "HART_ENV_FILE": str(self.dir / "no-hart.env"),
            "HART_PI_SSH": "pi.example.invalid",
        }

    def drop(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(DROP), str(self.job)], env=self.env, capture_output=True, text=True, cwd=self.dir, timeout=60
        )

    def log(self, name: str) -> list[str]:
        return (self.stub / name).read_text(encoding="utf-8").splitlines()

    def test_a_job_that_starts_leaves_the_flag_set(self) -> None:
        done = self.drop()
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertTrue(done.stdout.endswith("\nok\nstarted\n"), done.stdout)
        self.assertTrue(self.flag.exists())
        self.assertEqual(1, len(self.log("connections")))
        self.assertEqual(3, len(self.log("calls")))

    def test_a_connection_lost_in_the_wait_is_opened_again_for_the_answer_only(self) -> None:
        (self.stub / "wait_drops").touch()
        done = self.drop()
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertTrue(done.stdout.endswith("\nok\nstarted\n"), done.stdout)
        self.assertEqual(2, len(self.log("connections")))
        self.assertEqual(1, sum("mv " in c for c in self.log("calls")))
        self.assertTrue(self.flag.exists())

    def test_no_answer_ends_the_wait_and_keeps_the_flag(self) -> None:
        (self.stub / "silent").touch()
        done = self.drop()
        self.assertEqual(1, done.returncode)
        self.assertIn("no answer from the watcher within 60 s", done.stderr)
        self.assertEqual(1, sum("mv " in c for c in self.log("calls")))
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
        (self.stub / "copy_fails").touch()
        done = self.drop()
        self.assertNotEqual(0, done.returncode)
        self.assertFalse(self.flag.exists())
        self.assertIn("the job did not start", done.stderr)
        self.assertFalse((self.pi / "jmri_cmd.py").exists())


if __name__ == "__main__":
    unittest.main()
