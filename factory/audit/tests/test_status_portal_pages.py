import re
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
from test_private_hosts import tracked_files  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class LayoutTest(unittest.TestCase):
    def test_ssh_failure_is_unknown_and_the_script_only_reads(self):
        calls = []

        def run(cmd, **kw):
            calls.append((cmd, kw.get("input", "")))
            if cmd[0] == "bash":
                return subprocess.CompletedProcess(cmd, 0, "pi@pi.invalid\n", "")
            return subprocess.CompletedProcess(cmd, 255, "", "no route")

        self.assertEqual(layout.pi_checks(run), {"bridge": "unknown", "mqtt": "unknown", "cs": "unknown"})
        sent = calls[1][1]
        self.assertIn("systemctl is-active lcos-bridge", sent)
        self.assertIn("cat /tmp/hart_cs_status", sent)
        for word in ("jmri_cmd", ">", "mv ", "rm ", "mosquitto_pub"):
            self.assertNotIn(word, sent.replace("2>/dev/null", ""))


class PagesTest(unittest.TestCase):
    # why: The page source is public: it names no house network, ISP or LAN address (those come with the data).

    def test_no_private_network_details_in_the_page_source(self):
        text = {
            # why: a PDF kept as base64 (the cut book's patterns) can hold any of the words by chance
            rel: re.sub(r"\bEastern\b|[A-Za-z0-9+/=]{500,}", "", (ROOT / rel).read_text(encoding="utf-8"))
            for rel in tracked_files()
            if rel.startswith(("factory/status/", "www/")) and not rel.startswith("www/scripts/tests/")
            if rel.endswith((".html", ".js", ".css", ".json", ".jsonl", ".py", ".md", ".csv", ".php", ".svg", ".txt"))
        }
        for word in ("Easte", "Fios", "Verizon", "10.0.0.", "192.168."):
            self.assertEqual([], [rel for rel in text if word in text[rel]])
