"""Restore and save of the STS jmri_ops settings copy (docs/ops/STS_TO_JMRI.md, ruling R26)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.control import hosts  # noqa: E402

hartlib.root.use("tools/hosts")
import sts_jmri_ops_settings as cli  # noqa: E402

TRACKED = "http://RPi-JMRI.local:12080"
LIVE = "http://10.1.2.3:12080"


def settings(url: str) -> str:
    return hosts.sts_dump({"version": 1, "connection": {"url": url, "timeout": 30}, "map": {"locations": {"Ä": {}}}})


class StsJmriOpsSettingsTest(unittest.TestCase):
    def test_the_repo_copy_holds_the_tracked_url(self) -> None:
        text = hosts.read_sts_settings()
        self.assertEqual(hosts.sts_tracked_url(), TRACKED)
        self.assertEqual(json.loads(text)["connection"]["url"], TRACKED)
        self.assertEqual(hosts.sts_dump(json.loads(text)), text, "save would reformat the repo copy")

    def test_live_url_takes_the_environment_then_hart_env_without_json(self) -> None:
        self.assertEqual(hosts.sts_live_url({"HART_JMRI_JSON": LIVE + "/json/"}, {}), LIVE)
        self.assertEqual(hosts.sts_live_url({}, {"JMRI_JSON": LIVE + "/json"}), LIVE)
        self.assertEqual(hosts.sts_live_url({"HART_JMRI_JSON": LIVE}, {"HART_JMRI_JSON": TRACKED}), LIVE)

    def test_live_url_stops_when_nothing_sets_it(self) -> None:
        with self.assertRaises(hosts.StsSettingsError) as stop:
            hosts.sts_live_url({}, {})
        self.assertIn("tools/env/hart.env", str(stop.exception))

    def test_restore_then_save_gives_back_the_repo_copy(self) -> None:
        tracked = settings(TRACKED)
        pasted = hosts.sts_restore(tracked, LIVE)
        self.assertEqual(json.loads(pasted)["connection"], {"url": LIVE, "timeout": 30})
        self.assertEqual(hosts.sts_save(pasted, TRACKED), tracked)

    def test_save_refuses_another_port_or_no_url(self) -> None:
        with self.assertRaises(hosts.StsSettingsError):
            hosts.sts_save(settings("http://10.1.2.3:8080"), TRACKED)
        with self.assertRaises(hosts.StsSettingsError):
            hosts.sts_save('{"connection": {}}', TRACKED)
        with self.assertRaises(hosts.StsSettingsError):
            hosts.sts_save("not json", TRACKED)

    def test_save_refuses_a_non_object_or_a_bad_port_as_a_settings_error(self) -> None:
        for pasted in ("[]", '"text"', settings("http://x:abc")):
            with self.subTest(pasted=pasted), self.assertRaises(hosts.StsSettingsError):
                hosts.sts_save(pasted, TRACKED)
        with self.assertRaises(hosts.StsSettingsError):
            hosts.sts_save(settings(TRACKED), "http://x:abc")

    def test_the_command_reports_a_bad_port_without_a_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pasted = Path(tmp) / "pasted.json"
            pasted.write_text(settings("http://x:abc"), encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(cli.main(["save", str(pasted)]), 1)
        self.assertIn("bad port", err.getvalue())

    def test_the_command_reports_a_settings_error_and_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pasted = Path(tmp) / "pasted.json"
            pasted.write_text("not json", encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(cli.main(["save", str(pasted)]), 1)
        self.assertIn("the pasted settings are not JSON", err.getvalue())


if __name__ == "__main__":
    unittest.main()
