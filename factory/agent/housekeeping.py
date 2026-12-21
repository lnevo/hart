#!/usr/bin/env hart-python
"""Housekeeping between session starts: worktree sweep, progress prune, branch prune, then owner_notify.py check.

  housekeeping.py run [--dry-run]       the three below, then the notices (make housekeeping; the launchd agent runs it hourly)
  housekeeping.py branches [--dry-run]  delete local branches merged into origin/main that no worktree has checked out
  housekeeping.py plist                 print the launchd agent's plist
  housekeeping.py install | uninstall   write or remove ~/Library/LaunchAgents/LABEL.plist and load or unload it
                                        (make housekeeping-install, UNINSTALL=1 to remove)

`run` works on the repository of the folder it runs from, judged from its main checkout:
1. `factory/agent/worktrees.py sweep` with `--keep` for the folder it runs from and for every worktree whose lock
   still binds (worktrees.lock_held: its session runs, or it changed within LOCK_IDLE; of the repo and of each
   checked-out submodule), so a worktree a live session holds is never touched; a dead session's lock is judged by
   the sweep's own rule. A Claude Code agent worktree (worktree_busy.is_agent_lock) is left to the sweep's rule even
   under a live lock: the sweep removes it once its PR is merged, it is clean and nothing runs in it, and keeps it
   otherwise. The sweep also keeps any worktree a live process uses (worktree_busy.py). It never removes the main
   checkout or a worktree with changes, and keeps a just-merged one for its 30-minute grace (a later hourly run takes
   it), except the one a land just merged with main green, when unlocked and its commit is on origin/main (`landed`).
2. `factory/agent/progress_prune.py`.
3. The branch prune: `git fetch -q origin main` (it moves only origin/main), then `git branch -d` for each local
   branch that `git for-each-ref --merged origin/main` lists, except main and any branch checked out in a worktree.
   `git branch -d` refuses a branch not merged into its upstream (or the main checkout's HEAD when it has none), so a
   refusal is one line and the branch stays. Remote branches are never touched. A git call that fails to run or
   times out ends the step with one "branches: did not run" line.
Only fast_forward_main changes a working tree (a dry run still fetches). A step that fails is one line and the next
still runs; the exit is 1 when one failed, a failed fetch or fast-forward included. Runs that overlap (the hourly agent and a land job) take LOCK; the second one prints a line and exits 0.
The log trim (below) runs under that lock.

`after_land` is the land job's half (land.py runs it after a merge): steps 1 and 2 as land log lines, never an
exception; the job writes its result after it (make land-wait waits up to SWEEP_TIMEOUT plus PRUNE_TIMEOUT). It keeps
the job's own checkout, the landing session's worktree, so `landed N` (after_wait; make land-wait runs it once
land.py --wait exits 0) sweeps from the main checkout with PR N's branch as `landed`, keeping the caller's cwd and $PWD.

The launchd agent (LABEL) runs `make -C <main checkout> housekeeping` every INTERVAL seconds and at login, with the
installer's PATH (for gh, git and python3), logging to LOG_DIR/housekeeping.log, which a run trims to its last half
once it passes LOG_MAX bytes (a new file put in place with os.replace; the run's own output then goes to the new file).
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import plistlib
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

hartlib.root.use("factory/agent")
from worktrees import GitCommandError, Worktree, lock_held, submodule_repos, worktrees  # noqa: E402
from worktree_busy import at_or_under, is_agent_lock  # noqa: E402
from quiet_log import log_path, quiet_sweep  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
GIT_FAILED = (
    GitCommandError,
    OSError,
    subprocess.SubprocessError,
    ValueError,
)  # why: git failed, timed out or misprinted
LABEL = "com.hartrailroad.housekeeping"
INTERVAL = 3600
LOG_DIR = Path.home() / ".cache/hart/housekeeping"
LOG_MAX = 1_000_000
LOCK = LOG_DIR / "housekeeping.lock"
AGENTS = Path.home() / "Library/LaunchAgents"
SWEEP_TIMEOUT = 600
PRUNE_TIMEOUT = 120
NOTIFY_TIMEOUT = 180
BATCH_TIMEOUT = 600  # why: up to a dozen land.py starts, each reading the PR (dependabot_batch.LAND_TIMEOUT)
GIT_TIMEOUT = 120
FEED_TIMEOUT = 300  # why: a warm feed run asks GitHub for new runs only (about 3 s); a cold cache saves the run list before it reads jobs, so a timed-out first run still leaves the next hour a warm start
FEED = "www/admin/data/build-times.json"  # why: refreshed in the main checkout after each fast-forward, never committed here
BASE = "main"
WARM = "factory/agent/golden_warm.py"  # why: started after each fast-forward (warm_golden)
WARM_LOG = Path.home() / ".cache/hart/golden-warm.log"  # why: golden_warm.LOG, where a warm that did not start says why
SWEEP_REPORT = "sweep.json"  # why: beside the log, where owner_notify.SWEEP_REPORT reads it

Run = Callable[..., "subprocess.CompletedProcess[str]"]


def run_cmd(args: Sequence[str], cwd: str | Path, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(args), cwd=cwd, capture_output=True, text=True, timeout=timeout)


@dataclass(frozen=True)
class BranchPlan:
    delete: list[str]  # merged into origin/main, checked out nowhere
    in_worktree: list[str]  # merged, but some worktree has it checked out


def locked_paths(repo: Path) -> list[str]:
    """Every worktree of `repo` and of its checked-out submodules whose lock still binds (lock_held), agent
    worktrees left out (the sweep judges their locks)."""

    def held(t: Worktree) -> bool:
        return lock_held(t) and not is_agent_lock(t.path, t.lock_reason)

    trees: list[Worktree] = worktrees(repo)
    found = [t.path for t in trees if held(t)]
    for sub in submodule_repos(trees[0].path) if trees else []:
        try:
            found += [t.path for t in worktrees(sub) if held(t)]
        except GitCommandError:
            continue  # the sweep reports a broken submodule and leaves it alone
    return found


def sweep_command(root: Path, keep: Sequence[str]) -> list[str]:
    cmd = [sys.executable, str(root / "factory/agent/worktrees.py"), "sweep", "--keep", str(root)]
    for path in keep:
        cmd += ["--keep", path]
    return cmd


def step(name: str, cmd: list[str], root: Path, timeout: float, run: Run) -> tuple[bool, list[str]]:
    """Run one step; its output lines under a heading, and whether it ended 0."""
    try:
        done = run(cmd, cwd=root, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, [f"{name}: stopped after {timeout:g} s; the next run goes on"]
    except OSError as err:
        return False, [f"{name}: did not run: {err}"]
    lines = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
    if done.returncode != 0:
        return False, [f"{name}: exit {done.returncode}", *lines]
    return True, [f"{name}: {len(lines)} line(s)", *lines]


def tidy(
    root: Path, dry_run: bool, run: Run = run_cmd, landed: str = "", entries: list[dict] | None = None
) -> tuple[bool, list[str]]:
    """Steps 1 and 2 of `run`: the sweep (locked worktrees kept; `landed`: worktrees.py sweep --landed) and the
    progress prune."""
    try:
        keep = locked_paths(root)
    except GitCommandError as err:
        return False, [f"worktree sweep: not run, the worktrees cannot be listed: {err}"]
    extra = ["--dry-run"] if dry_run else []
    landing = ["--landed", landed, "--json"] if landed else ["--json"]
    ok1, swept = step("worktree sweep", sweep_command(root, keep) + extra + landing, root, SWEEP_TIMEOUT, run)
    swept = swept[:1] + unpack_sweep(swept[1:], [] if entries is None else entries)
    if ok1:
        swept[0] = f"worktree sweep: {len(swept) - 1} line(s)"
    if not dry_run:  # the claim lines of worktrees the sweep removed, or that were gone before
        swept += step(
            "stale claims", [sys.executable, str(root / "factory/repo/orient.py"), "drop-stale"], root, GIT_TIMEOUT, run
        )[1]
    ok2, pruned = step(
        "progress prune",
        [sys.executable, str(root / "factory/agent/progress_prune.py"), *extra],
        root,
        PRUNE_TIMEOUT,
        run,
    )
    return ok1 and ok2, swept + pruned


def unpack_sweep(lines: list[str], entries: list[dict]) -> list[str]:
    out: list[str] = []
    for line in lines:
        try:
            data = json.loads(line) if line.startswith("{") else None
        except ValueError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("lines"), list):
            out += [str(text) for text in data["lines"]]
            entries += [e for e in data.get("entries") or [] if isinstance(e, dict)]
        else:
            out.append(line)
    return out


def save_report(entries: Sequence[dict], path: Path) -> list[str]:
    # why: owner_notify.py check reads it (worktrees_kept) and raises one notice per worktree kept over a day
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.write_text(json.dumps(list(entries)), encoding="utf-8")
        os.replace(part, path)
    except OSError as err:
        return [f"worktree sweep: report not saved for the owner notices: {err}"]
    return []


def after_land(
    root: Path = ROOT, run: Run = run_cmd, lock: Path = LOCK, landed: str = "", quiet: Path | None = None
) -> list[str]:
    """The land job's housekeeping after a merge: the sweep and the progress prune, as lines; never raises.
    `landed` is the merged branch once main's push run is green: its worktree goes without the grace wait."""
    ff = fast_forward_main(root, run=run)[1] + refresh_feed(root, run) + warm_golden(root, run)
    try:
        with held(lock) as got:
            if not got:
                return [*ff, "housekeeping: another run holds the lock; the hourly run takes the rest"]
            lines = tidy(root, False, run, landed)[1]
            lines = lines if quiet is None else quiet_sweep(lines, quiet)
            return [*ff, "housekeeping after the merge:", *lines]
    except Exception as err:  # the merge stands whatever happens here
        return [f"housekeeping after the merge not run ({type(err).__name__}: {err})"]


