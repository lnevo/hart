"""The order of gates and ship steps of the deploy (tools/hosts/sync_hart_package.sh and the steps in tools/hosts/deploy/).

WHY: a failed gate must leave every host and the Mac as they were, and a one-host retry must not repeat the whole
run. The deploy was one script that checked while it shipped; it is now a gate step, one staging step and one ship
step per host. These tests pin the order and that nothing ships before every check has passed.

MAP, in the order it runs (entry point = tools/hosts/sync_hart_package.sh):

  Entry point    reads the flags (--pi --win --all --dry-run --stage-only --check-only ...), --stage-only needs an
                 empty folder and sets DRY_RUN=1, takes the stamp facts once, opens the ssh sockets (a folder of
                 sockets, closed by its EXIT trap), then runs the steps below.

  gate.sh        nothing is sent or installed by any of it
    G0           refuse_hart_tables, refuse_unrestored_profile, the live
                 paths list (not for --check-only/--dry-run)                     needs: env, local files, python3
    G0b, G0c     the commit is origin/main (check_on_main); main's push run for it is not red (ci_pass.py
                 --main-red; a dry run asks too)                                 needs: git, gh
    G1           preflight_hosts: one ssh no-op to each host named               needs: ssh (skipped by --dry-run, --stage-only)
    G2           the Pi's unpulled check (Operations Pro files, Store); pi_stop starts PanelPro again; only with
                 --pi; HART_DISCARD_PI_CHANGES=1 skips it. --check-only stops after it.
    G3           audit_panel_contracts.py --strict (skipped like G4 on CI pass)  needs: schematic-maps plugin
    G4           build_tables.py --check (not on a redeploy, nor on a real host deploy that CI's full pass
                 covers: ci_pass.py); exit 3/2/other
    G5           disable_digicon_sml_in_tables.py --check
    G6           the Mac's own Store check ("tables.xml changed since the last deploy (a PanelPro Store)"), for a run
                 that installs on the Mac (was inside the Mac install, after it had begun)
    G7           a trial staging into a folder that is thrown away: the package builds (was after the Mac install)
    G8           Windows can take the package: scp and tar and a temp file here, a temp folder and tar there through
                 one read-only ssh probe (was after the Pi step was done)
  stage.sh       builds DIR/pi and DIR/win once                                  needs: local files, rsync, python3
  ship_mac.sh    the Mac install (web override, tables, ops, panels, CTC icons, jython, stamp); with any host flag,
                 and with no flag at all (the Mac only)
  ship_pi.sh     ssh mktemp, rsync, ssh apply, restart check
  ship_win.sh    the Windows step: tarball, ssh mktemp, scp, ssh unpack, ssh apply, ssh cleanup

THE OPERATING FLAG is not in the scripts: .claude/hooks/main_guard.py refuses a command whose program is
sync_hart_package.sh or redeploy_commit.sh with --pi/--win/--all, gate.sh with --pi/--win, ship_pi.sh or ship_win.sh,
or a make deploy target. A new step name is not covered until the hook's program list names it.

Everything below runs with ssh, scp, rsync-to-a-host and tar as recorders on PATH (the hosts are example.invalid
names) and a temporary HOME; nothing reaches a host, and nothing publishes MQTT.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deploy_gates_harness import (
    ROOT,
    WIN,
    GateHarness,
    add_worktree,
    git_env,
    git_in,
    throwaway_repo,
)
from deploy_harness import shared_run

sys.path.insert(0, str(ROOT / "tools/hartlib/src"))


def stale_tables(h: GateHarness) -> subprocess.CompletedProcess:
    (h.tmp / "tables_stale").touch()
    return h.deploy("--pi", "--win")


def ci_pass_with_every_skipped_gate_failing(h: GateHarness) -> subprocess.CompletedProcess:
    for marker in ("ci_pass_skip", "tables_stale", "fail_audit", "digicon_enabled"):
        (h.tmp / marker).touch()
    return h.deploy("--pi", "--win")


def pi_store_and_stale_tables(h: GateHarness) -> subprocess.CompletedProcess:
    (h.tmp / "tables_stale").touch()
    h.unpulled("tables")
    return h.deploy("--pi", "--win")


def pi_store_pull_fails(h: GateHarness) -> subprocess.CompletedProcess:
    (h.tmp / "fail_tables").touch()
    h.unpulled("tables")
    return h.deploy("--pi")


def pi_operations_changed(h: GateHarness) -> subprocess.CompletedProcess:
    h.unpulled("ops")
    return h.deploy("--pi")


class EveryGateStopsBeforeAnythingShips(GateHarness):
    """A failed gate leaves the hosts, the Mac and the scratch folder as they were: no ssh beyond the read-only
    checks, no rsync, scp or tar, no Mac install."""

    small = True  # why: the one copy of each gate's stop; the small tree builds no package

    def stops(self, marker: str, text: str, *flags: str) -> None:
        (self.tmp / marker).touch()
        done = self.deploy(*(flags or ("--pi", "--win")))
        self.assertIn(text, done.stderr)
        self.assert_nothing_shipped(done)

    def test_tables_not_what_the_generator_writes(self) -> None:
        done = self.adopt(shared_run(stale_tables, GateHarness))
        self.assertIn("STOP: tables.xml is not what jmri/build/schematic/build_tables.py writes", done.stderr)
        self.assert_nothing_shipped(done)

    def test_tables_check_needs_the_plugin(self) -> None:
        self.stops("tables_no_plugin", "STOP: the tables check needs the schematic-maps plugin")

    def test_tables_source_error(self) -> None:
        self.stops("tables_source_error", "cannot make tables.xml from its sources")

    def test_digicon_destination_enabled(self) -> None:
        self.stops("digicon_enabled", "STOP: a Digicon mast's Signal Mast Logic is stored enabled")

    def test_panel_audit_failure(self) -> None:
        self.stops("fail_audit", "stand-in: panel audit failed")

    def test_a_missing_live_path_stops_before_any_ssh(self) -> None:
        self.stops("fail_live_paths", "stand-in: live path gone")
        self.assertEqual([], self.calls())

    def test_a_redeploy_skips_the_regeneration_but_checks_digicon(self) -> None:
        # why: a redeploy would redraw with another plugin than the commit's; Digicon is still checked
        (self.tmp / "tables_stale").touch()
        self.env["HART_REDEPLOY_FROM"] = "0" * 40
        self.hosts_ok()
        done = self.deploy("--pi", "--win")
        self.assertIn("Redeploy of an older commit: not regenerating tables.xml", done.stdout)
        self.assertNotIn("is not what jmri/build/schematic/build_tables.py writes", done.stderr)
        self.assertFalse((self.tmp / "tables_check.log").exists(), "the regeneration ran on a redeploy")
        self.assertIn("Deploy → Pi", done.stdout)
        (self.tmp / "digicon_enabled").touch()
        done = self.deploy("--pi", "--win")
        self.assertEqual(1, done.returncode, done.stderr[-2000:])
        self.assertIn("STOP: a Digicon mast's Signal Mast Logic is stored enabled", done.stderr)

    def test_the_gates_also_stop_a_single_host_and_the_mac_only_run(self) -> None:
        for flags in (("--pi",), ("--win",), ()):
            with self.subTest(flags=flags):
                (self.tmp / "tables_stale").touch()
                done = self.deploy(*flags)
                self.assertIn("STOP: tables.xml is not what", done.stderr)
                self.assert_nothing_shipped(done)

    def test_stage_only_runs_the_local_gates_and_builds_nothing_when_one_fails(self) -> None:
        (self.tmp / "tables_stale").touch()
        stage = self.tmp / "stage"
        done = self.deploy("--pi", "--win", "--stage-only", str(stage))
        self.assertEqual(1, done.returncode, done.stderr[-2000:])
        self.assertIn("STOP: tables.xml is not what", done.stderr)
        self.assertFalse(stage.exists() and any(stage.iterdir()), "a package was built after a failed gate")
        self.assertEqual([], self.calls())

    def test_the_host_gates_run_before_the_local_gates(self) -> None:
        """Order: ssh no-ops, then the Pi's unpulled check, then the local gates. A stale tables.xml is not
        reported while the Pi has a Store, and an unreachable host hides every local gate."""
        (self.tmp / "tables_stale").touch()
        self.down(WIN)
        done = self.deploy("--pi", "--win")
        self.assertIn("STOP: cannot reach Windows", done.stderr)
        self.assertFalse((self.tmp / "tables_check.log").exists())
        done = self.adopt(shared_run(pi_store_and_stale_tables, GateHarness))
        self.assertIn("kept the Pi's Store as", done.stderr)
        self.assertNotIn("is not what jmri/build/schematic/build_tables.py writes", done.stderr)
        self.assertFalse((self.tmp / "tables_check.log").exists())
        self.assert_nothing_shipped(done)


class G4TrustsCiPass(GateHarness):
    """G4 (build_tables.py --check) is skipped only when ci_pass.py says CI's full check.sh pass covers the commit
    shipped, and only for a real deploy to a host; G4b and G5 run either way, and the gate says which way G4 went.
    ci_pass.py's own decision is tested in test_ci_pass.py; here the python3 stand-in answers for it."""

    small = True

    def test_a_ci_pass_skips_the_regeneration_and_g5_still_runs(self) -> None:
        done = self.adopt(shared_run(ci_pass_with_every_skipped_gate_failing, GateHarness))
        self.assertIn("skipped G4: CI full pass for", done.stdout)
        self.assertFalse((self.tmp / "tables_check.log").exists(), "G4 regenerated tables.xml after a CI pass")
        self.assertIn("STOP: a Digicon mast's Signal Mast Logic is stored enabled", done.stderr)
        self.assert_nothing_shipped(done)
        self.assertIn("--commit", (self.tmp / "ci_pass.log").read_text())

    def test_no_ci_pass_runs_g4_and_says_why(self) -> None:
        """The real ci_pass.py against the gh stand-in, which fails: G4 runs and stops the stale file."""
        done = self.adopt(shared_run(stale_tables, GateHarness))
        self.assertRegex(
            done.stdout, r"ran G4: (CI record unreadable|no CI pass|the checkout cannot be read) for [0-9a-f]{12}: "
        )
        self.assertIn("STOP: tables.xml is not what jmri/build/schematic/build_tables.py writes", done.stderr)
        self.assertNotIn("Traceback", done.stdout + done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_crashed_check_runs_g4(self) -> None:
        for marker in ("ci_pass_crash", "tables_stale"):
            (self.tmp / marker).touch()
        done = self.deploy("--pi", "--win")
        self.assertIn("ran G4: the CI pass check failed (exit 7)", done.stdout)
        self.assertIn("STOP: tables.xml is not what", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_silent_no_still_says_g4_ran(self) -> None:
        for marker in ("ci_pass_silent", "tables_stale"):
            (self.tmp / marker).touch()
        done = self.deploy("--pi", "--win")
        self.assertIn("ran G4: the CI pass check said no and gave no reason (exit 1)", done.stdout)
        self.assertIn("STOP: tables.xml is not what", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_ci_pass_skips_the_panel_audit_too_and_asks_once(self) -> None:
        done = self.adopt(shared_run(ci_pass_with_every_skipped_gate_failing, GateHarness))
        self.assertIn("skipped G3: the same CI full pass covers the panel audit", done.stdout)
        self.assertNotIn("stand-in: panel audit failed", done.stderr)
        self.assertIn("STOP: a Digicon mast's Signal Mast Logic is stored enabled", done.stderr)
        self.assert_nothing_shipped(done)
        asks = (self.tmp / "ci_pass.log").read_text().splitlines()
        self.assertEqual(1, len([a for a in asks if "--main-red" not in a]), asks)

    def test_the_panel_audit_runs_when_ci_does_not_cover_the_run(self) -> None:
        # why: a redeploy, a dry run and the Mac alone, each with a CI pass on offer, are not covered by it
        for marker in ("ci_pass_skip", "fail_audit"):
            (self.tmp / marker).touch()
        for flags, redeploy in ((("--pi", "--win"), "0" * 40), (("--pi", "--win", "--dry-run"), ""), ((), "")):
            with self.subTest(flags=flags, redeploy=bool(redeploy)):
                self.env["HART_REDEPLOY_FROM"] = redeploy
                done = self.deploy(*flags)
                self.assertIn("stand-in: panel audit failed", done.stderr)
                self.assertNotIn("skipped G3", done.stdout)
                self.assert_nothing_shipped(done)


class OnlyMergedCommitsShip(GateHarness):
    """G0b (check_on_main, common.sh): a real deploy to a host ships a commit on origin/main, as a rollback does.
    HART_MAIN_REF names an origin/main HEAD is not on: HEAD's tree with no parent, so no clone depth is needed."""

    small = True

    def setUp(self) -> None:
        super().setUp()
        env = dict(git_env(), GIT_AUTHOR_DATE="2026-01-01T00:00:00Z", GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
        self.off_main = subprocess.run(
            ["git", "-C", str(self.tree), "commit-tree", "HEAD^{tree}", "-m", "a main HEAD is not on"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def test_a_commit_not_on_main_stops_before_any_ssh(self) -> None:
        self.env["HART_MAIN_REF"] = self.off_main
        for flags in (("--pi",), ("--win",), ("--pi", "--win")):
            with self.subTest(flags=flags):
                done = self.deploy(*flags)
                self.assertIn("is not on origin/main", done.stderr)
                self.assertIn("HART_ALLOW_UNMERGED=1", done.stderr)
                self.assert_nothing_shipped(done)
                self.assertEqual([], self.calls())

    def test_no_main_ref_stops(self) -> None:
        self.env["HART_MAIN_REF"] = "refs/remotes/nowhere/main"
        done = self.deploy("--pi", "--win")
        self.assertIn("STOP: no refs/remotes/nowhere/main here", done.stderr)
        self.assert_nothing_shipped(done)

    def test_the_override_ships_and_says_so(self) -> None:
        self.env.update(HART_MAIN_REF=self.off_main, HART_ALLOW_UNMERGED="1")
        self.hosts_ok()
        done = self.deploy("--pi", "--win")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertIn("HART_ALLOW_UNMERGED=1: deploying", done.stderr)
        self.assertIn("Windows deploy done.", done.stdout)
        self.assertIn("Pi deploy done.", done.stdout)

    def test_a_commit_behind_main_stops_and_names_the_rollback(self) -> None:
        """A merged but older commit (a stale main checkout) would roll the hosts back: it stops too. The newer
        origin/main is a commit on top of HEAD, made with fixed dates so every run makes the same object."""
        env = dict(git_env(), GIT_AUTHOR_DATE="2026-01-01T00:00:00Z", GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
        newer = subprocess.run(
            ["git", "-C", str(self.tree), "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "newer main"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        self.env["HART_MAIN_REF"] = newer
        done = self.deploy("--pi", "--win")
        self.assertIn("is behind origin/main", done.stderr)
        self.assertIn("redeploy_commit.sh", done.stderr)
        self.assert_nothing_shipped(done)

    def test_dry_run_and_check_only_get_past_it(self) -> None:
        self.env["HART_MAIN_REF"] = self.off_main
        self.hosts_ok()
        for flags in (("--pi", "--win", "--dry-run"), ("--check-only", "--pi", "--win")):
            with self.subTest(flags=flags):
                done = self.deploy(*flags)
                self.assertEqual(0, done.returncode, done.stderr[-2000:])
                self.assertNotIn("origin/main", done.stderr)

    def test_a_ship_step_run_alone_checks_it_too(self) -> None:
        self.env["HART_MAIN_REF"] = self.off_main
        self.hosts_ok()
        for script in ("ship_pi.sh", "ship_win.sh"):
            with self.subTest(script=script):
                folder = self.tmp / "staged" / script
                folder.mkdir(parents=True)
                (folder / "tables.xml").write_text("<x/>\n", encoding="utf-8")
                done = subprocess.run(
                    ["bash", str(self.tree / "tools/hosts/deploy" / script), str(folder)],
                    cwd=self.tree,
                    env=self.env,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                self.assertEqual(1, done.returncode, done.stderr[-1500:])
                self.assertIn("is not on origin/main", done.stderr)
                self.assertEqual([], self.calls())


class PiChangedSinceLastDeploy(GateHarness):
    """The Pi's Operations Pro files or tables.xml changed since the last deploy or pull: stop before anything
    is sent, and name the way out. HART_NO_AUTOPULL=1 here: the plain stop (the gate's own pull is below)."""

    small = True

    def setUp(self) -> None:
        super().setUp()
        self.env["HART_NO_AUTOPULL"] = "1"

    def test_operations_files_changed(self) -> None:
        self.unpulled("ops")
        done = self.deploy("--pi", "--win")
        self.assertIn("make ops-pull", done.stderr)
        self.assertNotIn("make tables-pull-pi", done.stderr)
        self.assertIn("HART_DISCARD_PI_CHANGES=1 replaces them anyway.", done.stderr)
        self.assert_nothing_shipped(done)
        # Windows was asked for its no-op only, and the gate ran before the local ones.
        self.assertEqual(["exit 0"], [c.split(f"{WIN} ", 1)[1] for c in self.calls() if f"{WIN} " in c])
        self.assertFalse((self.tmp / "tables_check.log").exists())

    def test_the_store_changed(self) -> None:
        self.unpulled("tables")
        done = self.deploy("--pi")
        self.assertIn("STOP: the Pi's tables.xml changed since the last deploy (a PanelPro Store)", done.stderr)
        self.assertNotIn("make ops-pull", done.stderr)
        self.assert_nothing_shipped(done)

    def test_both_changed_name_both(self) -> None:
        self.unpulled("ops", "tables")
        done = self.deploy("--pi", "--win")
        self.assertIn("make ops-pull", done.stderr)
        self.assertIn("make tables-pull-pi", done.stderr)
        self.assertEqual([], self.autopull_log(), "HART_NO_AUTOPULL=1 still pulled")
        self.assert_nothing_shipped(done)

    def test_the_stop_starts_panelpro_again_when_it_was_quit_for_the_deploy(self) -> None:
        self.unpulled("ops")
        (self.tmp / "restart.txt").write_text("yes\n", encoding="utf-8")
        done = self.deploy("--pi")
        self.assertIn("Starting PanelPro on the Pi again (it was quit for this deploy)", done.stdout)
        self.assertEqual(1, done.returncode, done.stderr)

    def test_only_a_pi_deploy_asks(self) -> None:
        self.unpulled("ops", "tables")
        self.hosts_ok()
        done = self.deploy("--win")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertFalse(any("bash -s --" in c for c in self.calls()), self.calls())
        self.assertIn("Windows deploy done.", done.stdout)

    def test_discarding_goes_on_to_ship_to_both(self) -> None:
        self.unpulled("ops", "tables")
        self.hosts_ok()
        self.env["HART_NO_AUTOPULL"] = "0"  # why: the gate's own pull is switched on, and a discard must not use it
        self.env["HART_DISCARD_PI_CHANGES"] = "1"
        done = self.deploy("--pi", "--win")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertEqual([], self.autopull_log(), "a discard pulled")
        self.assertFalse(any("bash -s --" in c for c in self.calls()), self.calls())
        self.assertIn("Pi deploy done.", done.stdout)
        self.assertIn("Windows deploy done.", done.stdout)

    def test_a_failed_check_stops_too(self) -> None:
        """The check itself failing (ssh drops) is a stop with its own text, not a pass."""
        (self.tmp / "unpulled_fail").touch()
        done = self.deploy("--pi")
        self.assertIn("STOP: could not check the Pi for unpulled changes", done.stderr)
        self.assert_nothing_shipped(done)


class PiChangesAreSavedByTheGate(GateHarness):
    """T9a: a changed Pi Store or Operations session is pulled by the gate (the same scripts a person runs), and the
    deploy still stops with nothing shipped."""

    small = True  # why: the plain stop and the discard are in PiChangedSinceLastDeploy

    def test_the_gate_reads_the_marker_file_not_the_text(self) -> None:
        self.unpulled("tables")
        (self.tmp / "autopull/tables.sh").write_text(
            '[[ -z "${HART_KEPT_FILE:-}" ]] || echo /pulled/pi-quiet.xml >"$HART_KEPT_FILE"\n', encoding="utf-8"
        )
        done = self.deploy("--pi", "--win")
        self.assertIn("kept the Pi's Store as /pulled/pi-quiet.xml; split it", done.stderr)
        self.assert_nothing_shipped(done)

    def test_the_marker_file_is_removed_whether_the_pull_kept_or_failed(self) -> None:
        for fail, recipe in ((False, pi_store_and_stale_tables), (True, pi_store_pull_fails)):
            with self.subTest(fail=fail):
                self.adopt(shared_run(recipe, GateHarness))
                marker = (self.tmp / "kept_file").read_text(encoding="utf-8").strip()
                self.assertTrue(marker)
                self.assertFalse(Path(marker).exists(), marker)

    def test_the_gate_and_the_pull_name_the_same_marker(self) -> None:
        for rel in ("tools/hosts/deploy/autopull.sh", "jmri/scripts/pull_tables_pi.sh"):
            with self.subTest(rel=rel):
                self.assertIn("HART_KEPT_FILE", (ROOT / rel).read_text(encoding="utf-8"))

    def test_the_store_is_kept_then_the_deploy_stops(self) -> None:
        done = self.adopt(shared_run(pi_store_and_stale_tables, GateHarness))
        self.assertEqual(["tables"], self.autopull_log(), "a Store pull needs no PanelPro quit")
        self.assertIn(
            "kept the Pi's Store as /pulled/pi-20261121.xml; split it "
            "(python3 jmri/build/schematic/split_store.py /pulled/pi-20261121.xml), merge, then deploy",
            done.stderr,
        )
        self.assertNotIn("brought the Pi's Operations", done.stderr)
        self.assert_nothing_shipped(done)

    def test_operations_are_pulled_into_this_checkout_from_a_worktree(self) -> None:
        done = self.adopt(shared_run(pi_operations_changed, GateHarness))
        self.assertEqual(["quit --for-deploy", f"ops in {self.tree} --no-mark"], self.autopull_log())
        self.assertIn(
            f"brought the Pi's Operations session into {self.tree}/jmri/layouts/hart/operations; "
            "review, commit and merge it, then deploy",
            done.stderr,
        )
        self.assert_nothing_shipped(done)

    def test_from_the_main_checkout_operations_go_to_a_new_worktree(self) -> None:
        self.env["HART_AUTOPULL_FROM_MAIN"] = "1"
        self.unpulled("ops")
        done = self.deploy("--pi")
        log = self.autopull_log()
        self.assertRegex(log[1], r"^newwt ops-pull-\d{8}-\d{6}$")
        wt = self.tmp / "wt" / log[1].split()[1]
        self.assertEqual(f"ops in {wt} --no-mark", log[2])
        self.assertIn(f"into {wt}/jmri/layouts/hart/operations", done.stderr)
        self.assert_nothing_shipped(done)

    def test_both_are_saved_and_both_named(self) -> None:
        self.unpulled("ops", "tables")
        done = self.deploy("--pi", "--win")
        self.assertEqual(["tables", "quit --for-deploy", f"ops in {self.tree} --no-mark"], self.autopull_log())
        self.assertIn("kept the Pi's Store as", done.stderr)
        self.assertIn("brought the Pi's Operations session into", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_failed_store_pull_says_nothing_was_kept(self) -> None:
        done = self.adopt(shared_run(pi_store_pull_fails, GateHarness))
        self.assertIn("STOP: the pull failed. the pull of the Pi's Store failed; nothing was kept for it", done.stderr)
        self.assertNotIn("kept the Pi's Store as", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_failed_operations_pull_says_nothing_was_kept(self) -> None:
        (self.tmp / "fail_ops").touch()
        self.unpulled("ops")
        done = self.deploy("--pi")
        self.assertIn(
            "the pull of the Pi's Operations files failed (see above); nothing was kept for them", done.stderr
        )
        self.assertNotIn("brought the Pi's Operations", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_failed_worktree_stops_without_pulling(self) -> None:
        self.env["HART_AUTOPULL_FROM_MAIN"] = "1"
        (self.tmp / "fail_newwt").touch()
        self.unpulled("ops")
        done = self.deploy("--pi")
        self.assertIn("could not make the worktree", done.stderr)
        self.assertFalse(any(c.startswith("ops in") for c in self.autopull_log()))
        self.assert_nothing_shipped(done)

    def test_a_failed_quit_pulls_nothing(self) -> None:
        (self.tmp / "fail_quit").touch()
        self.unpulled("ops", "tables")
        done = self.deploy("--pi")
        self.assertEqual(
            ["tables", "quit --for-deploy"], self.autopull_log(), "the Store pull does not wait for the quit"
        )
        self.assertIn("kept the Pi's Store as", done.stderr)
        self.assertIn("could not quit PanelPro on the Pi", done.stderr)
        self.assertIn("nothing was kept for the Operations files", done.stderr)
        self.assert_nothing_shipped(done)

    def test_one_failing_pull_still_reports_the_other_as_kept(self) -> None:
        (self.tmp / "fail_ops").touch()
        self.unpulled("ops", "tables")
        done = self.deploy("--pi")
        self.assertIn("kept the Pi's Store as", done.stderr)
        self.assertIn("nothing was kept for them", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_failed_operations_pull_removes_the_worktree_it_made(self) -> None:
        self.env["HART_AUTOPULL_FROM_MAIN"] = "1"
        (self.tmp / "fail_ops").touch()
        self.unpulled("ops")
        done = self.deploy("--pi")
        log = self.autopull_log()
        topic = log[1].split()[1]
        self.assertIn(f"rmwt {topic}", log)
        self.assertFalse((self.tmp / "wt" / topic).exists())
        self.assertIn(f"the new worktree {self.tmp}/wt/{topic} was removed", done.stderr)
        self.assert_nothing_shipped(done)

    def test_an_unmerged_ops_pull_worktree_is_reused(self) -> None:
        self.env["HART_AUTOPULL_FROM_MAIN"] = "1"
        repo = throwaway_repo(self.tmp / "repo")
        old = self.tmp / "wt" / "ops-pull-20261120-101010"
        add_worktree(repo, old, "agent/claude/ops-pull-20261120-101010")
        old = old.resolve()  # git lists real paths
        self.env["HART_AUTOPULL_WT_REPO"] = str(repo)
        self.unpulled("ops")
        done = self.deploy("--pi")
        self.assertEqual(["quit --for-deploy", f"ops in {old} --no-mark"], self.autopull_log())
        self.assertIn(f"into {old}/jmri/layouts/hart/operations", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_reused_worktree_with_uncommitted_files_is_named(self) -> None:
        self.env["HART_AUTOPULL_FROM_MAIN"] = "1"
        repo = throwaway_repo(self.tmp / "repo")
        old = self.tmp / "wt" / "ops-pull-20261120-101010"
        add_worktree(repo, old, "agent/claude/ops-pull-20261120-101010")
        (old / "Operations.xml").write_text("an earlier pull", encoding="utf-8")
        self.env["HART_AUTOPULL_WT_REPO"] = str(repo)
        (self.tmp / "fail_ops").touch()
        self.unpulled("ops")
        done = self.deploy("--pi")
        self.assertIn("STOP: the pull failed.", done.stderr)
        self.assertIn(f"The reused worktree {old.resolve()} holds uncommitted files", done.stderr)
        self.assertIn("commit or remove it, then run the deploy again", done.stderr)
        self.assert_nothing_shipped(done)
        self.assertIn(
            f"reuses {old.resolve()}, which still holds an earlier auto-pull that is not committed", done.stderr
        )

    def test_a_reused_worktree_without_the_moved_ops_pull_says_so(self) -> None:
        self.env["HART_AUTOPULL_FROM_MAIN"] = "1"
        del self.env["HART_AUTOPULL_OPS"]
        self.unpulled("ops")
        done = self.deploy("--pi")
        self.assertIn("(no ops/hart-ops/bin/pull_ops.sh); nothing was kept for the Operations files", done.stderr)
        self.assertNotIn("brought the Pi's Operations session", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_reused_worktree_without_the_roster_pull_says_so(self) -> None:
        self.env["HART_AUTOPULL_FROM_MAIN"] = "1"
        self.unpulled("roster")
        done = self.deploy("--pi")
        self.assertIn(
            "is from before the roster pull (no ops/hart-ops/bin/pull_roster.sh); nothing was kept for the DecoderPro roster",
            done.stderr,
        )
        self.assertNotIn("brought the Pi's DecoderPro roster", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_plain_folder_named_like_one_is_not_reused(self) -> None:
        self.env["HART_AUTOPULL_FROM_MAIN"] = "1"
        self.env["HART_AUTOPULL_WT_REPO"] = str(throwaway_repo(self.tmp / "repo"))
        (self.tmp / "wt" / "ops-pull-20261120-101010").mkdir(parents=True)
        self.unpulled("ops")
        self.deploy("--pi")
        self.assertRegex(self.autopull_log()[1], r"^newwt ops-pull-\d{8}-\d{6}$")

    def test_a_redeploy_never_pulls_into_its_throwaway_worktree(self) -> None:
        self.env["HART_REDEPLOY_FROM"] = "0123abc"
        self.unpulled("ops", "tables")
        done = self.deploy("--pi")
        self.assertEqual([], self.autopull_log())
        self.assertIn("make ops-pull", done.stderr)
        self.assertIn("make tables-pull-pi", done.stderr)
        self.assert_nothing_shipped(done)

    def test_a_detached_worktree_never_pulls_either(self) -> None:
        self.env["HART_AUTOPULL_DETACHED"] = "1"
        self.unpulled("ops")
        done = self.deploy("--pi")
        self.assertEqual([], self.autopull_log())
        self.assertIn("make ops-pull", done.stderr)
        self.assert_nothing_shipped(done)

    def test_the_gate_asks_with_the_hash_of_the_operations_files_it_would_ship(self) -> None:
        self.adopt(shared_run(pi_operations_changed, GateHarness))
        asks = [c for c in self.calls() if "bash -s -- '" in c]
        self.assertTrue(asks and " ops:" in asks[0], asks)

    def test_panelpro_comes_back_after_the_stop(self) -> None:
        self.unpulled("ops")
        (self.tmp / "restart.txt").write_text("yes\n", encoding="utf-8")
        done = self.deploy("--pi")
        self.assertIn("Starting PanelPro on the Pi again (it was quit for this deploy)", done.stdout)


class ReusableOpsPullWorktree(unittest.TestCase):
    """common.sh reusable_ops_pull_worktree against a real throwaway repo."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = throwaway_repo(self.tmp / "repo")
        self.dir = self.tmp / "wt"

    def pick(self) -> str:
        env = dict(
            git_env(),
            PATH=os.environ["PATH"],
            HOME=str(self.tmp),
            HART_ENV_FILE=str(self.tmp / "none"),
            HART_EVENTS_DIR="off",
        )
        done = subprocess.run(
            [
                "bash",
                "-c",
                'source "$1"; reusable_ops_pull_worktree "$2" "$3"',
                "x",
                str(ROOT / "tools/hosts/deploy/common.sh"),
                str(self.repo),
                str(self.dir),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    def test_an_unmerged_worktree_is_picked_and_a_merged_one_is_not(self) -> None:
        wt = self.dir / "ops-pull-20261120-101010"
        add_worktree(self.repo, wt, "agent/claude/ops-pull-20261120-101010")
        self.assertEqual(str(wt.resolve()), str(Path(self.pick()).resolve()))
        git_in(wt, "update-ref", "refs/remotes/origin/main", "HEAD")  # origin/main now holds its branch
        self.assertEqual("", self.pick())

    def test_the_newest_unmerged_one_wins(self) -> None:
        a, b = self.dir / "ops-pull-20261120-101010", self.dir / "ops-pull-20261121-101010"
        add_worktree(self.repo, a, "agent/claude/ops-pull-20261120-101010")
        add_worktree(self.repo, b, "agent/claude/ops-pull-20261121-101010")
        self.assertEqual(str(b.resolve()), str(Path(self.pick()).resolve()))

    def test_a_plain_folder_other_names_and_other_places_are_ignored(self) -> None:
        (self.dir / "ops-pull-20261120-101010").mkdir(parents=True)
        add_worktree(self.repo, self.dir / "other-task", "agent/claude/other-task")
        add_worktree(self.repo, self.tmp / "elsewhere" / "ops-pull-1", "agent/claude/ops-pull-1")
        self.assertEqual("", self.pick())

    def test_no_origin_main_means_no_reuse(self) -> None:
        add_worktree(self.repo, self.dir / "ops-pull-20261120-101010", "agent/claude/ops-pull-20261120-101010")
        git_in(self.repo, "update-ref", "-d", "refs/remotes/origin/main")
        self.assertEqual("", self.pick())


if __name__ == "__main__":
    unittest.main()
