from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from deploy_gates_harness import (
    HOOK,
    OPERATING,
    PI,
    REDEPLOY,
    ROOT,
    WIN,
    WIN_PROBE,
    GateHarness,
    is_read_only,
)
from deploy_harness import SYNC, shared_run
from stage_harness import stage_env


def dry_run_pi_and_win(h: GateHarness) -> subprocess.CompletedProcess:
    h.hosts_ok()
    return h.deploy("--pi", "--win", "--dry-run")


def pi_alone(h: GateHarness) -> subprocess.CompletedProcess:
    h.hosts_ok()
    return h.deploy("--pi")


def pi_and_win_logging_each_quit(h: GateHarness) -> subprocess.CompletedProcess:
    # why: the quit stand-in notes whether the Mac install had run; the run is the same as with the plain stand-in
    h.hosts_ok()
    stub = h.tmp / "quit_order.sh"
    stamp = h.tmp / "home/JMRI_UserFiles/cats/deploy_stamp.txt"
    stub.write_text(f'[ -e "{stamp}" ] && m=after || m=before; echo "quit mac-$m $*" >>"{h.tmp}/quit.log"\n')
    h.env["HART_AUTOPULL_QUIT"] = str(stub)
    return h.deploy("--pi", "--win")


def gated_ship_pi(h: StepsRunAlone) -> subprocess.CompletedProcess:
    h.hosts_ok()
    return h.step("ship_pi.sh", h.staged("pi"), HART_GATED="1")