def kept_for_the_shell(lines: Sequence[str], path: str) -> bool:
    # why: a lock, changes or a refused removal keep it after the shell leaves too; the sweep's line says which
    starts = tuple(f"{word} {path}{end}" for word in ("kept", "waiting") for end in (" (", ":"))
    return all("in use by this session" in line for line in lines if line.startswith(starts))


def after_wait(number: int, here: Sequence[str], root: Path = ROOT, run: Run = run_cmd, lock: Path = LOCK) -> list[str]:
    try:
        main = main_checkout(root)
        done = run(["gh", "pr", "view", str(number), "--json", "state,headRefName"], cwd=main, timeout=GIT_TIMEOUT)
        pr = json.loads(done.stdout) if done.returncode == 0 else {}
        if not isinstance(pr, dict) or pr.get("state") != "MERGED" or not pr.get("headRefName"):
            return [f"landed sweep: #{number} is not merged on GitHub (or gh could not say); nothing swept"]
        branch = str(pr["headRefName"])
        with held(lock) as got:
            if not got:
                return ["landed sweep: another housekeeping run holds the lock; the hourly run takes the worktree"]
            cmd = sweep_command(main, [*here, *locked_paths(main)]) + ["--landed", branch]
            lines = step("landed sweep", cmd, main, SWEEP_TIMEOUT, run)[1]
        own = [
            t.path
            for t in worktrees(main)[1:]
            if t.branch == branch and any(at_or_under(h, t.path) for h in here) and kept_for_the_shell(lines, t.path)
        ]
    except Exception as err:  # why: the merge stands; a failed sweep is one line and the hourly run takes it
        return [f"landed sweep not run ({type(err).__name__}: {err})"]
    return lines + [
        f"landed sweep: this shell is inside {p}: cd out of it; make housekeeping then removes it" for p in own
    ]


