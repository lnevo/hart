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
    def test_the_build_reads_the_pi_timers_cache_and_sends_nothing_to_jmri(self):
        sent = []

        def run(cmd, **kw):
            if cmd[0] == "bash":
                return subprocess.CompletedProcess(cmd, 0, "pi@pi.invalid\n", "")
            sent.append(kw["input"])
            return subprocess.CompletedProcess(
                cmd, 0, "bridge=active\nbroker=active\nlistening=1\nnow=5000\ncache=up 4800\n", ""
            )

        self.assertEqual(layout.pi_checks(run)["cs"], "on")
        self.assertNotIn("jmri_cmd", sent[0])
        self.assertNotIn("ping", sent[0])
        self.assertEqual(layout.MAX_AGE, 1200)

    def test_the_cache_is_fresh_for_twenty_minutes(self):
        out = "bridge=active\nbroker=active\nlistening=1\nnow=%s\ncache=up 4000\n"
        self.assertEqual(layout.parse(out % 5200)["cs"], "on")
        self.assertEqual(layout.parse(out % 5201)["cs"], "unknown")

    def test_only_up_or_down_light_the_cs(self):
        out = "now=4100\ncache=%s 4000\n"
        self.assertEqual(layout.parse(out % "no-lcc")["cs"], "unknown")
        self.assertEqual(layout.parse(out % "maybe")["cs"], "unknown")

    def test_a_stale_missing_or_future_cached_answer_is_unknown(self):
        out = "bridge=active\nbroker=active\nlistening=1\nnow=%s\ncache=%s\n"
        self.assertEqual(layout.parse(out % (9000, "up 4000"))["cs"], "unknown")
        self.assertEqual(layout.parse(out % (9000, ""))["cs"], "unknown")
        self.assertEqual(layout.parse(out % (3000, "up 4000"))["cs"], "unknown")
        self.assertEqual(layout.parse(out % (4100, "down 4000"))["cs"], "off")


if __name__ == "__main__":
    unittest.main()