class WhatShipsWhere(GateHarness):
    """The ship steps: each flag alone ships one, no flag is the Mac only. --pi --win is LiveCheckoutRuns."""

    small = True

    def setUp(self) -> None:
        super().setUp()
        self.hosts_ok()

    def pi_pushes(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("rsync ")]

    def pi_applies(self) -> list[str]:
        return [c for c in self.calls() if "apply_hart_package_local.sh" in c]

    def win_applies(self) -> list[str]:
        return [c for c in self.calls() if "apply_hart_package_local.ps1" in c]

    def scps(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("scp ")]

    def stages(self) -> list[str]:
        log = self.tmp / "builds.log"
        return log.read_text().splitlines() if log.exists() else []

    def test_all_is_pi_and_win(self) -> None:
        done = self.deploy("--all")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertIn("Pi deploy done.", done.stdout)
        self.assertIn("Windows deploy done.", done.stdout)

    def test_pi_alone_ships_only_the_pi(self) -> None:
        done = self.adopt(shared_run(pi_alone, GateHarness))
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertEqual(["stage pi=1 win=0"], self.stages())
        self.assertEqual(1, len(self.pi_pushes()))
        self.assertEqual(1, len(self.pi_applies()))
        self.assertFalse(any(WIN in c for c in self.calls()), self.calls())
        self.assertEqual([], self.scps())
        self.assertEqual([], self.ship_log(), "a Windows tarball was made for a Pi-only deploy")
        self.assertNotIn("Windows", done.stdout)
        self.assertTrue(self.mac_installed(), "a host flag also installs on the Mac")

    def test_win_alone_ships_only_windows(self) -> None:
        done = self.deploy("--win")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertEqual(["stage pi=0 win=1"], self.stages())
        self.assertFalse(any(PI in c for c in self.calls()), self.calls())
        self.assertEqual([], self.pi_pushes())
        self.assertEqual(1, len(self.scps()))
        self.assertEqual(1, len(self.win_applies()))
        self.assertNotIn("Pi deploy", done.stdout)
        self.assertTrue(self.mac_installed())

    def test_no_flag_is_the_mac_only(self) -> None:
        done = self.deploy()
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertEqual([], self.calls(), "a Mac-only deploy reached for a host")
        self.assertEqual([], self.ship_log())
        self.assertTrue(self.mac_installed())
        self.assertIn("deploy stamp ->", done.stdout)

    def test_dry_run_installs_and_sends_nothing(self) -> None:
        done = self.adopt(shared_run(dry_run_pi_and_win, GateHarness))
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertFalse(self.mac_installed())
        self.assertEqual(1, len(self.stages()), "the package was built more than once")
        # the only network call is rsync -n (statistics, no copy); no apply, no scp
        self.assertEqual(1, len(self.pi_pushes()), self.calls())
        self.assertTrue(all(" -n " in c for c in self.pi_pushes()), self.pi_pushes())
        self.assertEqual([], self.scps())
        self.assertEqual([], self.pi_applies() + self.win_applies())
        self.assertEqual([], [c for c in self.calls() if c.startswith("ssh ")])

    def test_a_jmri_the_quit_cannot_reach_stops_before_the_mac_and_every_host(self) -> None:
        (self.tmp / "fail_quit").write_text("2", encoding="utf-8")
        done = self.deploy("--pi", "--win")
        self.assertIn("STOP: JMRI on the Pi is still running", done.stderr)
        self.assertEqual(["quit --for-deploy"], self.autopull_log())
        self.assert_nothing_shipped(done)

    def test_a_layout_in_use_quit_stops_the_entry_point_before_the_mac_with_exit_3(self) -> None:
        (self.tmp / "fail_quit").write_text("3", encoding="utf-8")
        done = self.deploy("--pi", "--win")
        self.assertEqual(3, done.returncode, done.stderr[-2000:])
        self.assertEqual(["quit --for-deploy"], self.autopull_log())
        self.assertEqual([], self.shipped(), self.calls())
        self.assertFalse(self.mac_installed(), "the Mac install ran")

    def test_discarding_pi_changes_makes_the_entry_point_ask_for_no_quit(self) -> None:
        self.hosts_ok()
        self.env["HART_DISCARD_PI_CHANGES"] = "1"
        done = self.deploy("--pi", "--win")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertEqual([], self.autopull_log())

    def test_a_dry_run_makes_no_quit_call(self) -> None:
        done = self.adopt(shared_run(dry_run_pi_and_win, GateHarness))
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertEqual([], self.autopull_log())

    def test_a_quit_jmri_goes_on_quit_by_the_entry_point_before_the_mac_and_again_by_ship_pi(self) -> None:
        done = self.adopt(shared_run(pi_and_win_logging_each_quit, GateHarness))
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertIn("Windows deploy done.", done.stdout)
        quits = (self.tmp / "quit.log").read_text().splitlines()
        self.assertEqual(["quit mac-before --for-deploy", "quit mac-after --for-deploy"], quits)

    def test_a_pi_failure_stops_before_windows(self) -> None:
        (self.tmp / "pi_ok").unlink()
        done = self.deploy("--pi", "--win")
        self.assertNotEqual(0, done.returncode)
        self.assertFalse(any(WIN in c and not is_read_only(c) for c in self.calls()), self.calls())
        self.assertEqual([], self.ship_log())


