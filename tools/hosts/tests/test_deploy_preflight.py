"""A deploy asks every host named on the command line for an ssh answer before it changes anything.

Windows is kept matching the Pi and the Pi step runs first, so an unreachable Windows must stop
`--pi --win` before the Pi step. ssh and scp are stand-ins that log each call: a host listed in
down.txt refuses, the no-op and the Pi's read-only checks answer, and anything else (the first
real host step) fails with 99. Nothing reaches a host. HOME and TMPDIR are temporary folders, a
step that would rewrite tables.xml runs as a dry run and is logged (keep_repo_tables), and every test checks that the
checkout is as it was where a deploy could change it (checkout_state).
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/tests")
    import small_tree
    from deploy_harness import FAKE_RSYNC, PI, ROOT, WIN, DeployHarness, checkout_state, shared_run, status_path

DEPLOY_STEPS = ROOT / "tools/hosts/deploy"
REDEPLOY = ROOT / "tools/hosts/redeploy_commit.sh"
PI_DOWN = f"STOP: cannot reach the Pi ({PI}) over ssh."
WIN_DOWN = f"STOP: cannot reach Windows (nobody@{WIN} port 1) over ssh."
ANY_DOWN = "STOP: cannot reach"
NO_FILE = "No file was sent to or installed on any host, and the Mac install did not run."
UNPULLED_HINT = "could not check the Pi for unpulled changes"
RESTARTING = "Starting PanelPro on the Pi again (it was quit for this deploy)"


class CheckoutGuardTest(unittest.TestCase):
    """The guard ignores another job's temporary file and still sees what a deploy could change."""

    def test_other_jobs_temporary_files_are_ignored(self) -> None:
        clean = checkout_state("")
        for stray in ("?? www/data/tmpab12cd/", "?? tools/hartlib/tests/probe.py"):
            self.assertEqual(clean, checkout_state(stray), stray)

    def test_a_deploy_change_is_seen(self) -> None:
        clean = checkout_state("")
        for dirt in (
            " M jmri/layouts/hart/output/tables.xml",
            "M  cats/panels/HART_CTC.xml",
            " M www/index.html",
            "?? jmri/layouts/hart/output/stage/",
            "?? cats/deploy_stamp.txt",
            "?? stage/",
            "?? deploy_stamp.txt",
            '?? "tools/hosts/a b.sh"',
        ):
            self.assertNotEqual(clean, checkout_state(dirt), dirt)

    def test_a_second_edit_to_an_already_modified_file_is_seen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            panel = Path(tmp) / "cats/panels/HART_CTC.xml"
            panel.parent.mkdir(parents=True)
            panel.write_text("owner's uncommitted edit\n", encoding="utf-8")
            line = " M cats/panels/HART_CTC.xml"
            before = checkout_state(line, root=Path(tmp))
            self.assertEqual(before, checkout_state(line, root=Path(tmp)))
            panel.write_text("owner's uncommitted edit\nand the deploy's\n", encoding="utf-8")
            self.assertNotEqual(before, checkout_state(line, root=Path(tmp)))

    def test_an_edit_outside_the_deploy_trees_is_not_hashed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "www/index.html"
            page.parent.mkdir(parents=True)
            page.write_text("one\n", encoding="utf-8")
            line = " M www/index.html"
            before = checkout_state(line, root=Path(tmp))
            page.write_text("two\n", encoding="utf-8")
            self.assertEqual(before, checkout_state(line, root=Path(tmp)))

    def test_a_quoted_or_renamed_path_is_read(self) -> None:
        self.assertEqual("tools/hosts/a b.sh", status_path('?? "tools/hosts/a b.sh"'))
        self.assertEqual("cats/new.xml", status_path("R  cats/old.xml -> cats/new.xml"))


def windows_down_pi_and_win(h: DeployHarness) -> subprocess.CompletedProcess:
    h.down(WIN)
    return h.deploy("--pi", "--win")


def pi_down_windows_alone(h: DeployHarness) -> subprocess.CompletedProcess:
    h.down(PI)
    return h.deploy("--win")


def pi_takes_it_windows_fails(h: DeployHarness) -> subprocess.CompletedProcess:
    return h.deploy("--pi", "--win")


