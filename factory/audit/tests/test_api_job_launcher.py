from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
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

SHIM = hartlib.root.REPO_ROOT / "tools/api-jobs/claude-api-job"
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
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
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


class LaunchLogEnd(Base):
    def result(self, **extra: object) -> Path:
        jobdir = self.tmp / "20261219-100000-x"
        jobdir.mkdir()
        body = {"id": "20261219-100000-x", "status": "success", "budget": 4.0, "cost_usd": 1.5} | extra
        (jobdir / "result.json").write_text(json.dumps(body))
        return jobdir / "result.json"

    def test_the_end_call_names_the_result_pool_cap_and_brief(self) -> None:
        cmd = job.launch_log_end(Path("/r/result.json"), 4.0, "L2")
        self.assertEqual(cmd[1], str(hartlib.root.REPO_ROOT / "factory/agent/launch_log.py"))
        self.assertEqual(
            cmd[2:], ["end", "--result", "/r/result.json", "--pool", "api", "--cap", "4.00", "--brief", "L2"]
        )
        self.assertNotIn("--brief", job.launch_log_end(Path("/r/result.json"), 4.0, None))

    def test_record_spend_appends_the_real_spend_to_the_launch_log(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(job.record_spend(self.result(), 4.0, "L2"), 0)
        fields = self.log.read_text().splitlines()[-1].split("\t")
        self.assertIn("api", fields)
        self.assertIn("L2", fields)
        self.assertIn("1.5", fields)

    def test_a_launch_log_failure_is_reported_not_raised(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = job.record_spend(self.tmp / "absent/result.json", 4.0, None)
        self.assertNotEqual(code, 0)
        self.assertIn("launch_log.py end exited", err.getvalue())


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

    def test_no_key_marks_the_job_refused_and_spends_nothing(self) -> None:
        err = io.StringIO()
        with mock.patch.object(job, "read_key", side_effect=job.Refused("no key file and no Keychain item")):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = job.main(["--name", "x", "--prompt", "p", "--cwd", str(self.tmp)])
        self.assertEqual(code, 2)
        self.assertIn("no Keychain item", err.getvalue())
        (jobdir,) = [d for d in self.jobs.iterdir() if d.is_dir()]
        self.assertEqual(json.loads((jobdir / "result.json").read_text())["status"], "refused: no key")
        self.assertFalse(self.log.exists())

    def test_no_key_is_found_before_the_worktree_is_made(self) -> None:
        # why: make wt takes about 3 s; the queue's startup wait must see a no-key exit
        order: list[str] = []
        made = mock.Mock(side_effect=lambda *x: order.append("wt") or self.tmp)
        with mock.patch.object(job, "read_key", side_effect=job.Refused("no key")) as key:
            key.side_effect = lambda *x: order.append("key") or (_ for _ in ()).throw(job.Refused("no key"))
            with mock.patch.object(job, "make_worktree", made):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = job.main(["--name", "x", "--prompt", "p"])
        self.assertEqual(code, 2)
        self.assertEqual(order, ["key"])

    def test_a_total_cap_of_8_is_not_compared_with_the_lifetime_ledger(self) -> None:
        # why: the 11:20 refusal: $132.10 in the ledger since it began against --total-cap 8 refused every job
        self.jobs.mkdir()
        (self.jobs / "ledger.tsv").write_text(
            "id\tagent\tstatus\tcost_usd\tturns\tseconds\na\t-\tsuccess\t132.10\t1\t1\n"
        )
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = job.main(
                ["--name", "x", "--prompt", "p", "--cwd", str(self.tmp), "--budget", "2.5", "--total-cap", "8"]
            )
        self.assertEqual(code, 0)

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

    def test_no_balance_reading_refuses_but_a_dry_run_only_shows_it(self) -> None:
        with mock.patch.dict(os.environ, {"HART_API_BALANCE": str(self.tmp / "none.toml")}):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(job.main(["--name", "x", "--prompt", "p", "--dry-run", "--no-worktree"]), 0)
                self.assertEqual(job.main(["--name", "x", "--prompt", "p", "--no-worktree"]), 2)
        self.assertIn("refuse: no API balance set", json.loads(out.getvalue())["pace"])
        self.assertIn("no API balance set", err.getvalue())


class Shim(Base):
    def test_the_old_command_name_runs_from_tools_api_jobs(self) -> None:
        env = dict(os.environ, HOME=str(self.tmp))
        done = subprocess.run(
            [str(SHIM), "--name", "x", "--prompt", "p", "--dry-run", "--no-worktree"],
            capture_output=True,
            text=True,
            env=env,
            cwd=self.tmp,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["budget"], 5.0)


if __name__ == "__main__":
    unittest.main()
