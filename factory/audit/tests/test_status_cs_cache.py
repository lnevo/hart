import hashlib
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import layout  # noqa: E402


class CsLightCacheTest(unittest.TestCase):
    def test_the_pi_pings_only_when_the_cached_answer_is_older_than_ten_minutes(self):
        sent = []

        def run(cmd, **kw):
            if cmd[0] == "bash":
                return subprocess.CompletedProcess(cmd, 0, "pi@pi.invalid\n", "")
            sent.append(kw["input"])
            return subprocess.CompletedProcess(
                cmd, 0, "bridge=active\nbroker=active\nlistening=1\nnow=5000\ncache=up 4800\n", ""
            )

        self.assertEqual(layout.pi_checks(run, token="tok1")["cs"], "on")
        self.assertIn("-lt 600 ]; then exit 0", sent[0])
        self.assertLess(sent[0].index("-lt 600 ]; then exit 0"), sent[0].index("jmri_cmd.py.tmp"))
        self.assertEqual(layout.MAX_AGE, 1200)

    def test_a_ping_that_got_no_answer_falls_back_to_the_cache_while_it_is_fresh(self):
        out = "bridge=active\nbroker=active\nlistening=1\nnow=5700\ncache=up 4800\nping=busy\n"
        self.assertEqual(layout.parse(out, "tok")["cs"], "on")
        self.assertEqual(layout.parse(out.replace("4800", "3000"), "tok")["cs"], "unknown")

    def test_the_ping_goes_out_stamped_by_the_status_writer(self):
        sent = []

        def run(cmd, **kw):
            if cmd[0] == "bash":
                return subprocess.CompletedProcess(cmd, 0, "pi@pi.invalid\n", "")
            sent.append(kw["input"])
            return subprocess.CompletedProcess(cmd, 255, "", "")

        layout.pi_checks(run, token="tok9")
        job = sent[0].split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        first, body = job.split("\n", 1)
        self.assertEqual(first, f"# hart-job writer=status sha256={hashlib.sha256(body.encode()).hexdigest()}")
        self.assertIn('TOKEN = "tok9"', body)

    def test_only_up_or_down_is_cached(self):
        self.assertIn('case "$2" in up|down)', layout.REMOTE)

    def test_a_stale_or_missing_cached_answer_is_unknown(self):
        out = "bridge=active\nbroker=active\nlistening=1\nnow=%s\ncache=%s\n"
        self.assertEqual(layout.parse(out % (9000, "up 4000"), "tok")["cs"], "unknown")
        self.assertEqual(layout.parse(out % (9000, ""), "tok")["cs"], "unknown")
        self.assertEqual(layout.parse(out % (4100, "down 4000"), "tok")["cs"], "off")


if __name__ == "__main__":
    unittest.main()
