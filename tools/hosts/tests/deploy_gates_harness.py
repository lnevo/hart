from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from test_deploy_preflight import FAKE_RSYNC, PI, ROOT, WIN, DeployHarness

REDEPLOY = ROOT / "tools/hosts/redeploy_commit.sh"

HOOK = ROOT / ".claude/hooks/main_guard.py"
OPERATING = ROOT / "tools/hosts/operating.sh"
# Read-only ssh calls a gate step may make: the no-ops, the unpulled check, the restart check.
READ_ONLY_COMMANDS = ("true", "exit 0", "bash -s")
UNPULLED_PREFIX = "bash -s -- '"
# The Windows probe (gate.sh): makes and removes a temp folder and looks for tar; it names itself with this.
WIN_PROBE = "hart-probe-"


def is_read_only(call: str) -> bool:
    """Whether a logged ssh call ran exactly one of the read-only remote commands. The log line is
    "ssh <options> <host> <command>": the command is what follows the host name."""
    if not call.startswith("ssh "):
        return False
    for host in (PI, f"nobody@{WIN}"):
        if f" {host} " in call:
            command = call.split(f" {host} ", 1)[1]
            return command in READ_ONLY_COMMANDS or command.startswith(UNPULLED_PREFIX) or WIN_PROBE in command
    raise AssertionError(f"an ssh call to no known host: {call}")


def git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_SYSTEM=os.devnull,
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
    )
    return env


