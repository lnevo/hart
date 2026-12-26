#!/usr/bin/env hart-python
"""Housekeeping between session starts: worktree sweep, progress prune, age prune, branch prune, then owner_notify.py check.

  housekeeping.py run [--dry-run] [--only STEP]  the steps in STEPS, then the notices (make housekeeping; the owner's cron runs it hourly)
  housekeeping.py branches [--dry-run]  delete local branches merged into origin/main that no worktree has checked out

`run` works on the repository of the folder it runs from, judged from its main checkout:
1. `factory/agent/worktrees.py sweep` with `--keep` for the folder it runs from and for every worktree whose lock
   still binds (worktrees.lock_held: its session runs, or it changed within LOCK_IDLE; of the repo and of each
   checked-out submodule), so a worktree a live session holds is never touched; a dead session's lock is judged by
   the sweep's own rule. A Claude Code agent worktree (worktree_busy.is_agent_lock) is left to the sweep's rule even
   under a live lock: the sweep removes it once its PR is merged, it is clean and nothing runs in it, and keeps it
   otherwise. The sweep also keeps any worktree a live process uses (worktree_busy.py). It never removes the main
   checkout or a worktree with changes, and keeps a just-merged one for its 30-minute grace (a later hourly run takes
   it).
2. `factory/agent/progress_prune.py`.
3. The branch prune: `git fetch -q origin main` (it moves only origin/main), then `git branch -d` for each local
   branch that `git for-each-ref --merged origin/main` lists, except main and any branch checked out in a worktree.
   `git branch -d` refuses a branch not merged into its upstream (or the main checkout's HEAD when it has none), so a
   refusal is one line and the branch stays. Remote branches are never touched. A git call that fails to run or
   times out ends the step with one "branches: did not run" line.
Only fast_forward_main changes a working tree. A dry run fetches, trims and records nothing. A step that fails is one line, a record in last.json and the next
still runs; the exit is 1 when one failed, a failed fetch or fast-forward included. Runs that overlap take LOCK; the second one prints a line and exits 0.
The log trim (below) and age_prune.py run under that lock.

The owner's cron runs `make -C <main checkout> housekeeping` hourly, logging to LOG_DIR/housekeeping.log, which a run
trims to its last half once it passes LOG_MAX bytes (a new file put in place with os.replace; the run's own output
then goes to the new file).
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

hartlib.root.use("factory/agent")
import age_prune  # noqa: E402
from worktrees import GitCommandError, Worktree, lock_held, submodule_repos, worktrees  # noqa: E402
from worktree_busy import is_agent_lock  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
GIT_FAILED = (
    GitCommandError,
    OSError,
    subprocess.SubprocessError,
    ValueError,
)  # why: git failed, timed out or misprinted
LOG_DIR = Path.home() / ".cache/hart/housekeeping"
LOG_MAX = 1_000_000
LOCK = LOG_DIR / "housekeeping.lock"
SWEEP_TIMEOUT = 600
PRUNE_TIMEOUT = 120
NOTIFY_TIMEOUT = 180
GIT_TIMEOUT = 120
FEED_TIMEOUT = 300  # why: a warm feed run asks GitHub for new runs only (about 3 s); a cold cache saves the run list before it reads jobs, so a timed-out first run still leaves the next hour a warm start
BASE = "main"
WARM = "factory/agent/golden_warm.py"  # why: started after each fast-forward (warm_golden)
WARM_LOG = Path.home() / ".cache/hart/golden-warm.log"  # why: golden_warm.LOG, where a warm that did not start says why
SWEEP_REPORT = "sweep.json"  # why: beside the log, where owner_notify.SWEEP_REPORT reads it
LAST = "last.json"  # why: one record per step, beside the log; orient.py reads it through failed_steps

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


def tidy(root: Path, dry_run: bool, run: Run = run_cmd, entries: list[dict] | None = None) -> tuple[bool, list[str]]:
    """Steps 1 and 2 of `run`: the sweep (locked worktrees kept) and the progress prune."""
    try:
        keep = locked_paths(root)
    except GitCommandError as err:
        return False, [f"worktree sweep: not run, the worktrees cannot be listed: {err}"]
    extra = ["--dry-run"] if dry_run else []
    ok1, swept = step("worktree sweep", sweep_command(root, keep) + extra + ["--json"], root, SWEEP_TIMEOUT, run)
    swept = swept[:1] + unpack_sweep(swept[1:], [] if entries is None else entries)
    if ok1:
        swept[0] = f"worktree sweep: {len(swept) - 1} line(s)"
    ok2, pruned = step(
        "progress prune",
        [sys.executable, str(root / "factory/agent/progress_prune.py"), *extra],
        root,
        PRUNE_TIMEOUT,
        run,
    )
    return ok1 and ok2, pruned + swept if ok1 and not ok2 else swept + pruned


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
    fetched = None if dry_run else run(["git", "fetch", "-q", "origin", BASE], cwd=repo, timeout=GIT_TIMEOUT)
    if fetched and fetched.returncode != 0:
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
        if any(path not in pins for path, _ in self.changes()):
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
    if not dry_run:
        main.git("fetch", "-q", "--no-recurse-submodules", "origin", BASE)  # why: fetch_pin fetches a moved pin
    ahead, behind = main.counts()
    if ahead:
        return f"not fast-forwarded: has {ahead} commit(s) not on origin/{BASE}"
    if dry_run:
        return f"would fast-forward {behind} commit(s) to origin/{BASE}" if behind else f"up to date with origin/{BASE}"
    if behind:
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
    # why: with no job of its own; one line, never raises; the feed is gitignored, so a rebuild never dirties the checkout
    try:
        main = MainCheckout.of(root, run)
        script = main.path / "www/scripts/build_times_feed.py"
        if not script.is_file():
            return []  # why: a checkout from before the feed (and a test repo) has nothing to refresh
        done = run([sys.executable, str(script)], cwd=main.path, timeout=FEED_TIMEOUT)
        if done.returncode:
            return [f"build-times feed: not refreshed (exit {done.returncode}: {(done.stderr or '').strip()[-120:]})"]
        return ["build-times feed: refreshed in the main checkout"]
    except GIT_FAILED as err:  # why: the flow it rides on must not fail for a feed
        return [f"build-times feed: not refreshed ({type(err).__name__}: {err})"]


def warm_golden(root: Path, run: Run = run_cmd, log: Path = WARM_LOG) -> tuple[bool, list[str]]:
    # why: D1220-2b96 A item 4; main's golden snapshot is built in the background once the main checkout holds main's
    # why: tip, so a PR's make ready finds its base cached; one line, never raises, only from a clean main checkout
    try:
        main = MainCheckout.of(root, run)
    except GIT_FAILED:
        return True, []  # why: no main checkout found; the fast-forward's line already says why
    try:
        script = main.path / WARM
        if not script.is_file():
            return True, []  # why: a checkout from before golden_warm.py (and a test repo) has nothing to start
        if why := main.blocker():
            return True, [f"golden warm: not started: {why}"]
        if pins := main.moved_pins():  # why: a build would clone the plugin at a pin this checkout cannot check out
            line = f"golden warm: not started: submodule(s) {', '.join(pins)} not at their pins (see the fast-forward)"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a", encoding="utf-8") as out:
                out.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {line}\n")
            return True, [line]
        done = run([sys.executable, str(script), "start"], cwd=main.path, timeout=GIT_TIMEOUT)
        return not done.returncode, [
            (done.stdout + done.stderr).strip() or f"golden warm: start exit {done.returncode}"
        ]
    except GIT_FAILED as err:  # why: the flow it rides on must not fail for a warm build
        return False, [f"golden warm: not started ({type(err).__name__}: {err})"]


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
    """Keep the last half of `log` once it passes `limit` bytes (cron appends to it and never trims): written to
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


