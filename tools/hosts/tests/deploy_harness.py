"""DeployHarness, its ssh and rsync stand-ins and the checkout guard the deploy tests share, out of test_deploy_preflight.py."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/tests")
    import small_tree
    from stage_harness import git, keep_repo_tables, stage_env, stage_reuse_dir

ROOT = root.REPO_ROOT
SYNC = ROOT / "tools/hosts/sync_hart_package.sh"
TABLES = ROOT / "jmri/layouts/hart/output/tables.xml"
PI = "pi.example.invalid"
WIN = "win.example.invalid"
FAKE_SSH = r"""#!/bin/bash
echo "ssh $*" >>"@TMP@/network.log"
while read -r host; do
  [[ -n "$host" && " $* " == *"$host "* ]] && { echo "ssh: connect to host $host: refused" >&2; exit 255; }
done <"@TMP@/down.txt"
cmd="${@: -1}"
# mksock: the preflight no-op (Pi "true", Windows "exit 0") opens a master, as real ssh does with
# ControlMaster=auto.
if [[ -f "@TMP@/mksock" && ( "$cmd" == true || "$cmd" == "exit 0" ) ]]; then
  for a in "$@"; do
    [[ "$a" == ControlPath=* ]] && python3 -c 'import socket, sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' "${a#ControlPath=}"
  done
fi
# The gate's Windows probe (a temp folder made and removed, tar found) answers unless win_probe_fails or win_no_tar.
case "$cmd" in
  *hart-probe-*)
    [[ ! -f "@TMP@/win_probe_fails" ]] || { echo "ssh: no temp folder" >&2; exit 1; }
    [[ ! -f "@TMP@/win_no_tar" ]] || { echo "tar: not found" >&2; exit 1; }
    exit 0 ;;
esac
# pi_ok: the Pi's file steps answer, so a run gets as far as the Windows step.
if [[ -f "@TMP@/pi_ok" ]]; then
  case "$cmd" in
    "mktemp -d /tmp/hart-deploy.XXXXXX") echo /tmp/hart-deploy.fake; exit 0 ;;
    *apply_hart_package_local.sh) exit 0 ;;
  esac
fi
# win_ok: Windows gives a drop folder and the apply exits with win_apply_rc; the folder cleanup fails.
if [[ -f "@TMP@/win_ok" ]]; then
  case "$cmd" in
    *"New-Item -ItemType Directory"*) echo 'C:\Temp\hart-deploy-fake'; exit 0 ;;
    *"tar -xzf _pkg.tgz"*) exit 0 ;;
    *apply_hart_package_local.ps1*) exit "$(cat "@TMP@/win_apply_rc")" ;;
  esac
fi
case "$cmd" in
  true|"exit 0") exit 0 ;;                       # the preflight no-op
  "bash -s -- '"*) cat >/dev/null; exit 0 ;;     # unpulled_changes.sh: nothing unpulled
  "bash -s") cat >/dev/null; cat "@TMP@/restart.txt"; exit 0 ;;  # panelpro_restart_due.sh
esac
exit 99
"""
# rsync to a host only logs; a local copy (the staging) runs the real rsync.
FAKE_RSYNC = r"""#!/bin/bash
if [[ "${@: -1}" == *.example.invalid:* ]]; then
  echo "rsync $*" >>"@TMP@/network.log"
  exit 0
fi
exec "@RSYNC@" "$@"
"""

# Where a deploy could leave a new untracked file: the trees it reads from or writes beside, and the
# top level (it runs with the checkout as its working folder). check.sh runs other test jobs at the
# same time, and a temporary file one of them makes elsewhere (www/, tools/hartlib/) is not the deploy's.
DEPLOY_TREES = ("jmri/", "cats/", "tools/hosts/", "tools/env/", "tools/mqtt-mimic/", "docs/jmri/")


def deploy_could_write(line: str) -> bool:
    """A `git status --porcelain` line the deploy could have caused: any tracked change, and an untracked
    path at the top level or under DEPLOY_TREES."""
    if not line.startswith("?? "):
        return True
    path = line[3:].strip('"')
    return "/" not in path.rstrip("/") or path.startswith(DEPLOY_TREES)


def status_path(line: str) -> str:
    """The path a porcelain status line names (the new name for a rename)."""
    path = line[3:].split(" -> ")[-1]
    return path[1:-1] if path.startswith('"') and path.endswith('"') else path


def checkout_state(status: str | None = None, root: Path = ROOT) -> tuple[str, list[str]]:
    """The tables.xml hash, and each status line a deploy could have changed with a hash of
    that file's contents, so a second edit to a file that was already modified is seen too."""
    if status is None:
        # -uall lists each untracked file, so a new file inside an untracked folder shows too.
        status = git("status", "--porcelain", "-uall", raw=True).decode()
    lines = []
    for ln in status.splitlines():
        if not deploy_could_write(ln):
            continue
        path = status_path(ln)
        digest = ""
        # Hash contents only where the deploy reads or writes, so an edit elsewhere (www/) during
        # the run cannot fail the guard; a file another job removes mid-read keeps its bare line.
        if "/" not in path or path.startswith(DEPLOY_TREES):
            try:
                digest = hashlib.sha256((root / path).read_bytes()).hexdigest()
            except OSError:
                pass
        lines.append(f"{ln} {digest}" if digest else ln)
    return (hashlib.sha256(TABLES.read_bytes()).hexdigest(), lines)


