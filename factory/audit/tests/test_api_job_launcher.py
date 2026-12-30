from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/api-jobs")
import claude_api_job as job  # noqa: E402

hartlib.root.use("factory/agent")
import budget_forecast  # noqa: E402
import launch_log  # noqa: E402

FAKE_KEY = "test-not-a-key-0123456789"
# why: a stand-in for claude -p that echoes the key it was given, so the test sees the scrub
FAKE_CLAUDE = """#!/bin/sh
cat > /dev/null
echo '{"type":"system","subtype":"init","apiKeySource":"ANTHROPIC_API_KEY","model":"m"}'
echo "{\\"type\\":\\"note\\",\\"text\\":\\"$ANTHROPIC_API_KEY\\"}"
echo '{"type":"result","subtype":"success","is_error":false,"total_cost_usd":1.25,"num_turns":3,"result":"done"}'
"""


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.tmp = Path(tmp)
        self.log = self.tmp / "launch-log.tsv"
        self.enterContext(mock.patch.dict(os.environ, {"HART_LAUNCH_LOG": str(self.log)}))


class KeyFile(Base):
    def key(self, mode: int, text: str = FAKE_KEY + "\n") -> Path:
        path = self.tmp / "anthropic-api-key"
        path.write_text(text)
        path.chmod(mode)
        return path

    def test_no_file_means_no_key_from_the_file(self) -> None:
        self.assertIsNone(job.key_from_file(self.tmp / "absent"))

    def test_a_mode_600_file_gives_the_key(self) -> None:
        self.assertEqual(job.key_from_file(self.key(0o600)), FAKE_KEY)

    def test_a_file_others_can_read_is_refused_without_showing_the_key(self) -> None:
        for mode in (0o644, 0o640, 0o604, 0o660):
            with self.subTest(mode=oct(mode)):
                with self.assertRaises(job.Refused) as caught:
                    job.key_from_file(self.key(mode))
                self.assertIn("mode 600", str(caught.exception))
                self.assertNotIn(FAKE_KEY, str(caught.exception))

    def test_a_link_or_an_empty_file_is_refused(self) -> None:
        link = self.tmp / "link"
        link.symlink_to(self.key(0o600))
        with self.assertRaises(job.Refused):
            job.key_from_file(link)
        with self.assertRaises(job.Refused):
            job.key_from_file(self.key(0o600, "\n"))

    def test_the_file_wins_and_the_keychain_is_the_fallback(self) -> None:
        with mock.patch.object(job, "key_from_keychain", return_value="from-keychain") as keychain:
            self.assertEqual(job.read_key(self.key(0o600)), FAKE_KEY)
            keychain.assert_not_called()
            self.assertEqual(job.read_key(self.tmp / "absent"), "from-keychain")

    def test_the_key_file_is_outside_the_repo(self) -> None:
        self.assertEqual(job.KEY_FILE, Path.home() / ".config/hart/anthropic-api-key")
        self.assertFalse(job.KEY_FILE.is_relative_to(hartlib.root.REPO_ROOT))


class WholeJob(Base):
    def setUp(self) -> None:
        super().setUp()
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        claude = bin_dir / "claude"
        claude.write_text(FAKE_CLAUDE)
        claude.chmod(0o755)
        path = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
        self.enterContext(mock.patch.dict(os.environ, {"PATH": path}))
        self.jobs = self.tmp / "api-jobs"
        self.enterContext(mock.patch.object(job, "ROOT", self.jobs))
        self.enterContext(mock.patch.object(job, "LEDGER", self.jobs / "ledger.tsv"))
        self.enterContext(mock.patch.object(job, "read_key", return_value=FAKE_KEY))
        self.enterContext(mock.patch.object(job, "make_worktree", side_effect=AssertionError("no worktree in a test")))
        # why: a fresh balance reading and a deadline ten days out, so the daily check does not depend on today's date
        now = datetime.now().astimezone()
        balance = self.tmp / "api-balance.toml"
        budget_forecast.save_balance(balance, budget_forecast.Reading(100.0, now - timedelta(hours=1)))
        self.enterContext(mock.patch.dict(os.environ, {"HART_API_BALANCE": str(balance)}))
        for name, days in (("RESERVE_UNTIL", 9), ("USE_ALL_BY", 10)):
            later = (now + timedelta(days=days)).replace(tzinfo=None).isoformat(timespec="minutes")
            self.enterContext(mock.patch.object(budget_forecast, name, later))

    def test_a_job_scrubs_the_key_and_lands_its_spend_in_the_launch_log(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = job.main(["--name", "x", "--prompt", "p", "--cwd", str(self.tmp), "--budget", "3", "--lane", "L9"])
        self.assertEqual(code, 0, out.getvalue())
        (jobdir,) = [d for d in self.jobs.iterdir() if d.is_dir()]
        log = (jobdir / "log.jsonl").read_text()
        self.assertNotIn(FAKE_KEY, log)
        self.assertIn("[key]", log)
        self.assertEqual(json.loads((jobdir / "result.json").read_text())["cost_usd"], 1.25)
        fields = self.log.read_text().splitlines()[-1].split("\t")
        self.assertIn(jobdir.name, fields)
        self.assertIn("L9", fields)
        self.assertIn("1.25", fields)
        self.assertEqual(fields[1:4], ["end", "api", "3"])

    def test_todays_spend_plus_the_cap_over_the_total_cap_refuses_before_any_job_folder(self) -> None:
        self.jobs.mkdir()
        now = datetime.now().astimezone()
        launch_log.append(self.log, launch_log.End(now, "api", 5.0, "-", "earlier", 6.0, 1, 1, "success"))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = job.main(["--name", "x", "--prompt", "p", "--budget", "2.5", "--total-cap", "8"])
        self.assertEqual(code, 2)
        self.assertIn("would pass the $8.00 total cap", err.getvalue())
        self.assertEqual([d for d in self.jobs.iterdir() if d.is_dir()], [])
        self.assertEqual(self.log.read_text().splitlines()[-1].split("\t")[1:3], ["pace", "refuse"])


if __name__ == "__main__":
    unittest.main()