class LiveCheckoutRuns(GateHarness):
    # why: the two end-to-end runs on the live checkout; every other deploy test runs in the small tree
    small = False

    def setUp(self) -> None:
        super().setUp()
        self.hosts_ok()

    def pi_applies(self) -> list[str]:
        return [c for c in self.calls() if "apply_hart_package_local.sh" in c]

    def win_applies(self) -> list[str]:
        return [c for c in self.calls() if "apply_hart_package_local.ps1" in c]

    def scps(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("scp ")]

    def pi_pushes(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("rsync ")]

    def test_a_stale_tables_run_is_refused_with_nothing_shipped(self) -> None:
        (self.tmp / "tables_stale").touch()
        done = self.deploy("--pi", "--win")
        self.assertIn("STOP: tables.xml is not what jmri/build/schematic/build_tables.py writes", done.stderr)
        self.assert_nothing_shipped(done)

    def test_pi_and_win_ship_both_pi_first_after_the_mac(self) -> None:
        self.env.pop("HART_STAGE_REUSE")
        done = self.deploy("--pi", "--win")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        builds = (self.tmp / "builds.log").read_text().splitlines()
        self.assertEqual(1, len(builds), "the package was built more than once")
        self.assertEqual(1, len(self.pi_pushes()), self.calls())
        self.assertEqual(1, len(self.pi_applies()), self.calls())
        self.assertEqual(1, len(self.scps()), self.calls())
        self.assertEqual(1, len(self.win_applies()), self.calls())
        self.assertEqual(1, len(self.ship_log()), "one tarball for Windows")
        self.assertTrue(self.mac_installed())
        self.assertEqual(
            ["mac-after", "mac-after"], self.host_calls_after_mac(), "a remote host was touched before the Mac install"
        )
        calls = self.calls()
        first_win_step = next(i for i, c in enumerate(calls) if WIN in c and not is_read_only(c))
        self.assertLess(calls.index(self.pi_applies()[0]), first_win_step, "Windows came before the Pi's apply")
        self.assertLess(done.stdout.index("Deploy → Pi"), done.stdout.index("Deploy → Windows"))
        self.assertTrue(done.stdout.rstrip().endswith("DONE"), done.stdout[-300:])
        # each host runs the apply step its package carries, into the user files stage_env names; the tarball is in TMPDIR
        pi, win = self.pi_applies()[0], self.win_applies()[0]
        self.assertRegex(
            pi,
            r" HART=/tmp/hart-deploy\.fake JMRI_USERFILES='/srv/fake-pi/JMRI_UserFiles' .* "
            r"bash /tmp/hart-deploy\.fake/cats/scripts/pi/apply_hart_package_local\.sh$",
        )
        self.assertIn(
            '-File "C:\\Temp\\hart-deploy-fake\\cats\\scripts\\windows\\apply_hart_package_local.ps1" '
            '-Hart "C:\\Temp\\hart-deploy-fake"',
            win,
        )
        self.assertTrue(win.endswith('-UserFiles "X:/fake-win/JMRI_UserFiles"'), win)
        self.assertIn(f" {self.scratch}/hart-pkg.", self.scps()[0])
        self.assertEqual([], sorted(p.name for p in self.scratch.iterdir()))


class RealMacInstall(GateHarness):
    """The Mac install by the real ship_mac.sh (the live checkout, HOME and JMRI_HOME in the test's folder): the one
    place a replaced Store is shown to be kept first. It is the Mac-only run; the two host runs are LiveCheckoutRuns."""

    small = False

    def setUp(self) -> None:
        super().setUp()
        self.hosts_ok()

    def mac_store(self) -> Path:
        uf = self.tmp / "home/JMRI_UserFiles"
        uf.mkdir(parents=True)
        (uf / "tables.xml").write_text("<!-- a Store the owner saved -->\n", encoding="utf-8")
        (uf / ".tables_deployed.sha256").write_text("0" * 64 + "\n", encoding="utf-8")
        return uf

    def mac_files(self) -> list[str]:
        home = self.tmp / "home"
        return sorted(str(p.relative_to(home)) for p in home.rglob("*")) if home.exists() else []

    def test_an_overridden_mac_store_is_kept_before_it_is_replaced(self) -> None:
        uf = self.mac_store()
        self.env["HART_OVERWRITE_PROFILE_TABLES"] = "1"
        done = self.deploy()
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertNotIn("a Store the owner saved", (uf / "tables.xml").read_text(encoding="utf-8"))
        [kept] = (uf / "backups/tables").glob("pre_deploy_*.xml")
        self.assertEqual("<!-- a Store the owner saved -->\n", kept.read_text(encoding="utf-8"))