def plan_branches(repo: Path, run: Run = run_cmd) -> BranchPlan:
    """The local branches merged into origin/main (as last fetched), split by whether a worktree has one out."""
    listed = run(
        ["git", "for-each-ref", "--merged", f"origin/{BASE}", "--format=%(refname:short)", "refs/heads"],
        cwd=repo,
        timeout=GIT_TIMEOUT,
    )
    if listed.returncode != 0:
        raise GitCommandError(f"git for-each-ref failed: {listed.stderr.strip()}")
    out = {t.branch for t in worktrees(repo) if t.branch}
    merged = [b for b in listed.stdout.splitlines() if b and b != BASE]
    return BranchPlan([b for b in merged if b not in out], [b for b in merged if b in out])


def prune_branches(repo: Path, dry_run: bool, run: Run = run_cmd) -> tuple[bool, list[str]]:
    """Step 3 of `run`: fetch origin main, then `git branch -d` each merged branch no worktree has out. A git call
    that cannot run or times out is one line and a failed step."""
    lines: list[str] = []
    try:
        return _prune_branches(repo, dry_run, run, lines)
    except (subprocess.TimeoutExpired, OSError, GitCommandError) as err:
        return False, lines + [f"branches: did not run: {err}"]


def _prune_branches(repo: Path, dry_run: bool, run: Run, lines: list[str]) -> tuple[bool, list[str]]:
    fetched = run(["git", "fetch", "-q", "origin", BASE], cwd=repo, timeout=GIT_TIMEOUT)
    if fetched.returncode != 0:
        lines.append(f"branches: fetch failed, origin/{BASE} as last fetched: {fetched.stderr.strip()}")
    try:
        plan = plan_branches(repo, run)
    except GitCommandError as err:
        return False, lines + [f"branches: not pruned: {err}"]
    if dry_run:
        return True, lines + [f"would delete {b}" for b in plan.delete] + [
            f"branches: would delete {len(plan.delete)}, keep {len(plan.in_worktree)} merged ones a worktree has out"
        ]
    deleted = refused = 0
    for branch in plan.delete:
        done = run(["git", "branch", "-d", branch], cwd=repo, timeout=GIT_TIMEOUT)
        if done.returncode == 0:
            deleted += 1
            lines.append(f"deleted {branch}")
        else:
            refused += 1
            lines.append(f"kept {branch}: {done.stderr.strip()}")
    return True, lines + [
        f"branches: deleted {deleted}, refused {refused}, kept {len(plan.in_worktree)} merged ones a worktree has out"
    ]


