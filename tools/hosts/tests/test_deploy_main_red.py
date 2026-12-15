"""G0c of the deploy gate (tools/hosts/deploy/gate.sh, ci_pass.py --main-red): a deploy or dry run to a host stops
before any ssh when main's push run of check.yml for the commit finished red; every other case does not block.

The harness is test_deploy_gates.GateHarness: sync_hart_package.sh runs on this checkout with ssh, scp, rsync to a host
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
    root.use("tools/hosts/tests", "tools/hosts/deploy")
    from ci_pass import NOT_BLOCKING
    from test_deploy_gates import GateHarness
    from test_deploy_preflight import ROOT


class OffHostRunsDoNotAskForG4(GateHarness):
    """G4's CI pass (ci_pass.py --commit) is asked only on a real deploy to a host; the python3 stand-in logs it."""

    def test_dry_staging_and_mac_only_runs_do_not_ask_ci(self) -> None:
        """None of them asks for G4's CI pass. A dry run to a host asks only G0c's one question (is main red)."""
        for marker in ("ci_pass_skip", "tables_stale"):
            (self.tmp / marker).touch()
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

    URL = "https://github.com/lnevo/hart/actions/runs/999"

    def setUp(self) -> None:
        super().setUp()
        self.sha = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        gh = self.tmp / "bin/gh"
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
        for conclusion in ("failure", "cancelled", "timed_out"):
            for flags in (("--pi", "--win"), ("--pi",), ("--win",)):
                with self.subTest(conclusion=conclusion, flags=flags):
                    self.main_run(conclusion=conclusion)
                    self.assert_red_stop(self.deploy(*flags), conclusion)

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

    def test_a_green_run_goes_on_to_the_other_gates(self) -> None:
        (self.tmp / "tables_stale").touch()
        self.main_run(conclusion="success")
        done = self.deploy("--pi", "--win")
        self.assertIn(f"passed ({self.URL})", done.stdout)
        self.assertIn("ran G4: ", done.stdout)
        self.assertIn("STOP: tables.xml is not what", done.stderr)
        self.assert_nothing_shipped(done)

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

    def test_a_pi_deploy_waits_for_a_pending_run_and_stops_when_it_fails(self) -> None:
        self.hosts_ok()
        self.main_run(status="queued", conclusion=None)
        self.then(conclusion="failure")
        done = self.deploy("--pi")
        self.assertIn("waiting for main's push run", done.stderr)
        self.assert_red_stop(done, "failure")

    def test_a_pi_deploy_stops_when_the_wait_runs_out(self) -> None:
        self.hosts_ok()
        self.main_run(status="in_progress", conclusion=None)
        self.env["HART_CI_WAIT_MINUTES"] = "0"
        done = self.deploy("--pi", "--win")
        self.assertIn(
            f"STOP: main's push run of .github/workflows/check.yml for {self.sha[:12]} is still in_progress after "
            f"0 min ({self.URL}). Nothing was sent to any host.",
            done.stderr,
        )
        self.assert_nothing_shipped(done)
        self.assertEqual([], self.calls(), "a host was asked while main's run was still going")

    def test_a_pi_deploy_with_no_run_goes_on_after_the_grace(self) -> None:
        (self.tmp / "tables_stale").touch()
        (self.tmp / "runs.json").write_text(json.dumps({"total_count": 0, "workflow_runs": []}), encoding="utf-8")
        done = self.deploy("--pi")
        self.assertIn(
            f"main red check: no push run of check.yml on main for {self.sha[:12]} after 0 s; {NOT_BLOCKING}",
            done.stdout,
        )
        self.assertIn("ran G4: ", done.stdout)

    def test_windows_alone_and_a_dry_run_do_not_wait(self) -> None:
        (self.tmp / "tables_stale").touch()
        for status, flags in (("in_progress", ("--win",)), ("queued", ("--pi", "--win", "--dry-run"))):
            with self.subTest(status=status, flags=flags):
                self.main_run(status=status, conclusion=None)
                done = self.deploy(*flags)
                self.assertIn(f"is {status} ({self.URL}); not waiting for it, {NOT_BLOCKING}", done.stdout)
                self.assertIn("ran G4: ", done.stdout)
                self.assertIn("STOP: tables.xml is not what", done.stderr)
                self.assertNotIn("main is red", done.stderr)

    def test_every_other_case_runs_g4_as_before(self) -> None:
        """No run yet and a gh error do not block; the line says which."""
        (self.tmp / "tables_stale").touch()
        cases = {
            "no run yet": (
                {"total_count": 0, "workflow_runs": []},
                f"main red check: no push run of check.yml on main for {self.sha[:12]} after 0 s; {NOT_BLOCKING}",
            ),
            "another ending": (
                None,
                f"ended startup_failure ({self.URL}), not failure, cancelled, timed_out; {NOT_BLOCKING}",
            ),
            "gh fails": (
                "",
                "main red check: could not ask GitHub (gh api -X failed (exit 4): stand-in: no GitHub in "
                f"the tests); {NOT_BLOCKING}",
            ),
        }
        for name, (reply, text) in cases.items():
            with self.subTest(case=name):
                (self.tmp / "runs.json").unlink(missing_ok=True)
                if reply is None:
                    self.main_run(conclusion="startup_failure")
                elif reply:
                    (self.tmp / "runs.json").write_text(json.dumps(reply), encoding="utf-8")
                done = self.deploy("--pi", "--win")
                self.assertIn(text, done.stdout)
                self.assertIn("ran G4: ", done.stdout)
                self.assertIn("STOP: tables.xml is not what", done.stderr)
                self.assertNotIn("main is red", done.stderr)
                self.assertNotIn("Traceback", done.stdout + done.stderr)

    def crash_check(self, rc: int, stdout: str = "") -> None:
        """ci_pass.py --main-red dies before it can print its line (an import error): it prints `stdout`, a
        traceback on stderr, and exits `rc`."""
        crash = self.tmp / "bin3/python3"
        crash.parent.mkdir(exist_ok=True)
        crash.write_text(
            f"""#!/bin/bash
for a in "$@"; do
  if [[ "$a" == --main-red || "$a" == */ci_wait.py ]]; then printf '%s' '{stdout}'; echo "Traceback (stand-in): ImportError" >&2; exit {rc}; fi
done
exec "{self.tmp / "bin2/python3"}" "$@"
""",
            encoding="utf-8",
        )
        crash.chmod(0o755)
        self.env["PATH"] = f"{crash.parent}:{self.env['PATH']}"

    def test_a_crash_of_the_check_does_not_block_and_says_so(self) -> None:
        """A crash before ci_pass.py's own handler (no line, or another exit than 0 and 4) leaves the deploy going on
        to G4, and the gate prints the not-blocking line the script could not."""
        (self.tmp / "tables_stale").touch()
        self.main_run(conclusion="failure")
        cases = [(rc, out, flags) for rc, out in ((1, ""), (0, ""), (1, "half a line")) for flags in ("--pi", "--win")]
        for rc, stdout, flags in cases:
            with self.subTest(rc=rc, stdout=stdout, flags=flags):
                self.crash_check(rc, stdout)
                done = self.deploy(flags)
                self.assertIn("Traceback (stand-in): ImportError", done.stderr)
                check = "ci_wait.py" if flags == "--pi" else "ci_pass.py --main-red"
                self.assertIn(
                    f"main red check: {check} exited {rc} without its verdict (see any error above); {NOT_BLOCKING}",
                    done.stdout,
                )
                self.assertNotIn("main is red", done.stderr)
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
        for flags in (("--pi",), ("--pi", "--win")):
            with self.subTest(flags=flags):
                flag.unlink(missing_ok=True)
                done = self.deploy(*flags)
                self.assertTrue(flag.exists(), "the stand-in did not run ci_wait.py")
                self.assertIn(f"passed ({self.URL})", done.stdout)
                self.assertIn("REFUSED: the operating flag is set (by=owner", done.stderr)
                self.assertEqual(3, done.returncode, done.stderr[-2000:])  # operating.sh guard's exit
                self.assertEqual([], self.shipped(), self.calls())
                self.assertEqual([], self.calls(), "a host was asked after the flag was set")
                self.assertFalse(self.mac_installed())
        flag.unlink()

    def test_check_only_staging_and_the_mac_alone_do_not_ask(self) -> None:
        self.main_run(conclusion="failure")
        self.hosts_ok()
        for flags in (
            ("--pi", "--win", "--check-only"),
            ("--pi", "--win", "--stage-only", str(self.tmp / "stage")),
            (),
        ):
            with self.subTest(flags=flags):
                done = self.deploy(*flags)
                self.assertEqual(0, done.returncode, done.stderr[-2000:])
                self.assertNotIn("main is red", done.stderr)
                self.assertFalse((self.tmp / "gh.log").exists())


if __name__ == "__main__":
    unittest.main()