class EveryCheckRunsBeforeAnythingShips(GateHarness):
    """The four gates that used to run after shipping had started (the Mac Store check, staging, Windows' scp, tar
    and temp folder, the operating flag) now run in the gate step: a failure leaves the Mac, the Pi and Windows as
    they were."""

    small = True

    def mac_store(self) -> Path:
        uf = self.tmp / "home/JMRI_UserFiles"
        uf.mkdir(parents=True)
        (uf / "tables.xml").write_text("<!-- a Store the owner saved -->\n", encoding="utf-8")
        (uf / ".tables_deployed.sha256").write_text("0" * 64 + "\n", encoding="utf-8")
        return uf

    def mac_files(self) -> list[str]:
        home = self.tmp / "home"
        return sorted(str(p.relative_to(home)) for p in home.rglob("*")) if home.exists() else []

    def test_a_mac_store_stops_before_the_mac_install_begins(self) -> None:
        uf = self.mac_store()
        done = self.deploy("--pi", "--win")
        self.assertIn(f"STOP: {uf}/tables.xml changed since the last deploy (a PanelPro Store)", done.stderr)
        self.assert_nothing_shipped(done)
        self.assertEqual("<!-- a Store the owner saved -->\n", (uf / "tables.xml").read_text())
        self.assertEqual(
            ["JMRI_UserFiles", "JMRI_UserFiles/.tables_deployed.sha256", "JMRI_UserFiles/tables.xml"],
            self.mac_files(),
            "the Mac install began before the Store check",
        )
        # the hosts are still asked first: both no-ops and the Pi's unpulled check ran before the Mac gate
        self.assertTrue(any(" bash -s -- '" in c for c in self.calls()), self.calls())

    def test_the_mac_store_gate_stops_a_mac_only_run_too(self) -> None:
        self.mac_store()
        done = self.deploy()
        self.assertEqual(1, done.returncode)
        self.assertIn("a PanelPro Store", done.stderr)
        self.assertEqual(3, len(self.mac_files()))

    def test_a_staging_failure_stops_before_the_mac_install(self) -> None:
        (self.tmp / "fail_stage").touch()
        self.env.pop("HART_STAGE_REUSE", None)  # why: on the reuse path stage.sh never sees fail_stage
        done = self.deploy("--pi", "--win")
        self.assertIn("stand-in: staging failed", done.stderr)
        self.assert_nothing_shipped(done)
        self.assertFalse((self.tmp / "ship_mac.log").exists(), "the Mac install began")
        self.assertEqual([], self.mac_files(), "the Mac install ran before the package was known to build")

    def test_a_windows_failure_stops_before_the_pi_is_touched(self) -> None:
        (self.tmp / "pi_ok").touch()  # the Pi would take the package; Windows fails the probe
        (self.tmp / "win_probe_fails").touch()
        done = self.deploy("--pi", "--win")
        self.assertEqual(1, done.returncode, done.stderr[-2000:])
        self.assertIn("STOP: Windows", done.stderr)
        self.assert_nothing_shipped(done)
        self.assertNotIn("Pi deploy done.", done.stdout)
        self.assertNotIn("The Pi has this deploy", done.stderr)
        self.assertEqual([], self.mac_files())

    def test_windows_without_tar_stops_before_anything_ships(self) -> None:
        self.hosts_ok()
        (self.tmp / "win_no_tar").touch()
        done = self.deploy("--pi", "--win")
        self.assertEqual(1, done.returncode, done.stderr[-2000:])
        self.assertIn("STOP: Windows", done.stderr)
        self.assertIn("tar", done.stderr)
        self.assert_nothing_shipped(done)
        self.assertEqual([], self.mac_files())

    def test_the_windows_probe_is_not_asked_of_a_pi_only_deploy(self) -> None:
        done = self.adopt(shared_run(pi_alone, GateHarness))
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertFalse(any(WIN in c for c in self.calls()), self.calls())

    def test_a_passing_run_probes_windows_once_then_ships_in_order(self) -> None:
        done = self.adopt(shared_run(pi_and_win_logging_each_quit, GateHarness))
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        calls = self.calls()
        probes = [i for i, c in enumerate(calls) if WIN_PROBE in c]
        self.assertEqual(1, len(probes), calls)
        first_pi_ship = next(i for i, c in enumerate(calls) if c.startswith("rsync "))
        self.assertLess(probes[0], first_pi_ship, "the Windows probe came after the Pi was shipped")
        self.assertLess(done.stdout.index("deploy stamp ->"), done.stdout.index("Deploy → Pi"))