@dataclass(frozen=True)
class MainCheckout:
    path: Path
    branch: str | None
    run: Run

    @classmethod
    def of(cls, root: Path, run: Run) -> MainCheckout:
        trees = worktrees(root)
        if not trees:
            raise GitCommandError("git worktree list printed nothing")
        return cls(Path(trees[0].path), trees[0].branch, run)

    def git(self, *args: str) -> str:
        done = self.run(["git", "-C", str(self.path), *args], cwd=self.path, timeout=GIT_TIMEOUT)
        if done.returncode != 0:
            raise GitCommandError(f"git {args[0]} failed: {done.stderr.strip() or f'exit {done.returncode}'}")
        return done.stdout.strip()

    def changes(self) -> list[tuple[str, str]]:
        # why: (path, kind) per changed tracked path; kind "pin" is a submodule whose only change is its commit
        out = []
        for line in self.git("status", "--porcelain=v2", "--untracked-files=no").splitlines():
            parts = line.split(" ", 8)
            if parts[0] == "1" and len(parts) == 9:
                out.append((parts[8], "pin" if parts[1:3] == [".M", "SC.."] else "file"))
            else:
                out.append((parts[-1].split("\t")[0], "file"))  # why: a rename or an unmerged path blocks
        return out

    def moved_pins(self) -> list[str]:
        # why: a merge leaves a checked-out submodule at its old commit (#2977 moved the plugin pin and every land
        # why: after it stopped here); one detached (a branch is checked out on purpose), with no edits, whose commit a
        # why: remote branch holds, moves with nothing lost
        return [
            path
            for path, kind in self.changes()
            if kind == "pin"
            and self.git("-C", path, "rev-parse", "--abbrev-ref", "HEAD") == "HEAD"
            and self.git("-C", path, "for-each-ref", "--contains", "HEAD", "--count=1", "refs/remotes")
        ]

    def blocker(self) -> str:
        if self.branch != BASE:
            return f"on {self.branch or 'a detached HEAD'}, not {BASE}"
        pins = set(self.moved_pins())
        if any(path != FEED and path not in pins for path, _ in self.changes()):
            return "has changes to tracked files"
        for name in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
            if (self.path / self.git("rev-parse", "--git-path", name)).exists():
                return f"{name} is present, an operation is in progress"
        return ""

    def counts(self) -> tuple[int, int]:
        ahead, behind = self.git("rev-list", "--left-right", "--count", f"HEAD...origin/{BASE}").split()
        return int(ahead), int(behind)


def fast_forward_main(root: Path, dry_run: bool = False, run: Run = run_cmd) -> tuple[bool, list[str]]:
    try:
        line = _fast_forward_main(MainCheckout.of(root, run), dry_run)
    except GIT_FAILED as err:
        return False, [f"main checkout: not fast-forwarded ({type(err).__name__}: {err})"]
    return True, [f"main checkout: {line}"]