def git_in(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-C", str(repo), *args],
        env=git_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def throwaway_repo(path: Path) -> Path:
    """A repo with one commit and refs/remotes/origin/main on it."""
    path.mkdir(parents=True)
    git_in(path, "init", "-q", "-b", "main")
    git_in(path, "commit", "-q", "--allow-empty", "-m", "first")
    git_in(path, "update-ref", "refs/remotes/origin/main", "HEAD")
    return path


def add_worktree(repo: Path, path: Path, branch: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    git_in(repo, "worktree", "add", "-q", "-b", branch, str(path))
    git_in(path, "commit", "-q", "--allow-empty", "-m", "an auto-pull")


def wrapper(tmp: Path, real: Path) -> None:
    """A python3 in front of the harness one that fails a named step while its marker file exists, and
    otherwise hands over to the harness python3 (the tables and Digicon stand-ins)."""
    tool = tmp / "bin2/python3"
    tool.parent.mkdir()
    tool.write_text(
        f"""#!/bin/bash
for a in "$@"; do
  case "$a" in
    */audit_panel_contracts.py) [[ ! -f "{tmp}/fail_audit" ]] || {{ echo "stand-in: panel audit failed" >&2; exit 1; }} ;;
    */live_paths.py) [[ ! -f "{tmp}/fail_live_paths" ]] || {{ echo "stand-in: live path gone" >&2; exit 1; }} ;;
    */build_mimic_web.py) echo build >>"{tmp}/builds.log"; [[ ! -f "{tmp}/fail_stage" ]] || {{ echo "stand-in: staging failed" >&2; exit 1; }} ;;
  esac
done
exec "{real}" "$@"
""",
        encoding="utf-8",
    )
    tool.chmod(0o755)


class GateHarness(DeployHarness):
    """DeployHarness plus recorders: rsync to a host, scp and tar log to network.log / ship.log; the Pi's
    unpulled check answers what unpulled.txt holds (or fails while unpulled_fail exists); the Pi and Windows
    apply steps succeed after hosts_ok()."""

    def setUp(self) -> None:
        super().setUp()
        wrapper(self.tmp, self.tmp / "bin/python3")
        self.env["PATH"] = f"{self.tmp / 'bin2'}{os.pathsep}{self.env['PATH']}"
        rsync, tar = shutil.which("rsync"), shutil.which("tar")
        for name, path in (("rsync", rsync), ("tar", tar)):
            if not path:
                raise RuntimeError(f"{name} is not on PATH: the deploy staging tests need it")
        bins = self.tmp / "bin"
        (bins / "rsync").write_text(
            FAKE_RSYNC.replace("@TMP@", str(self.tmp)).replace("@RSYNC@", rsync), encoding="utf-8"
        )
        # why: each host-bound call notes whether the Mac install had already run, so a test can order them
        note = f'[ -e "{self.tmp}/home/JMRI_UserFiles/cats/deploy_stamp.txt" ] && m=after || m=before; echo "mac-$m $*" >>"{self.tmp}/order.log"\n'
        rsync_stub = (bins / "rsync").read_text(encoding="utf-8")
        head, _, rest = rsync_stub.partition("\n")
        (bins / "rsync").write_text(f"{head}\n{note}{rest}", encoding="utf-8")
        (bins / "tar").write_text(
            f'#!/bin/bash\necho "tar $*" >>"{self.tmp}/ship.log"\nexec "{tar}" "$@"\n', encoding="utf-8"
        )
        (bins / "scp").write_text(
            f'#!/bin/sh\n{note}echo "scp $*" >>"{self.tmp}/network.log"\nexit 0\n', encoding="utf-8"
        )
        # the unpulled check prints what unpulled.txt holds (ops, tables)
        ssh = (bins / "ssh").read_text(encoding="utf-8")
        old = """"bash -s -- '"*) cat >/dev/null; exit 0 ;;"""
        if old not in ssh:
            raise RuntimeError("the preflight ssh stand-in (test_deploy_preflight.FAKE_SSH) changed: update this test")
        ssh = ssh.replace(
            old,
            f'''"bash -s -- '"*) cat >/dev/null; [[ ! -f "{self.tmp}/unpulled_fail" ]] || exit 5; '''
            f'''cat "{self.tmp}/unpulled.txt" 2>/dev/null; exit 0 ;;''',
        )
        (bins / "ssh").write_text(ssh, encoding="utf-8")
        for name in ("rsync", "tar", "scp", "ssh"):
            (bins / name).chmod(0o755)
        self.autopull_stubs()

    def autopull_stubs(self) -> None:
        """The gate's own pulls (common.sh autopull_pi_changes) run stand-ins that log to autopull.log and fail
        while fail_<name> exists: quit, tables (prints the pull's own "Pulled" line), ops (logs its folder) and the
        worktree maker (prints a folder made here)."""
        d = self.tmp / "autopull"
        d.mkdir()
        log = self.tmp / "autopull.log"
        t = self.tmp
        (d / "quit.sh").write_text(
            f'echo "quit $*" >>"{log}"\n[[ ! -f "{t}/fail_quit" ]] || {{ code="$(cat "{t}/fail_quit")"; exit "${{code:-4}}"; }}\n',
            encoding="utf-8",
        )
        (d / "tables.sh").write_text(
            f'echo "tables" >>"{log}"\n[[ ! -f "{t}/fail_tables" ]] || {{ echo "ssh dropped" >&2; exit 1; }}\n'
            'echo "Pulled: the Pi\'s Store is kept as /pulled/pi-20261121.xml."\n'
            f'echo "${{HART_KEPT_FILE:-}}" >"{t}/kept_file"\n'
            '[[ -z "${HART_KEPT_FILE:-}" ]] || echo /pulled/pi-20261121.xml >"$HART_KEPT_FILE"\n',
            encoding="utf-8",
        )
        (d / "ops.sh").write_text(
            f'echo "ops in $(pwd) $*" >>"{log}"\n[[ ! -f "{t}/fail_ops" ]] || {{ echo "scp dropped" >&2; exit 1; }}\n'
            'echo "Operations files -> $(pwd)/jmri/layouts/hart/operations. Commit any changes."\n',
            encoding="utf-8",
        )
        (d / "newwt.sh").write_text(
            f'echo "newwt $1" >>"{log}"\n[[ ! -f "{t}/fail_newwt" ]] || exit 1\n'
            f'mkdir -p "{t}/wt/$1" && echo "{t}/wt/$1"\n',
            encoding="utf-8",
        )
        (d / "rmwt.sh").write_text(f'echo "rmwt $2" >>"{log}"\nrm -rf "$1"\n', encoding="utf-8")
        self.env.update(
            HART_AUTOPULL_RMWT=str(d / "rmwt.sh"),
            HART_AUTOPULL_WT_DIR=str(t / "wt"),
            HART_AUTOPULL_QUIT=str(d / "quit.sh"),
            HART_AUTOPULL_TABLES=str(d / "tables.sh"),
            HART_AUTOPULL_OPS=str(d / "ops.sh"),
            HART_AUTOPULL_NEWWT=str(d / "newwt.sh"),
            HART_AUTOPULL_FROM_MAIN="0",
            HART_AUTOPULL_DETACHED="0",
        )
        del self.env["HART_NO_AUTOPULL"]

    def autopull_log(self) -> list[str]:
        log = self.tmp / "autopull.log"
        return log.read_text().splitlines() if log.exists() else []

    def hosts_ok(self) -> None:
        """Both hosts take the package and their apply steps succeed (the folder cleanup on Windows fails, as in
        the preflight tests, which is only a warning)."""
        (self.tmp / "pi_ok").touch()
        (self.tmp / "win_ok").touch()
        (self.tmp / "win_apply_rc").write_text("0\n", encoding="utf-8")

    def unpulled(self, *what: str) -> None:
        (self.tmp / "unpulled.txt").write_text("".join(f"{w}\n" for w in what), encoding="utf-8")

    def ship_log(self) -> list[str]:
        log = self.tmp / "ship.log"
        return log.read_text().splitlines() if log.exists() else []

    def shipped(self) -> list[str]:
        """Everything that is not a read-only gate call: any other ssh, an rsync to a host, scp or the tarball."""
        sent = [
            c
            for c in self.calls()
            if c.startswith(("rsync ", "scp ")) or (c.startswith("ssh ") and not is_read_only(c))
        ]
        return sent + self.ship_log()

    def host_calls_after_mac(self) -> list[str]:
        """One word per rsync or scp that sends files to a host (not rsync -n): whether the Mac install had run."""
        log = self.tmp / "order.log"
        lines = log.read_text().splitlines() if log.exists() else []
        return [line.split(" ", 1)[0] for line in lines if "example.invalid" in line and " -n " not in f" {line} "]

    def mac_installed(self) -> bool:
        return (self.tmp / "home/JMRI_UserFiles/cats/deploy_stamp.txt").exists()

    def assert_nothing_shipped(self, done: subprocess.CompletedProcess, *, mac: bool = False) -> None:
        self.assertEqual(1, done.returncode, done.stderr[-2000:])
        self.assertEqual([], self.shipped(), self.calls())
        self.assertNotIn("Deploy →", done.stdout)
        self.assertEqual(mac, self.mac_installed(), "the Mac install " + ("did not run" if mac else "ran"))
        self.assertEqual([], sorted(p.name for p in self.scratch.iterdir()), "staging or tarball left behind")