class StepsRunAlone(GateHarness):
    """A step run on its own is as careful as the gate: ship_pi.sh and ship_win.sh repeat the host checks unless the
    entry point exported HART_GATED=1 after gate.sh passed; every changing step refuses first; the package is built
    once per run; what a step does comes from its flags, never from DO_PI, DO_WIN or DRY_RUN in the environment."""

    small = True

    def step(self, script: str, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(self.tree / "tools/hosts/deploy" / script), *args],
            cwd=self.tree,
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=300,
        )

    def staged(self, host: str) -> str:
        folder = self.tmp / "staged" / host
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "tables.xml").write_text("<x/>\n", encoding="utf-8")
        return str(folder)

    def test_ship_pi_alone_repeats_the_unpulled_check(self) -> None:
        self.hosts_ok()
        self.unpulled("ops")
        done = self.step("ship_pi.sh", self.staged("pi"))
        self.assertEqual(1, done.returncode, done.stderr[-1500:])
        self.assertIn("brought the Pi's Operations session into", done.stderr)
        self.assertEqual([], self.shipped(), self.calls())

    def test_ship_pi_alone_asks_the_pi_to_answer_first(self) -> None:
        self.hosts_ok()
        self.down(PI)
        done = self.step("ship_pi.sh", self.staged("pi"))
        self.assertEqual(1, done.returncode, done.stderr[-1500:])
        self.assertIn("STOP: cannot reach the Pi", done.stderr)
        self.assertEqual([], [c for c in self.calls() if c.startswith("rsync ")])

    def test_ship_pi_after_the_gate_asks_again_only_right_before_the_apply(self) -> None:
        done = self.adopt(shared_run(gated_ship_pi, StepsRunAlone))
        self.assertEqual(0, done.returncode, done.stderr[-1500:])
        calls = self.calls()
        asks = [i for i, c in enumerate(calls) if " bash -s -- '" in c]
        self.assertEqual(1, len(asks), calls)
        self.assertFalse(any(c.endswith(f"{PI} true") for c in calls), calls)
        self.assertLess(next(i for i, c in enumerate(calls) if c.startswith("rsync ")), asks[0])
        self.assertLess(asks[0], next(i for i, c in enumerate(calls) if "apply_hart_package_local.sh" in c))

    def test_ship_pi_stops_before_the_apply_when_the_pi_changed_after_the_gate(self) -> None:
        self.hosts_ok()
        self.unpulled("ops")
        done = self.step("ship_pi.sh", self.staged("pi"), HART_GATED="1")
        self.assertEqual(1, done.returncode, done.stderr[-1500:])
        self.assertIn("brought the Pi's Operations session into", done.stderr)
        self.assertEqual([], [c for c in self.calls() if "apply_hart_package_local.sh" in c], self.calls())
        self.assertTrue(any("rm -rf '/tmp/hart-deploy" in c for c in self.calls()), "the unapplied drop was left")

    def test_ship_pi_quits_jmri_then_checks_once_then_applies(self) -> None:
        done = self.adopt(shared_run(gated_ship_pi, StepsRunAlone))
        self.assertEqual(0, done.returncode, done.stderr[-1500:])
        self.assertEqual(["quit --for-deploy"], self.autopull_log())
        calls = self.calls()
        asks = [i for i, c in enumerate(calls) if " bash -s -- '" in c]
        self.assertEqual(1, len(asks), calls)
        self.assertLess(next(i for i, c in enumerate(calls) if c.startswith("rsync ")), asks[0])
        self.assertLess(asks[0], next(i for i, c in enumerate(calls) if "apply_hart_package_local.sh" in c))

    def test_ship_pi_sends_nothing_when_jmri_will_not_quit(self) -> None:
        self.hosts_ok()
        (self.tmp / "fail_quit").touch()
        done = self.step("ship_pi.sh", self.staged("pi"), HART_GATED="1")
        self.assertEqual(1, done.returncode, done.stderr[-1500:])
        self.assertIn("STOP: could not quit JMRI on the Pi", done.stderr)
        self.assertEqual([], self.shipped(), self.calls())

    def test_ship_pi_stops_when_the_quit_cannot_reach_jmri(self) -> None:
        # why: exit 2 leaves JMRI running, and a save after the Pi's check would be replaced or lost (R1)
        self.hosts_ok()
        (self.tmp / "fail_quit").write_text("2", encoding="utf-8")
        done = self.step("ship_pi.sh", self.staged("pi"), HART_GATED="1")
        self.assertEqual(1, done.returncode, done.stderr[-1500:])
        self.assertIn("STOP: JMRI on the Pi is still running", done.stderr)
        self.assertIn("HART_DISCARD_PI_CHANGES=1", done.stderr)
        self.assertNotIn("Deploy →", done.stdout)
        self.assertEqual([], self.shipped(), self.calls())

    def test_ship_pi_keeps_the_layout_in_use_exit_when_the_quit_refuses_for_it(self) -> None:
        self.hosts_ok()
        (self.tmp / "fail_quit").write_text("3", encoding="utf-8")
        done = self.step("ship_pi.sh", self.staged("pi"), HART_GATED="1")
        self.assertEqual(3, done.returncode, done.stderr[-1500:])
        self.assertEqual([], self.shipped(), self.calls())

    def test_ship_pi_discarding_changes_does_not_quit_or_pull(self) -> None:
        self.hosts_ok()
        self.unpulled("ops")
        done = self.step("ship_pi.sh", self.staged("pi"), HART_GATED="1", HART_DISCARD_PI_CHANGES="1")
        self.assertEqual(0, done.returncode, done.stderr[-1500:])
        self.assertEqual([], self.autopull_log())

    def test_ship_pi_applies_nothing_when_the_flag_is_set_before_the_apply(self) -> None:
        self.hosts_ok()
        flag = self.tmp / "operating"
        flag.write_text("by=owner\ntask=\nsince=now\nlayout_off=no\nreason=x\n", encoding="utf-8")
        done = self.step("ship_pi.sh", self.staged("pi"), HART_GATED="1", HART_OPERATING_FLAG=str(flag))
        self.assertEqual(3, done.returncode, done.stderr[-1500:])
        calls = self.calls()
        self.assertTrue(any(c.startswith("rsync ") for c in calls), calls)
        self.assertEqual([], [c for c in calls if "apply_hart_package_local.sh" in c], calls)
        self.assertTrue(any("rm -rf '/tmp/hart-deploy" in c for c in calls), "the unapplied drop was left")

    def test_ship_win_alone_repeats_the_ssh_and_package_checks(self) -> None:
        self.hosts_ok()
        self.down(WIN)
        done = self.step("ship_win.sh", self.staged("win"))
        self.assertIn("STOP: cannot reach Windows", done.stderr)
        self.assertEqual(1, done.returncode)
        self.down()
        (self.tmp / "win_no_tar").touch()
        done = self.step("ship_win.sh", self.staged("win"))
        self.assertIn("STOP: Windows", done.stderr)
        self.assertEqual(1, done.returncode)
        self.assertEqual([], self.ship_log(), "a tarball was made")

    def test_ship_win_after_the_gate_does_not_ask_again(self) -> None:
        self.hosts_ok()
        done = self.step("ship_win.sh", self.staged("win"), HART_GATED="1")
        self.assertEqual(0, done.returncode, done.stderr[-1500:])
        self.assertFalse(any(WIN in c and ("exit 0" in c or WIN_PROBE in c) for c in self.calls()), self.calls())

    def test_ship_mac_alone_refuses_hart_tables(self) -> None:
        done = self.step("ship_mac.sh", HART_TABLES="/nowhere/tables.xml")
        self.assertEqual(1, done.returncode)
        self.assertIn("HART_TABLES is set", done.stderr)
        self.assertFalse((self.tmp / "home").exists(), "the Mac install began")

    def test_every_changing_step_refuses_hart_tables(self) -> None:
        for script, args in (("ship_pi.sh", ("PI",)), ("ship_win.sh", ("WIN",)), ("gate.sh", ())):
            with self.subTest(script=script):
                argv = [self.staged(a.lower()) for a in args]
                done = self.step(script, *argv, HART_TABLES="/nowhere/tables.xml")
                self.assertEqual(1, done.returncode)
                self.assertIn("HART_TABLES is set", done.stderr)
        self.assertEqual([], self.calls())

    def test_stage_only_asks_for_no_scp_and_no_ssh(self) -> None:
        done = self.deploy("--win", "--stage-only", str(self.tmp / "stage"))
        self.assertEqual(0, done.returncode, done.stderr[-1500:])
        self.assertEqual([], self.calls())

    def test_an_exported_dry_run_or_host_flag_changes_nothing(self) -> None:
        self.hosts_ok()
        done = self.step("gate.sh", "--pi", DRY_RUN="1")
        self.assertEqual(0, done.returncode, done.stderr[-1500:])
        self.assertTrue(any(c.endswith(f"{PI} true") for c in self.calls()), "the gate took the exported DRY_RUN")
        (self.tmp / "network.log").unlink()
        done = self.step("gate.sh", DO_PI="1", DO_WIN="1")
        self.assertEqual(0, done.returncode, done.stderr[-1500:])
        self.assertEqual([], self.calls(), "the gate took the exported DO_PI and DO_WIN")