class PreflightTest(DeployHarness):
    def test_windows_down_stops_pi_and_win_before_any_pi_step(self) -> None:
        done = self.adopt(shared_run(windows_down_pi_and_win, DeployHarness))
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn(WIN_DOWN, done.stderr)
        self.assertIn(NO_FILE, done.stderr)
        self.assertNotIn(PI_DOWN, done.stderr)
        self.assertNotIn("Deploy → Pi", done.stdout)
        # The Pi saw only the no-op and the restart check: no unpulled check, no file step.
        self.assertEqual(["true", "bash -s"], self.pi_calls(), self.calls())
        self.assertNotIn(RESTARTING, done.stdout)
        self.assertFalse((self.tmp / "home").exists(), "the Mac install ran")
        self.assertFalse((self.tmp / "gates.log").exists(), "the tables.xml gate ran")

    def test_stop_says_that_panelpro_quit_for_the_deploy_is_started_again(self) -> None:
        self.down(WIN)
        (self.tmp / "restart.txt").write_text("yes\n", encoding="utf-8")
        done = self.deploy("--pi", "--win")
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn(NO_FILE, done.stderr)
        self.assertIn("The Pi answered: PanelPro there is started again if it was quit for this deploy", done.stderr)
        self.assertIn(RESTARTING, done.stdout)
        # The no-op, the restart check, then pi_start_panelpro.sh's own ssh (which the stand-in fails).
        self.assertEqual(3, len(self.pi_calls()), self.calls())
        self.assertIn("PanelPro did not start on the Pi; run tools/hosts/pi_start_panelpro.sh", done.stderr)

    def test_pi_down_names_the_pi_not_the_unpulled_check(self) -> None:
        self.down(PI)
        done = self.deploy("--pi", "--win")
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn(PI_DOWN, done.stderr)
        self.assertNotIn(WIN_DOWN, done.stderr)
        self.assertNotIn(UNPULLED_HINT, done.stderr)
        self.assertNotIn("HART_DISCARD_PI_CHANGES", done.stderr)
        self.assertNotIn("The Pi answered", done.stderr)
        # One no-op each, and no restart check on a Pi that does not answer.
        self.assertEqual(2, len(self.calls()), self.calls())

    def test_both_down_names_both_and_skips_the_restart_check(self) -> None:
        self.down(PI, WIN)
        done = self.deploy("--all")
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn(PI_DOWN, done.stderr)
        self.assertIn(WIN_DOWN, done.stderr)
        self.assertEqual(2, len(self.calls()), self.calls())

    def test_single_host_checks_only_that_host(self) -> None:
        self.down(PI, WIN)
        pi = self.deploy("--pi")
        self.assertEqual(1, pi.returncode, pi.stderr)
        self.assertIn(PI_DOWN, pi.stderr)
        self.assertNotIn(WIN_DOWN, pi.stderr)
        self.assertEqual(1, len(self.calls()), self.calls())
        self.assertFalse(any(WIN in c for c in self.calls()), self.calls())
        (self.tmp / "network.log").unlink()
        win = self.deploy("--win")
        self.assertEqual(1, win.returncode, win.stderr)
        self.assertIn(WIN_DOWN, win.stderr)
        self.assertNotIn(PI_DOWN, win.stderr)
        self.assertEqual(1, len(self.calls()), self.calls())
        self.assertFalse(any(PI in c for c in self.calls()), self.calls())

    def test_both_reachable_goes_on_to_the_pi_step(self) -> None:
        done = self.deploy("--pi", "--win")
        self.assertNotIn(ANY_DOWN, done.stderr)
        self.assertIn("Deploy → Pi", done.stdout)
        calls = self.calls()
        self.assertTrue(calls[0].endswith(f"{PI} true"), calls)
        self.assertTrue(calls[1].endswith(f"{WIN} exit 0"), calls)
        # the unpulled check, with the generated tables.xml's hash as the reference for a Pi that has none
        generated = hashlib.sha256((self.tree / "jmri/layouts/hart/output/tables.xml").read_bytes()).hexdigest()
        # and the hash of each Store a merged split took in (store_splits.csv), so the Pi's file of one is not unpulled
        splits = self.tree / "jmri/layouts/hart/data/store_splits.csv"
        shas = [ln.split(",", 1)[0] for ln in splits.read_text().splitlines()[1:]] if splits.is_file() else []
        # and the hash of the Operations files this checkout ships (ops:), which a merged auto-pulled session equals
        ops = hashlib.sha256(
            b"".join(
                (self.tree / "jmri/layouts/hart/operations" / n).read_bytes()
                for n in (
                    "Operations.xml",
                    "OperationsCarRoster.xml",
                    "OperationsEngineRoster.xml",
                    "OperationsLocationRoster.xml",
                    "OperationsRouteRoster.xml",
                    "OperationsTrainRoster.xml",
                )
            )
        ).hexdigest()
        # and the hash of the DecoderPro roster this checkout ships (roster:, tools/hosts/pi/roster_sha.sh)
        roster = subprocess.run(
            ["bash", str(self.tree / "tools/hosts/pi/roster_sha.sh"), str(self.tree / "jmri/layouts/hart/roster")],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        want = f"{PI} bash -s -- '/srv/fake-pi/JMRI_UserFiles' '{generated}' ops:{ops} roster:{roster}" + "".join(
            f" {h}" for h in shas
        )
        self.assertTrue(calls[2].endswith(want), calls)
        # Windows' probe is the last gate call; then the first real host step, which the stand-in fails.
        self.assertIn("hart-probe-", calls[3])
        self.assertIn("mktemp -d /tmp/hart-deploy.XXXXXX", calls[4])
        self.assertEqual(99, done.returncode, done.stderr[-2000:])
        # No gate rewrites tables.xml any more (R9c: the generator applies the Digicon rule), so the hosts get the
        # committed bytes.
        self.assertFalse((self.tmp / "gates.log").exists(), "a deploy step ran disable_digicon_sml_in_tables.py")
        # the freshness check ran before the first host step (a stand-in for build_tables.py --check)
        self.assertIn("build_tables.py --check", (self.tmp / "tables_check.log").read_text())

    def test_one_host_goes_on_while_the_other_is_down(self) -> None:
        done = self.adopt(shared_run(pi_down_windows_alone, DeployHarness))
        self.assertNotIn(ANY_DOWN, done.stderr)
        self.assertIn("Deploy → Windows", done.stdout)
        self.assertFalse(any(PI in c for c in self.calls()), self.calls())

    def test_windows_tarball_is_removed_on_every_way_out(self) -> None:
        # A real run that fails at the first Windows step, twice, then a dry run: the old template
        # (hart-pkg.XXXXXX.tgz) left its literal name behind and the second run failed at mktemp.
        for flags in (("--win",), ("--win",), ("--win", "--dry-run")):
            done = self.deploy(*flags)
            self.assertIn("Deploy → Windows", done.stdout)
            self.assertNotIn("mktemp:", done.stderr)
            self.assertEqual([], sorted(p.name for p in self.scratch.iterdir()), flags)
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertIn("dry-run: would scp", done.stdout)
        # The real runs got as far as asking Windows for a drop folder, after the tarball was made.
        self.assertEqual(2, sum("hart-deploy-" in c for c in self.calls()), self.calls())

    def test_dry_run_and_stage_only_skip_the_check(self) -> None:
        self.down(PI, WIN)
        done = self.deploy("--pi", "--win", "--stage-only", str(self.tmp / "stage"))
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertEqual([], self.calls())
        done = self.deploy("--win", "--dry-run")
        self.assertNotIn(ANY_DOWN, done.stderr)
        self.assertEqual([], self.calls())

    def test_check_only_asks_the_hosts_named_and_stops_there(self) -> None:
        done = self.deploy("--check-only", "--win")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("Host check: every host named answered over ssh.", done.stdout)
        self.assertNotIn("Pi check", done.stdout)
        self.assertEqual(1, len(self.calls()), self.calls())
        self.assertTrue(self.calls()[0].endswith(f"{WIN} exit 0"), self.calls())
        self.down(WIN)
        done = self.deploy("--check-only", "--all")
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertIn(WIN_DOWN, done.stderr)

    def test_redeploy_checks_the_hosts_before_the_older_commits_deploy(self) -> None:
        self.down(WIN)
        for hosts in (("--pi", "--win"), ("--win",)):
            done = subprocess.run(
                ["bash", str(self.tree / "tools/hosts/redeploy_commit.sh"), "HEAD", "--allow-unmerged", *hosts],
                cwd=self.tree,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=600,
            )
            self.assertEqual(1, done.returncode, done.stderr)
            self.assertIn(WIN_DOWN, done.stderr)
            self.assertNotIn("temporary worktree", done.stdout)
        self.assertFalse(any("mktemp" in c or "powershell" in c for c in self.calls()), self.calls())


class SshReuseTest(DeployHarness):
    small = True

    """Each host's calls share one ssh connection, on its own socket ("pi", "win") in a folder made for the
    run. The folder is gone after every run, and a master that was opened is told to exit."""

    def setUp(self) -> None:
        super().setUp()
        rsync = shutil.which("rsync")
        assert rsync, "rsync is needed for the staging"
        tool = self.tmp / "bin/rsync"
        tool.write_text(FAKE_RSYNC.replace("@TMP@", str(self.tmp)).replace("@RSYNC@", rsync), encoding="utf-8")
        tool.chmod(0o755)
        (self.tmp / "pi_ok").touch()
        # why: ship_pi.sh quits JMRI on the Pi before the apply; no Pi here, so the quit is a stand-in that succeeds
        quit_stub = self.tmp / "quit.sh"
        quit_stub.write_text("exit 0\n", encoding="utf-8")
        self.env["HART_AUTOPULL_QUIT"] = str(quit_stub)

    def control_paths(self) -> set[str]:
        return {a.split("=", 1)[1] for c in self.calls() for a in c.split() if a.startswith("ControlPath=")}

    def sockets(self) -> dict[str, Path]:
        """The socket each host used, by name ("pi", "win"); every one sits in the same run folder."""
        found = {Path(p).name: Path(p) for p in self.control_paths()}
        self.assertEqual(len(found), len(self.control_paths()), self.calls())
        self.assertLessEqual(len({p.parent for p in found.values()}), 1, found)
        return found

    def test_each_host_shares_its_own_socket(self) -> None:
        done = self.adopt(shared_run(pi_takes_it_windows_fails, SshReuseTest))
        self.assertEqual(99, done.returncode, done.stderr[-2000:])
        self.assertIn("Pi deploy done.", done.stdout)
        pi = [c for c in self.calls() if PI in c]
        win = [c for c in self.calls() if WIN in c]
        # no-op, unpulled check, drop folder, rsync, unpulled check again, apply, restart check
        self.assertEqual(7, len(pi), pi)
        # the no-op, the gate's probe and the drop folder (which the stand-in fails)
        self.assertEqual(3, len(win), win)
        sockets = self.sockets()
        self.assertEqual({"pi", "win"}, set(sockets), self.calls())
        self.assertTrue(all(f"ControlPath={sockets['pi']}" in c for c in pi), pi)
        self.assertTrue(any(c.startswith("rsync ") and f"ControlPath={sockets['pi']}" in c for c in pi), pi)
        self.assertTrue(all(f"ControlPath={sockets['win']}" in c and "ControlMaster=auto" in c for c in win), win)
        self.assertFalse(sockets["pi"].parent.exists(), "the socket folder was left behind")
        # no master was opened, so none is told to exit
        self.assertFalse(any("-O exit" in c for c in self.calls()), self.calls())

    def test_an_opened_master_is_closed_and_its_folder_removed(self) -> None:
        (self.tmp / "mksock").touch()
        done = self.deploy("--pi", "--win")
        self.assertIn("Pi deploy done.", done.stdout)
        exits = [c for c in self.calls() if "-O exit" in c]
        self.assertEqual(2, len(exits), self.calls())
        sockets = self.sockets()
        self.assertTrue(exits[0].endswith(f"-O exit {PI}") and f"ControlPath={sockets['pi']}" in exits[0], exits)
        self.assertTrue(
            exits[1].endswith(f"-p 1 -O exit nobody@{WIN}") and f"ControlPath={sockets['win']}" in exits[1], exits
        )
        self.assertFalse(sockets["pi"].parent.exists())

    def test_a_stopped_run_removes_the_folder_too(self) -> None:
        done = self.adopt(shared_run(windows_down_pi_and_win, DeployHarness))
        self.assertIn(WIN_DOWN, done.stderr)
        sockets = self.sockets()
        self.assertEqual({"pi", "win"}, set(sockets), self.calls())
        self.assertFalse(sockets["pi"].parent.exists())

    def test_hart_ssh_mux_0_turns_reuse_off(self) -> None:
        self.env["HART_SSH_MUX"] = "0"
        self.env["HART_WIN_SSH_MUX"] = "1"
        done = self.deploy("--pi", "--win")
        self.assertIn("Pi deploy done.", done.stdout)
        self.assertEqual(set(), self.control_paths())

    def test_hart_win_ssh_mux_0_turns_reuse_off_for_windows_only(self) -> None:
        self.env["HART_WIN_SSH_MUX"] = "0"
        (self.tmp / "mksock").touch()
        done = self.deploy("--pi", "--win")
        self.assertIn("Pi deploy done.", done.stdout)
        self.assertEqual({"pi"}, set(self.sockets()), self.calls())
        win = [c for c in self.calls() if WIN in c]
        self.assertTrue(win and not any("Control" in c for c in win), win)
        # Windows alone: no socket folder at all.
        (self.tmp / "network.log").unlink()
        done = self.deploy("--win")
        self.assertIn("Deploy → Windows", done.stdout)
        self.assertEqual(set(), self.control_paths())

    def test_windows_failing_after_the_pi_was_deployed_says_so(self) -> None:
        done = self.adopt(shared_run(pi_takes_it_windows_fails, SshReuseTest))
        self.assertEqual(99, done.returncode, done.stderr[-2000:])
        self.assertIn("Pi deploy done.", done.stdout)
        self.assertNotIn("Windows deploy done.", done.stdout)
        commit = small_tree.git(self.tree, "rev-parse", "HEAD")
        self.assertIn(f"The Pi has this deploy (commit {commit[:12]}) but Windows does not.", done.stderr)
        self.assertIn(f"make redeploy COMMIT={commit} HOSTS=--win", done.stderr)
        self.assertNotIn("partly installed", done.stderr)
        self.assertEqual([], sorted(p.name for p in self.scratch.iterdir()), "staging or tarball left behind")

    def win_reaches_apply(self, rc: int) -> None:
        (self.tmp / "win_ok").touch()
        (self.tmp / "win_apply_rc").write_text(f"{rc}\n", encoding="utf-8")
        scp = self.tmp / "bin/scp"
        scp.write_text(f'#!/bin/sh\necho "scp $*" >>"{self.tmp}/network.log"\nexit 0\n', encoding="utf-8")
        scp.chmod(0o755)

    def test_windows_apply_failing_says_it_may_be_partly_installed(self) -> None:
        self.win_reaches_apply(7)
        done = self.deploy("--pi", "--win")
        self.assertEqual(7, done.returncode, done.stderr[-2000:])
        # Every Windows call, the scp too, went over the Windows socket.
        win = [c for c in self.calls() if WIN in c]
        sock = self.sockets()["win"]
        self.assertTrue(any(c.startswith("scp ") for c in win), win)
        self.assertTrue(all(f"ControlPath={sock}" in c for c in win), win)
        self.assertIn("Windows may be partly installed", done.stderr)
        self.assertIn("make redeploy COMMIT=", done.stderr)

    def test_windows_cleanup_failing_after_a_good_apply_says_nothing(self) -> None:
        # The apply succeeded; only the drop-folder removal fails (the stand-in refuses it).
        self.win_reaches_apply(0)
        done = self.deploy("--pi", "--win")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        self.assertTrue(any("Remove-Item" in c for c in self.calls()), self.calls())
        self.assertIn("WARNING: could not remove C:\\Temp\\hart-deploy-fake on Windows", done.stderr)
        self.assertIn("Windows deploy done.", done.stdout)
        self.assertNotIn("The Pi has this deploy", done.stderr)

    def test_a_tmpdir_with_whitespace_puts_the_socket_folder_in_tmp(self) -> None:
        spaced = self.tmp / "a b"
        spaced.mkdir()
        self.env["TMPDIR"] = str(spaced)
        done = self.deploy("--pi", "--win")
        self.assertIn("Pi deploy done.", done.stdout)
        sockets = self.sockets()
        self.assertEqual({"pi", "win"}, set(sockets), self.calls())
        self.assertTrue(str(sockets["pi"]).startswith("/tmp/hart-ssh."), self.calls())

    def test_windows_alone_failing_does_not_mention_the_pi(self) -> None:
        done = self.adopt(shared_run(pi_down_windows_alone, DeployHarness))
        self.assertEqual(99, done.returncode, done.stderr[-2000:])
        self.assertNotIn("The Pi has this deploy", done.stderr)
        sockets = self.sockets()
        self.assertEqual({"win"}, set(sockets), self.calls())
        self.assertFalse(sockets["win"].parent.exists())


if __name__ == "__main__":
    unittest.main()