def _fast_forward_main(main: MainCheckout, dry_run: bool) -> str:
    if why := main.blocker():
        return f"not fast-forwarded: {why}"
    main.git("fetch", "-q", "--no-recurse-submodules", "origin", BASE)  # why: fetch_pin fetches a moved pin
    ahead, behind = main.counts()
    if ahead:
        return f"not fast-forwarded: has {ahead} commit(s) not on origin/{BASE}"
    if dry_run:
        return f"would fast-forward {behind} commit(s) to origin/{BASE}" if behind else f"up to date with origin/{BASE}"
    if behind:
        if main.git("status", "--porcelain", "--untracked-files=no", "--", FEED):
            main.git(
                "checkout", "-q", "--", FEED
            )  # why: the feed is rebuilt after the merge; a changed one could block it
        main.git("merge", "-q", "--ff-only", f"origin/{BASE}")
    done = f"fast-forwarded {behind} commit(s) to origin/{BASE}" if behind else f"up to date with origin/{BASE}"
    return done + update_pins(main)


def https_url(url: str) -> str:
    # why: the main checkout's ssh fetch of a submodule was refused on 2026-12-21 while gh's https login worked
    for prefix in ("git@github.com:", "ssh://git@github.com/"):
        if url.startswith(prefix):
            return "https://github.com/" + url[len(prefix) :]
    return ""


# why: a prompt would hold a land for GIT_TIMEOUT; batch mode fails at once and the https fetch is tried next
BATCH = ("-c", "core.sshCommand=ssh -o BatchMode=yes -o ConnectTimeout=15")
GH_LOGIN = (
    "-c",
    "credential.https://github.com.helper=",
    "-c",
    "credential.https://github.com.helper=!gh auth git-credential",
)
BRANCHES = "+refs/heads/*:refs/remotes/origin/*"  # why: moved_pins asks a remote branch for the commit at the next move


def fetch_pin(main: MainCheckout, path: str) -> None:
    # why: the branches and the pin by the submodule's own URL, then over https with gh's login (its ssh fetch was
    # why: refused on 2026-12-21); raises when neither worked and the pin is not here
    pin = main.git("ls-tree", "HEAD", "--", path).split()[2]
    own = main.git("-C", path, "remote", "get-url", "origin")
    tries = [(own, BATCH)] + ([(https_url(own), GH_LOGIN)] if https_url(own) else [])
    failed: Exception | None = None
    for url, login in tries:
        try:
            main.git("-C", path, *login, "fetch", "-q", url, BRANCHES, pin)
            return
        except GIT_FAILED as err:
            failed = err
    here = ["git", "-C", str(main.path / path), "cat-file", "-e", f"{pin}^{{commit}}"]
    if failed and main.run(here, cwd=main.path, timeout=GIT_TIMEOUT).returncode:
        raise failed


def update_pins(main: MainCheckout) -> str:
    # why: a golden build clones each submodule at the commit's pin from here, so the new pin must be fetched here;
    # why: each submodule on its own, so one that cannot be fetched leaves the others free to move
    moved, failed = [], []
    for path in main.moved_pins():
        try:
            fetch_pin(main, path)
            main.git("submodule", "update", "--no-fetch", "--", path)
            moved.append(path)
        except GIT_FAILED as err:
            failed.append(f"; {path} not moved to its pin ({type(err).__name__}: {err})")
    return (f"; submodule(s) {', '.join(moved)} moved to their pins" if moved else "") + "".join(failed)


def refresh_feed(root: Path, run: Run = run_cmd) -> list[str]:
    # why: rebuilds the build-times feed in the main checkout after a fast-forward so the next deploy carries new points
    # why: with no job of its own; one line, never raises, left alone unless the main checkout is a clean main
    try:
        main = MainCheckout.of(root, run)
        if why := main.blocker():
            return [f"build-times feed: not refreshed: {why}"]
        script = main.path / "www/scripts/build_times_feed.py"
        if not script.is_file():
            return []  # why: a checkout from before the feed (and a test repo) has nothing to refresh
        done = run([sys.executable, str(script)], cwd=main.path, timeout=FEED_TIMEOUT)
        if done.returncode:
            return [f"build-times feed: not refreshed (exit {done.returncode}: {(done.stderr or '').strip()[-120:]})"]
        return ["build-times feed: refreshed in the main checkout"]
    except GIT_FAILED as err:  # why: the flow it rides on must not fail for a feed
        return [f"build-times feed: not refreshed ({type(err).__name__}: {err})"]


