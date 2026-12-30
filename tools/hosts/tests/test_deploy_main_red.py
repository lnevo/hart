"""G0c of the deploy gate (tools/hosts/deploy/gate.sh, ci_pass.py --main-red): a deploy or dry run to a host stops
before any ssh when main's push run of check.yml for the commit finished red; every other case does not block.

The harness is deploy_gates_harness.GateHarness: sync_hart_package.sh runs in the small tree (small_tree.py) with ssh, scp, rsync to a host
and tar as recorders, and gh is a stand-in, so nothing reaches a host or GitHub and nothing publishes MQTT. The
ci_pass.py decision itself is tested in test_ci_pass_main_red.py.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/tests")
    from deploy_gates_harness import GateHarness


class OffHostRunsDoNotAskForG4(GateHarness):
    """G4's CI pass (ci_pass.py --commit) is asked only on a real deploy to a host; the python3 stand-in logs it."""

    small = True

    def test_dry_staging_and_mac_only_runs_do_not_ask_ci(self) -> None:
        """None of them asks for G4's CI pass. A dry run to a host asks only G0c's one question (is main red)."""
        (self.tmp / "ci_quick").rename(self.tmp / "ci_pass_skip")
        (self.tmp / "tables_stale").touch()
        for flags in (("--pi", "--win", "--dry-run"), ("--pi", "--win", "--stage-only", str(self.tmp / "stage")), ()):
            with self.subTest(flags=flags):
                (self.tmp / "gh.log").unlink(missing_ok=True)
                done = self.deploy(*flags)
                self.assertIn("ran G4: a dry run, a staging run or the Mac alone does not ask CI", done.stdout)
                self.assertIn("STOP: tables.xml is not what", done.stderr)
                self.assertFalse((self.tmp / "ci_pass.log").exists())
                asked = (self.tmp / "gh.log").read_text().splitlines() if (self.tmp / "gh.log").exists() else []
                if "--dry-run" in flags:
                    self.assertEqual(1, len(asked), asked)
                    self.assertIn("/actions/workflows/check.yml/runs", asked[0])
                else:
                    self.assertEqual([], asked)