class DeployHarness(unittest.TestCase):
    small = True  # why: the small tree's stand-in stage and ship; only False runs this checkout's real scripts
    real_holds = False  # why: True gives the small tree the real deploy lock (small_tree.REAL_HOLDS_PY)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.tree = small_tree.get(self.real_holds) if self.small else ROOT
        self.env = stage_env(self.tmp)
        keep_repo_tables(self.tmp)
        self.env["HART_STAGE_REUSE"] = stage_reuse_dir(self.env)
        self.env["HART_TEST_TMP"] = str(self.tmp)
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        self.env.update(HOME=str(self.tmp / "home"), TMPDIR=str(self.scratch), HART_EVENTS_DIR="off")
        (self.tmp / "bin/ssh").write_text(FAKE_SSH.replace("@TMP@", str(self.tmp)), encoding="utf-8")
        (self.tmp / "restart.txt").write_text("no\n", encoding="utf-8")
        # why: a deploy to the Pi quits JMRI there before the Mac install; no Pi here, so the quit is a stand-in
        quit_stub = self.tmp / "quit_ok.sh"
        quit_stub.write_text("exit 0\n", encoding="utf-8")
        self.env["HART_AUTOPULL_QUIT"] = str(quit_stub)
        self.down()
        if self.small:
            (self.tmp / "ci_quick").touch()
            small_tree.check_unchanged(self, self.tree)
        else:
            # No test may change the checkout: the tables bytes and git's view of it stay as they were.
            before = checkout_state()
            self.addCleanup(lambda: self.assertEqual(before, checkout_state(), "the deploy changed the checkout"))

    def down(self, *hosts: str) -> None:
        (self.tmp / "down.txt").write_text("".join(f"{h}\n" for h in hosts), encoding="utf-8")

    def calls(self) -> list[str]:
        log = self.tmp / "network.log"
        return log.read_text().splitlines() if log.exists() else []

    def pi_calls(self) -> list[str]:
        return [c.split(f"{PI} ", 1)[1] for c in self.calls() if f"{PI} " in c]

    def deploy(self, *flags: str) -> subprocess.CompletedProcess:
        script = self.tree / "tools/hosts/sync_hart_package.sh"
        return subprocess.run(
            ["bash", str(script), *flags], cwd=self.tree, env=self.env, capture_output=True, text=True, timeout=600
        )

    def adopt(self, run: Run) -> subprocess.CompletedProcess:
        holder, done = run
        self.tmp, self.env, self.scratch, self.tree = holder.tmp, holder.env, holder.scratch, holder.tree
        return done


Recipe = Callable[[DeployHarness], subprocess.CompletedProcess]
Run = tuple[DeployHarness, subprocess.CompletedProcess]
_RUNS: dict[Recipe, Run] = {}


def shared_run(recipe: Recipe, harness: type[DeployHarness]) -> Run:
    # why: tests of one script path read one run, made in a fresh harness so it never depends on who asked first
    if recipe not in _RUNS:
        holder = harness()
        holder.setUp()
        try:
            done = recipe(holder)
        except BaseException:
            holder.doCleanups()
            raise
        _RUNS[recipe] = (holder, done)
        unittest.addModuleCleanup(_drop_run, recipe)
    return _RUNS[recipe]


def _drop_run(recipe: Recipe) -> None:
    holder, _ = _RUNS.pop(recipe)
    if not holder.doCleanups():
        raise AssertionError(f"the shared run {recipe.__name__} failed its cleanup (the small tree changed?)")