def warm_golden(root: Path, run: Run = run_cmd, log: Path = WARM_LOG) -> list[str]:
    # why: D1220-2b96 A item 4; main's golden snapshot is built in the background once the main checkout holds main's
    # why: tip, so a PR's make ready finds its base cached; one line, never raises, only from a clean main checkout
    try:
        main = MainCheckout.of(root, run)
    except GIT_FAILED:
        return []  # why: no main checkout found; the fast-forward's line already says why
    try:
        script = main.path / WARM
        if not script.is_file():
            return []  # why: a checkout from before golden_warm.py (and a test repo) has nothing to start
        if why := main.blocker():
            return [f"golden warm: not started: {why}"]
        if pins := main.moved_pins():  # why: a build would clone the plugin at a pin this checkout cannot check out
            line = f"golden warm: not started: submodule(s) {', '.join(pins)} not at their pins (see the fast-forward)"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a", encoding="utf-8") as out:
                out.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {line}\n")
            return [line]
        done = run([sys.executable, str(script), "start"], cwd=main.path, timeout=GIT_TIMEOUT)
        return [(done.stdout + done.stderr).strip() or f"golden warm: start exit {done.returncode}"]
    except GIT_FAILED as err:  # why: the flow it rides on must not fail for a warm build
        return [f"golden warm: not started ({type(err).__name__}: {err})"]


def main_state(root: Path, run: Run = run_cmd) -> str:
    try:
        main = MainCheckout.of(root, run)
        why = main.blocker()
        ahead, behind = (0, 0) if why else main.counts()
    except GIT_FAILED:
        return ""
    why = why or (f"has {ahead} commit(s) not on origin/{BASE}" if ahead else "")
    if why:
        return f"main checkout: make land and housekeeping will not fast-forward it: {why}"
    return (
        (
            f"main checkout is {behind} behind origin/{BASE}; hooks run from it (make land and housekeeping "
            "fast-forward it)"
        )
        if behind
        else ""
    )


