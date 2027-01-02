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
import pi_reads  # noqa: E402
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

    def test_one_login_serves_both_reads_and_a_silent_pi_is_asked_once(self):
        for code, unsaved, asked in (
            (0, ["ops"], ["bash", "ssh", "pi_unpulled.sh", "ssh"]),
            (255, None, ["bash", "ssh"]),
        ):
            calls = []

            def run(cmd, code=code, calls=calls, **kw):
                calls.append(cmd)
                name = Path(cmd[0]).name
                if name == "ssh" and "bash -s" in cmd:
                    path = next(a.split("=", 1)[1] for a in cmd if a.startswith("ControlPath="))
                    if code == 0:
                        Path(path).touch()
                    return subprocess.CompletedProcess(cmd, code, "bridge=active\n", "")
                if name == "pi_unpulled.sh":
                    self.assertTrue((Path(kw["env"]["HART_SSH_MUX_DIR"]) / "pi").exists())
                    self.assertEqual(kw["env"]["HART_SSH_MUX_PI"], "1")
                    return subprocess.CompletedProcess(cmd, 0, "ops\n", "")
                return subprocess.CompletedProcess(cmd, 0, "pi@pi.invalid\n", "")

            self.assertEqual(pi_reads.read(ROOT, run)[1], unsaved)
            self.assertEqual([Path(c[0]).name for c in calls], asked)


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
        # why: an address ends in a digit; a package file such as p-queue-10.0.0.tgz does not
        for word in ("Easte", "Fios", "Verizon", r"10\.0\.0\.\d", r"192\.168\.\d"):
            self.assertEqual([], [rel for rel in text if re.search(word, text[rel])])