class MainRedStopsTheDeploy(GateHarness):
    """G0c (gate.sh, ci_pass.py --main-red): a deploy or dry run to a host stops before any ssh when the commit's push
    run of check.yml on main finished failure, cancelled or timed_out. The real ci_pass.py runs against a gh stand-in
    that answers the runs list from runs.json and fails every other call, so G4 still runs (its CI pass is
    unreadable); a stale tables.xml (tables_stale) marks a run that got past G0c to G4."""

    small = True  # why: one run per exit path; the verdict wording of each ending is in test_ci_pass_main_red.py

    URL = "https://github.com/lnevo/hart/actions/runs/999"

    def setUp(self) -> None:
        super().setUp()
        (self.tmp / "ci_quick").unlink()
        self.sha = subprocess.run(
            ["git", "-C", str(self.tree), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        gh = self.tmp / "bin/gh"
        gh.unlink()
        gh.write_text(
            f"""#!/bin/bash
echo "gh $*" >>"{self.tmp}/gh.log"
for a in "$@"; do
  if [[ "$a" == repos/*/actions/workflows/check.yml/runs && -f "{self.tmp}/runs.json" ]]; then
    cat "{self.tmp}/runs.json"
    [[ ! -f "{self.tmp}/runs_next.json" ]] || mv "{self.tmp}/runs_next.json" "{self.tmp}/runs.json"
    exit 0
  fi
done
echo "stand-in: no GitHub in the tests" >&2
exit 4
""",
            encoding="utf-8",
        )
        gh.chmod(0o755)
        self.env.update(HART_CI_NO_RUN_SECONDS="0", HART_CI_POLL_SECONDS="0")

    def then(self, status: str = "completed", conclusion: str | None = "success") -> None:
        runs = self.tmp / "runs.json"
        first = runs.read_text(encoding="utf-8")
        self.main_run(status, conclusion)
        runs.rename(self.tmp / "runs_next.json")
        runs.write_text(first, encoding="utf-8")

    def main_run(self, status: str = "completed", conclusion: str | None = "success") -> None:
        run = {
            "id": 999,
            "run_number": 9,
            "head_sha": self.sha,
            "head_branch": "main",
            "event": "push",
            "path": ".github/workflows/check.yml",
            "status": status,
            "conclusion": conclusion,
            "html_url": self.URL,
        }
        (self.tmp / "runs.json").write_text(json.dumps({"total_count": 1, "workflow_runs": [run]}), encoding="utf-8")

    def assert_red_stop(self, done: subprocess.CompletedProcess, conclusion: str) -> None:
        self.assertIn(
            f"STOP: main is red: the push run of .github/workflows/check.yml on main for {self.sha[:12]} "
            f"ended {conclusion} ({self.URL}). Fix forward or revert first",
            done.stderr,
        )
        self.assert_nothing_shipped(done)
        self.assertEqual([], self.calls(), "a host was asked after main was red")
        self.assertFalse((self.tmp / "tables_check.log").exists(), "the gate went on past a red main")

    def test_a_red_run_stops_a_deploy_before_any_ssh(self) -> None:
        self.hosts_ok()
        # why: the gate stops on exit 4 whatever the conclusion (CiQuestions in test_deploy_gate_functions.py), and
        # why: test_ci_pass_main_red.test_a_red_run_stops_and_names_it checks exit 4 for failure, cancelled and timed_out
        for flags in (("--pi", "--win"), ("--pi",), ("--win",)):
            with self.subTest(flags=flags):
                self.main_run(conclusion="failure")
                self.assert_red_stop(self.deploy(*flags), "failure")

    def test_the_dry_run_refuses_a_red_main_and_passes_a_green_one(self) -> None:
        """The coordinator's proof: sync_hart_package.sh --pi --win --dry-run, with nothing sent anywhere."""
        self.main_run(conclusion="failure")
        self.assert_red_stop(self.deploy("--pi", "--win", "--dry-run"), "failure")
        self.main_run(conclusion="success")
        done = self.deploy("--pi", "--win", "--dry-run")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertIn(f"main red check: main's push run for {self.sha[:12]} passed ({self.URL})", done.stdout)
        self.assertNotIn("main is red", done.stderr)
        self.assertEqual([], [c for c in self.calls() if c.startswith(("ssh ", "scp "))], self.calls())
        self.assertFalse(self.mac_installed())

    def test_a_pi_deploy_waits_for_a_pending_run_that_passes(self) -> None:
        (self.tmp / "tables_stale").touch()
        self.main_run(status="in_progress", conclusion=None)
        self.then(conclusion="success")
        done = self.deploy("--pi", "--win")
        self.assertIn(
            f"main red check: waiting for main's push run for {self.sha[:12]}: it is in_progress", done.stderr
        )
        self.assertIn(f"main red check: main's push run for {self.sha[:12]} passed ({self.URL})", done.stdout)
        self.assertIn("ran G4: ", done.stdout)
        self.assertIn("STOP: tables.xml is not what", done.stderr)

    def test_a_flag_set_during_the_wait_stops_the_deploy(self) -> None:
        self.hosts_ok()
        self.main_run(conclusion="success")
        flag = Path(self.env["HART_OPERATING_FLAG"])
        wait = self.tmp / "bin3/python3"
        wait.parent.mkdir(exist_ok=True)
        wait.write_text(
            f"""#!/bin/bash
for a in "$@"; do
  if [[ "$a" == */ci_wait.py ]]; then printf 'by=owner\\nsince=now\\nreason=test\\n' >"{flag}"; fi
done
exec "{self.tmp / "bin2/python3"}" "$@"
""",
            encoding="utf-8",
        )
        wait.chmod(0o755)
        self.env["PATH"] = f"{wait.parent}:{self.env['PATH']}"
        flag.unlink(missing_ok=True)
        done = self.deploy("--pi", "--win")
        self.assertTrue(flag.exists(), "the stand-in did not run ci_wait.py")
        self.assertIn(f"passed ({self.URL})", done.stdout)
        self.assertIn("REFUSED: the operating flag is set (by=owner", done.stderr)
        self.assertEqual(3, done.returncode, done.stderr[-2000:])
        self.assertEqual([], self.shipped(), self.calls())
        self.assertEqual([], self.calls(), "a host was asked after the flag was set")
        self.assertFalse(self.mac_installed())
        flag.unlink()

    def test_check_only_staging_and_the_mac_alone_do_not_ask(self) -> None:
        # why: --stage-only and the Mac alone are OffHostRunsDoNotAskForG4, which sees no gh call either
        self.main_run(conclusion="failure")
        self.hosts_ok()
        done = self.deploy("--pi", "--win", "--check-only")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertNotIn("main is red", done.stderr)
        self.assertFalse((self.tmp / "gh.log").exists())


if __name__ == "__main__":
    unittest.main()