@contextmanager
def held(lock: Path) -> Iterator[bool]:
    """An exclusive lock on `lock` without waiting: True when taken (released on exit), False when another has it."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def trim(log: Path, limit: int = LOG_MAX) -> None:
    """Keep the last half of `log` once it passes `limit` bytes (launchd appends to it and never trims): written to
    a temporary file put in place with os.replace. Standard output and error that pointed at the old file are
    pointed at the new one, so the rest of the run is logged."""
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        old = log.stat()
        if old.st_size <= limit:
            return
        text = log.read_text(encoding="utf-8", errors="replace")
        part = log.with_name(log.name + ".trim")
        part.write_text(text[len(text) // 2 :].split("\n", 1)[-1], encoding="utf-8")
        os.replace(part, log)
        for fd in (1, 2):
            if os.fstat(fd).st_ino == old.st_ino and os.fstat(fd).st_dev == old.st_dev:
                new = os.open(log, os.O_WRONLY | os.O_APPEND)
                os.dup2(new, fd)
                os.close(new)
    except OSError:
        return


def run_all(
    root: Path, dry_run: bool, run: Run = run_cmd, lock: Path = LOCK, log: Path = LOG_DIR / "housekeeping.log"
) -> int:
    with held(lock) as got:
        if not got:
            print("housekeeping: another run holds the lock; nothing done")
            return 0
        trim(log)
        entries: list[dict] = []
        ok, lines = tidy(root, dry_run, run, entries=entries)
        lines += [] if dry_run else save_report(entries, log.with_name(SWEEP_REPORT))
        ok_f, ff_lines = fast_forward_main(root, dry_run, run)
        ff_lines += [] if dry_run else refresh_feed(root, run) + warm_golden(root, run)
        ok_b, branch_lines = prune_branches(main_checkout(root), dry_run, run)
        ok_d, batch_lines = step("dependabot batch", batch_command(root, dry_run), root, BATCH_TIMEOUT, run)
        ok_n, notice_lines = step("owner notices", notify_command(root, dry_run), root, NOTIFY_TIMEOUT, run)
    for line in lines + ff_lines + branch_lines + batch_lines + notice_lines:
        print(line)
    return 0 if ok and ok_f and ok_b and ok_d and ok_n else 1


def batch_command(root: Path, dry_run: bool) -> list[str]:
    script = str(root / "factory/agent/dependabot_batch.py")
    return [sys.executable, script, "--due", *([] if dry_run else ["--land", "--log"])]


def notify_command(root: Path, dry_run: bool) -> list[str]:
    return [sys.executable, str(root / "factory/agent/owner_notify.py"), "check", *(["--dry-run"] if dry_run else [])]


def plist(main: Path, path_env: str, log_dir: Path = LOG_DIR) -> bytes:
    """The launchd agent: `make -C <main> housekeeping` every INTERVAL seconds and at load."""
    log = str(log_dir / "housekeeping.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": ["/usr/bin/make", "-C", str(main), "housekeeping"],
            "WorkingDirectory": str(main),
            "StartInterval": INTERVAL,
            "RunAtLoad": True,
            "ProcessType": "Background",
            "LowPriorityIO": True,
            "EnvironmentVariables": {"PATH": path_env},
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


def install(root: Path, run: Run = run_cmd, agents: Path = AGENTS, log_dir: Path = LOG_DIR) -> int:
    try:  # why: a plist naming a worktree breaks the hourly job once the worktree is swept
        trees = worktrees(root)
    except GIT_FAILED as err:
        print(f"housekeeping install refused: cannot find the main checkout of {root}: {err}", file=sys.stderr)
        return 1
    main = Path(trees[0].path) if trees else root
    target = agents / f"{LABEL}.plist"
    domain = f"gui/{os.getuid()}"
    log_dir.mkdir(parents=True, exist_ok=True)
    agents.mkdir(parents=True, exist_ok=True)
    run(["launchctl", "bootout", f"{domain}/{LABEL}"], cwd=root, timeout=GIT_TIMEOUT)  # an older copy, if loaded
    target.write_bytes(plist(main, os.environ.get("PATH", "/usr/bin:/bin"), log_dir))
    done = run(["launchctl", "bootstrap", domain, str(target)], cwd=root, timeout=GIT_TIMEOUT)
    if done.returncode != 0:
        print(f"wrote {target}; launchctl bootstrap failed: {done.stderr.strip()}", file=sys.stderr)
        return 1
    print(f"installed {target}: make housekeeping every {INTERVAL // 60} minutes; log {log_dir / 'housekeeping.log'}")
    return 0


def uninstall(root: Path, run: Run = run_cmd, agents: Path = AGENTS) -> int:
    target = agents / f"{LABEL}.plist"
    run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], cwd=root, timeout=GIT_TIMEOUT)
    target.unlink(missing_ok=True)
    print(f"removed {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "branches"):
        sub.add_parser(name).add_argument("--dry-run", action="store_true", help="name what would go, change nothing")
    for name in ("plist", "install", "uninstall"):
        sub.add_parser(name)
    landed = sub.add_parser("landed", help="the sweep once make land-wait saw PR N merged")
    landed.add_argument("pr", type=int)
    landed.add_argument("--verbose", action="store_true", help="print every waiting and kept line (VERBOSE=1)")
    a = ap.parse_args(argv)
    root = ROOT
    if a.cmd == "run":
        return run_all(root, a.dry_run)
    if a.cmd == "landed":
        here = [os.getcwd()] + [os.environ["PWD"]] * bool(os.environ.get("PWD"))
        lines = after_wait(a.pr, here, root)
        print("\n".join(lines if a.verbose else quiet_sweep(lines, log_path("landed-sweep", str(a.pr)))))
        return 0
    if a.cmd == "branches":
        ok, lines = prune_branches(main_checkout(root), a.dry_run)
        print("\n".join(lines))
        return 0 if ok else 1
    if a.cmd == "plist":
        sys.stdout.write(plist(main_checkout(root), os.environ.get("PATH", "/usr/bin:/bin")).decode())
        return 0
    return install(root) if a.cmd == "install" else uninstall(root)


if __name__ == "__main__":
    sys.exit(main())