@dataclass(frozen=True)
class Job:
    root: Path
    dry_run: bool
    run: Run
    log: Path


def sweep_step(job: Job) -> tuple[bool, list[str]]:
    entries: list[dict] = []
    ok, lines = tidy(job.root, job.dry_run, job.run, entries=entries)
    return ok, lines + ([] if job.dry_run else save_report(entries, job.log.with_name(SWEEP_REPORT)))


def main_step(job: Job) -> tuple[bool, list[str]]:
    return fast_forward_main(job.root, job.dry_run, job.run)


def feed_step(job: Job) -> tuple[bool, list[str]]:
    lines = [] if job.dry_run else refresh_feed(job.root, job.run)
    return not any("not refreshed" in line for line in lines), lines


def warm_step(job: Job) -> tuple[bool, list[str]]:
    return (True, []) if job.dry_run else warm_golden(job.root, job.run)


def age_step(job: Job) -> tuple[bool, list[str]]:
    return age_prune.prune(main_checkout(job.root), job.log.parent.parent, time.time(), job.dry_run)


def branch_step(job: Job) -> tuple[bool, list[str]]:
    return prune_branches(main_checkout(job.root), job.dry_run, job.run)


def notice_step(job: Job) -> tuple[bool, list[str]]:
    return step("owner notices", notify_command(job.root, job.dry_run), job.root, NOTIFY_TIMEOUT, job.run)


@dataclass(frozen=True)
class Step:
    name: str
    do: Callable[[Job], tuple[bool, list[str]]]
    exits: bool = True  # why: the feed and the warm build never changed the exit code
    stops: bool = False  # why: main's run died on a sweep that raised, and no later step ran