class OperatingFlagRefusal(unittest.TestCase):
    """Two guards: the main guard hook refuses an agent's command, and sync_hart_package.sh and redeploy_commit.sh
    refuse a real deploy to the Pi or Windows themselves, so one run from a terminal stops too (R74).
    A ship step split out under another name stays open to a host while the flag is set until the hook names it."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.flag = Path(tmp.name) / "operating"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("HART_", "CLAUDE_"))}
        # git only on PATH: no ssh, no MQTT tool can run from here
        self.env.update(HART_OPERATING_FLAG=str(self.flag), PATH="/usr/bin:/bin")

    def operating(self, *args: str) -> None:
        subprocess.run(["bash", str(OPERATING), *args], env=self.env, check=True, capture_output=True)

    def hook(self, command: str) -> subprocess.CompletedProcess:
        payload = json.dumps({"tool_input": {"command": command}, "cwd": str(ROOT)})
        return subprocess.run(
            [sys.executable, str(HOOK)], input=payload, env=self.env, capture_output=True, text=True, timeout=60
        )

    def deploy(self, script: Path, *args: str, **extra: str) -> subprocess.CompletedProcess:
        """Run a deploy script as the staging tests do (stage_env: hosts that cannot resolve, ssh and scp stubs that log
        to network.log and fail, no autopull), with a temporary HOME and this test's flag file. Nothing reaches a host."""
        tmp = Path(tempfile.mkdtemp(dir=self.flag.parent))
        env = dict(stage_env(tmp), HOME=str(tmp), HART_OPERATING_FLAG=str(self.flag), HART_EVENTS_DIR="off", **extra)
        self.network_log = tmp / "network.log"
        return subprocess.run(
            ["bash", str(script), *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300
        )

    def test_the_deploy_scripts_refuse_a_host_while_the_flag_is_set(self) -> None:
        self.operating("on", "ops session")
        for script, args in (
            (SYNC, ("--pi",)),
            (SYNC, ("--win",)),
            (SYNC, ("--all",)),
            (REDEPLOY, ("HEAD", "--pi")),
            (REDEPLOY, ("HEAD", "--pi", "--win")),
        ):
            with self.subTest(script=script.name, args=args):
                done = self.deploy(script, *args)
                self.assertEqual(3, done.returncode, done.stdout + done.stderr)
                self.assertIn("the operating flag is set", done.stderr)
                self.assertIn("ops session", done.stderr)
                self.assertFalse(self.network_log.exists(), "the refusal comes before any host is asked")

    def test_the_owner_override_and_the_read_only_runs_pass_the_flag(self) -> None:
        """HART_DEPLOY_WHILE_OPERATING=1, --dry-run and --check-only get past the flag; they stop later, at the stub
        ssh or another gate, never at the flag's refusal, and never reach a real host (stage_env)."""
        self.operating("on", "ops session")
        for script, args, extra in (
            (SYNC, ("--pi",), {"HART_DEPLOY_WHILE_OPERATING": "1"}),
            (SYNC, ("--pi", "--dry-run"), {}),
            (SYNC, ("--check-only", "--pi"), {}),
            (REDEPLOY, ("HEAD", "--pi", "--dry-run"), {}),
        ):
            with self.subTest(script=script.name, args=args, extra=extra):
                done = self.deploy(script, *args, **extra)
                self.assertNotIn("REFUSED: the operating flag", done.stderr)
                self.assertNotEqual(
                    0, done.returncode, "a stub host cannot take a deploy: " + done.stdout + done.stderr
                )

    def test_deploys_to_a_host_are_refused_while_the_flag_is_set(self) -> None:
        self.operating("on", "ops session")
        for command in (
            "./tools/hosts/sync_hart_package.sh --pi --win",
            "tools/hosts/sync_hart_package.sh --pi",
            "./tools/hosts/sync_hart_package.sh --win",
            "./tools/hosts/sync_hart_package.sh --all",
            "make deploy-layout",
            'make redeploy COMMIT=abc HOSTS="--pi --win"',
        ):
            with self.subTest(command=command):
                done = self.hook(command)
                self.assertEqual(2, done.returncode, done.stdout + done.stderr)
                self.assertIn("the Yardmaster flag is set", done.stderr)
                self.assertIn("a deploy to the Pi or Windows", done.stderr)

    def test_the_split_deploy_scripts_are_refused_while_the_flag_is_set(self) -> None:
        """tools/hosts/deploy/: the ship steps for a host and the gate with a host flag name a host, whatever runs
        them. The Mac step, staging and a gate for the Mac stay open."""
        self.operating("on", "ops session")
        for command in (
            "./tools/hosts/deploy/ship_pi.sh /tmp/stage/pi",
            "bash tools/hosts/deploy/ship_win.sh /tmp/stage/win",
            "tools/hosts/deploy/ship_pi.sh --dry-run /tmp/stage/pi",
            "./tools/hosts/deploy/gate.sh --pi --win",
            "bash tools/hosts/deploy/gate.sh --win --dry-run",
            "cd tools/hosts/deploy && ./ship_win.sh /tmp/stage/win",
        ):
            with self.subTest(command=command):
                done = self.hook(command)
                self.assertEqual(2, done.returncode, done.stdout + done.stderr)
                self.assertIn("the Yardmaster flag is set", done.stderr)
        for command in (
            "./tools/hosts/deploy/ship_mac.sh",
            "./tools/hosts/deploy/stage.sh --pi --win /tmp/stage",
            "./tools/hosts/deploy/gate.sh",
            "./tools/hosts/deploy/gate.sh --mac --dry-run",
        ):
            with self.subTest(command=command):
                done = self.hook(command)
                self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_the_mac_only_deploy_stays_open_while_the_flag_is_set(self) -> None:
        self.operating("on", "ops session")
        done = self.hook("./tools/hosts/sync_hart_package.sh")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_deploys_are_open_when_the_flag_is_clear(self) -> None:
        done = self.hook("./tools/hosts/sync_hart_package.sh --pi --win")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
