from __future__ import annotations

import base64
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jmri_fake import Layout, load_script

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
WATCHER = ROOT / "jmri/layouts/hart/scripts/jmri_cmd_watcher.py"
SSH = """#!/bin/bash
printf '%s\\n' "$*" >> "$FAKE/ssh.log"
case "${@: -1}" in
  "test -f /tmp/jmri_cmd.py"|"test -f /tmp/speedrun.kill"|"test -f /tmp/speedrun.active") exit 1 ;;
  "for f in jmri_watcher.ready "*) echo jmri_watcher.ready ;;
  *"cat > /tmp/jmri_cmd.py.tmp") cat > "$FAKE/dropped.py" ;;
  *"echo renamed"*) printf 'renamed\\nok\\nstarted\\n' ;;
  "cat /tmp/jmri_cmd.out") printf 'ok\\nstarted\\n' ;;
  "cat /tmp/cs105_consist."*) echo END ;;
esac
exit 0
"""
SCP = '#!/bin/bash\ncp "${@: -2:1}" "$FAKE/dropped.py"\n'
NODE = "06.01.00.00.C8.49"


class WritersPassTheWatcher(unittest.TestCase):
    def setUp(self) -> None:
        with mock.patch("threading.Thread"):
            self.stamp_problem = load_script(WATCHER, Layout())["_stamp_problem"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "bin").mkdir()
        for name, text in (("ssh", SSH), ("scp", SCP)):
            (self.dir / "bin" / name).write_text(text, encoding="utf-8")
            (self.dir / "bin" / name).chmod(0o755)
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith(("HART_", "_hart", "CS105_"))},
            "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}",
            "FAKE": str(self.dir),
            "HOME": str(self.dir),
            "HART_OPERATING_FLAG": str(self.dir / "operating"),
            "HART_ENV_FILE": str(self.dir / "no-hart.env"),
            "HART_PI_SSH": "fakepi.invalid",
            "CS105_TIMEOUT": "3",
        }

    def run_writer(self, script: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(ROOT / script), *args], env=self.env, capture_output=True, text=True, cwd=self.dir, timeout=60
        )

    def assert_runs(self, job: bytes) -> None:
        self.assertTrue(job.startswith(b"# hart-job "), job[:80])
        self.assertIsNone(self.stamp_problem(job))
        self.assertIsNotNone(self.stamp_problem(job + b"\n"))

    def test_cs105(self) -> None:
        done = self.run_writer("ops/hart-ops/bin/cs105.sh", "consist", "query", NODE)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assert_runs((self.dir / "dropped.py").read_bytes())

    def test_drop_job_with_any_ending(self) -> None:
        for text in (b"RESULT = 1\n", b"RESULT = 1", b"# \xc3\xa9\r\nRESULT = 2\n\n"):
            with self.subTest(text=text):
                (self.dir / "operating").unlink(missing_ok=True)
                job = self.dir / "job.py"
                job.write_bytes(text)
                done = self.run_writer("jmri/layouts/hart/scripts/speedmatch/drop_job.sh", str(job))
                self.assertEqual(0, done.returncode, done.stderr)
                dropped = (self.dir / "dropped.py").read_bytes()
                self.assert_runs(dropped)
                self.assertEqual(dropped.split(b"\n", 1)[1], text)

    def test_loco_roster_import(self) -> None:
        done = self.run_writer("ops/hart-ops/bin/loco_roster_import.sh")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assert_runs((self.dir / "dropped.py").read_bytes())

    def test_pi_quit_panelpro_after_the_pi_decodes_it(self) -> None:
        self.run_writer("tools/hosts/pi_quit_panelpro.sh")
        args = (self.dir / "ssh.log").read_text(encoding="utf-8").splitlines()[-1].split()
        # why: the Pi side writes the job with `printf '%s' "$b64" | base64 -d`, so decoding gives its exact bytes
        decoded = subprocess.run(
            ["bash", "-c", 'printf %s "$1" | base64 -d', "-", args[-2]], capture_output=True, check=True
        ).stdout
        self.assertEqual(decoded, base64.b64decode(args[-2]))
        self.assert_runs(decoded)


if __name__ == "__main__":
    unittest.main()