STEPS = (
    Step("sweep", sweep_step, stops=True),
    Step("main-checkout", main_step),
    Step("feed", feed_step, exits=False),
    Step("golden-warm", warm_step, exits=False),
    Step("age-prune", age_step),  # why: after the feed, which reads the land logs it deletes
    Step("branches", branch_step),
    Step("owner-notices", notice_step),
)


def attempt(item: Step, job: Job) -> tuple[bool, list[str], bool]:
    try:
        return *item.do(job), False
    except Exception as err:
        return False, [f"{item.name}: stopped ({type(err).__name__}: {err})"], True


def read_last(path: Path) -> dict[str, dict]:
    try:
        steps = json.loads(path.read_text(encoding="utf-8"))["steps"]
        found = dict((s.name, steps[s.name]) for s in STEPS if s.name in steps)
        for rec in found.values():
            datetime.fromisoformat(rec["time"])
            if not isinstance(rec["ok"], bool):
                raise TypeError("ok is not true or false")
    except (KeyError, TypeError, RecursionError) as err:
        raise ValueError(f"wrong shape: {type(err).__name__}") from err
    if not found:
        raise ValueError("no step in it")
    return found


def save_last(path: Path, records: dict[str, dict], keep: bool) -> list[str]:
    old: dict[str, dict] = {}
    said: list[str] = []
    if keep:
        try:
            old = read_last(path)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as err:
            said = [f"housekeeping: {path.name} cannot be read ({err}); starting a fresh one"]
    merged = old | records
    steps = dict((s.name, merged[s.name]) for s in STEPS if s.name in merged)
    try:
        part = path.with_name(path.name + ".part")
        part.write_text(json.dumps({"steps": steps}, indent=1), encoding="utf-8")
        os.replace(part, path)
    except OSError as err:
        said.append(f"housekeeping: {path.name} not saved: {err}")
    return said


def failed_steps(last: Path | None = None, now: datetime | None = None) -> list[str]:
    """Orient's lines: the failed steps with their times, an unreadable file, a newest record over 24 hours old."""
    path = last or LOG_DIR / LAST
    try:
        steps = read_last(path)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return [f"housekeeping: {path} cannot be read or has a wrong shape; the next hourly run writes it again"]
    out = [f"{name} failed at {rec['time']}" for name, rec in steps.items() if not rec["ok"]]
    out = [f"housekeeping: {', '.join(out)}; see ~/.cache/hart/housekeeping/housekeeping.log"] if out else []
    newest = max(datetime.fromisoformat(rec["time"]).astimezone() for rec in steps.values())
    if (now or datetime.now().astimezone()) - newest > timedelta(hours=24):
        out.append(f"housekeeping: the newest record in {path} is from {newest:%Y-%m-%d %H:%M}, over 24 hours ago")
    return out


def run_all(
    root: Path,
    dry_run: bool,
    run: Run = run_cmd,
    lock: Path = LOCK,
    log: Path = LOG_DIR / "housekeeping.log",
    only: str | None = None,
) -> int:
    job = Job(root, dry_run, run, log)
    chosen = [s for s in STEPS if only in (None, s.name)]
    printed: list[str] = []
    records: dict[str, dict] = {}
    ok_all = True
    with held(lock) as got:
        if not got:
            print("housekeeping: another run holds the lock; nothing done")
            return 0
        if not dry_run:
            trim(log)
        for item in chosen:
            ok, lines, raised = attempt(item, job)
            printed += lines
            ok_all = ok_all and (ok or not item.exits)
            first = "\n".join(lines).splitlines()[:1]
            records[item.name] = {
                "ok": ok,
                "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "line": first[0] if first else "",
            }
            if raised and item.stops:
                break
        if not dry_run:
            printed += save_last(log.with_name(LAST), records, keep=only is not None)
        printed += [f"housekeeping: dry run; origin/{BASE} is as last fetched, nothing is fetched"] * dry_run
    for line in printed:
        print(line)
    return 0 if ok_all else 1


def notify_command(root: Path, dry_run: bool) -> list[str]:
    return [sys.executable, str(root / "factory/agent/owner_notify.py"), "check", *(["--dry-run"] if dry_run else [])]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "branches"):
        sub.add_parser(name).add_argument("--dry-run", action="store_true", help="name what would go, change nothing")
    sub.choices["run"].add_argument("--only", choices=[s.name for s in STEPS], help="run this one step")
    a = ap.parse_args(argv)
    root = ROOT
    if a.cmd == "run":
        return run_all(root, a.dry_run, only=a.only)
    ok, lines = prune_branches(main_checkout(root), a.dry_run)  # why: "branches" is the one command left
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
