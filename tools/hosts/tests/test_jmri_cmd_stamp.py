from __future__ import annotations

import hashlib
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
import jmri_cmd_stamp  # noqa: E402

SCRIPT = root.REPO_ROOT / "tools/hosts/jmri_cmd_stamp.py"


class Stamp(unittest.TestCase):
    def test_the_stamp_is_one_line_and_the_text_follows_unchanged(self) -> None:
        body = b"RESULT = 1\n\xc3\xa9\n"
        job = jmri_cmd_stamp.stamp(body, "cs105")
        line, rest = job.split(b"\n", 1)
        self.assertEqual(line, b"# hart-job writer=cs105 sha256=" + hashlib.sha256(body).hexdigest().encode())
        self.assertEqual(rest, body)

    def test_a_writer_name_outside_the_pattern_is_refused(self) -> None:
        for writer in ("", "CS105", "-x", "a b", "a\nb"):
            with self.subTest(writer=writer), self.assertRaises(ValueError):
                jmri_cmd_stamp.stamp(b"x\n", writer)

    def test_the_command_stamps_a_file_in_place_and_stdin_to_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job.py"
            job.write_bytes(b"pass\n")
            done = subprocess.run([sys.executable, str(SCRIPT), "drop_job", str(job), str(job)], capture_output=True)
            self.assertEqual(0, done.returncode, done.stderr)
            self.assertEqual(job.read_bytes(), jmri_cmd_stamp.stamp(b"pass\n", "drop_job"))
        done = subprocess.run([sys.executable, str(SCRIPT), "x"], input=b"pass\n", capture_output=True)
        self.assertEqual(done.stdout, jmri_cmd_stamp.stamp(b"pass\n", "x"))

    def test_bad_arguments_write_nothing(self) -> None:
        for args in ((), ("Bad Name",), ("a", "b", "c", "d")):
            with self.subTest(args=args):
                done = subprocess.run([sys.executable, str(SCRIPT), *args], input=b"pass\n", capture_output=True)
                self.assertEqual(2, done.returncode)
                self.assertEqual(b"", done.stdout)


if __name__ == "__main__":
    unittest.main()
