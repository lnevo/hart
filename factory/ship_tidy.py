from __future__ import annotations

import contextlib
import math
import os
import re
import shlex
import shutil
import subprocess
import time
from collections.abc import Callable
from datetime import datetime, UTC
from functools import cached_property
from pathlib import Path

from hartlib.core.paths import main_checkout
import job_record
import ship_locks
from ship_base import PY, ShipError, cause, git, run, say
from ship_decide import ASK_AGAIN, HELD_LOCK, UNREAD, Facts, Was, age_of, decide, first_change, known
from ship_decide import READ_FILES, READ_QUIET, Verdict, moved_on
from ship_locks import git_in, linked, stray
from ship_prs import GH_TIMEOUT, Tree, ask, by_branch, left, merged_at, open_pr
from ship_report import CLOSED, HOLD_AFTER, LEFT_AFTER, NO_PR, PARTLY, QUIET, WAITING, doubt, DOUBTS, verdict

RESCUE = "refs/rescue/"
SUBMODULES = ("external/model-railroad-skills",)
HELD, NOTE = ship_locks.HELD, "how-to-put-it-back.txt"
LSOF_PATH = "/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin:/opt/homebrew/bin"  # why: cron's PATH has no /usr/sbin
STOPPED = frozenset(
    "CHERRY_PICK_HEAD MERGE_HEAD REVERT_HEAD BISECT_START BISECT_LOG rebase-merge rebase-apply sequencer".split()
) | {"index.lock"}
STRAY_AFTER = 30 * 60  # why: git may list a folder by then
PIN = re.compile(r"[ M]{2} (.+)")
BUDGET = 20  # why: make land and make wt-sweep wait for it, and one removal can take 10 s


class OutOfTime(ShipError):
    pass


def told[T](read: Callable[..., T], *args: object) -> T | ShipError:
    """What `read` gives, or the error that says why it could not; decide() raises it if no earlier reason holds."""
    try:
        return read(*args)
    except ShipError as exc:
        return exc


class Look:
    """One reading of a worktree: nothing is read twice in it, and to read a thing again takes a new Look."""

    def __init__(self, main: Path, tree: Tree) -> None:
        self.main, self.tree = main, tree
        self.seen: Facts | None = None

    @cached_property
    def gitdir(self) -> Path:
        return git_dir(self.tree)

    @cached_property
    def on_main(self) -> bool:
        ancestor = ("git", "merge-base", "--is-ancestor", self.tree.head, "origin/main")
        done = subprocess.run(ancestor, cwd=self.main, capture_output=True, timeout=left(self.tree))
        return done.returncode == 0

    @cached_property
    def trees(self) -> list[Tree]:
        return registered(self.main, left(self.tree))

    @cached_property
    def links(self) -> dict[str, str]:
        try:
            return gitlinks(self.tree.path, self.tree.deadline)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ShipError(cause(exc)) from exc

    @cached_property
    def risk(self) -> str:
        try:
            return submodule_risk(self.tree, self.gitdir, self.links)
        except ShipError as exc:
            return f"submodule its submodules cannot be read ({exc})"

    @cached_property
    def status(self) -> tuple[str, ...]:
        return status_lines(self.tree)

    @cached_property
    def pins(self) -> frozenset[str]:
        """The status lines of submodules that only stand at another commit, with no work of their own."""
        found = {line: m[1] for line in self.status if (m := PIN.fullmatch(line))}
        moved = frozenset(line for line, rel in found.items() if rel in self.links) if found else frozenset()
        return moved if moved and not self.risk else frozenset()

    @cached_property
    def changes(self) -> tuple[str, ...]:
        return tuple(line for line in self.status if line not in self.pins)

    def every_change(self) -> tuple[str, ...]:
        # why: a forced removal looks at no submodule, and a setting can hide its changes from the tree's own status
        inside = [self.tree.path / rel for rel in self.links if entries(self.tree.path / rel)]
        return (*self.changes, *(line for path in inside for line in status_lines(self.tree._replace(path=path))))

    @cached_property
    def files(self) -> str:
        """Why files that git status does not show keep the worktree: a submodule's, a real mirror, a repository."""
        return self.risk or ship_locks.mirror_why(self.tree.path) or inner_repository(self.tree, self.links)

    def weigh(self, facts: Facts, hold: bool = False) -> tuple[Facts, Verdict]:
        """What decide() says; a slow walk of the files runs only once decide() has come to it."""
        while (verdict := decide(facts, hold)).why in (READ_FILES, READ_QUIET):
            if verdict.why == READ_FILES:
                facts = facts._replace(files=told(lambda: self.files))
            else:
                facts = facts._replace(quiet=told(unsettled, self.tree, self.gitdir))
        return facts, verdict

    def facts(self, hold: bool = False, last: bool = False, quiet: str | None = None) -> Facts:
        """The record decide() judges, but for GitHub's answer. The `last` look before a removal or a move runs the
        slow checks first, so that git status, HEAD and the lock are read right before the act."""
        tree, here = self.tree, Path.cwd().resolve()
        process = told(process_in, tree.path, left(tree, 10)) if last else None
        inner = told(lambda: tuple(str(t.path) for t in self.trees if tree.path in t.path.parents))
        found = Facts(
            here=here == tree.path or here.is_relative_to(tree.path),
            link=tree.path.is_symlink(),
            place=linked(tree.path.parent),
            branch=tree.branch or ("detached on origin/main" if self.on_main else ""),
            inner=inner,
            process=process,
        )
        gitdir = told(lambda: self.gitdir)
        if isinstance(gitdir, ShipError):
            return found._replace(stopped=gitdir)
        touched = ship_locks.touched(gitdir)  # why: git status below may refresh the index time this reads
        found = found._replace(
            files=told(lambda: self.files) if last and not hold else None,
            quiet=told(unsettled, tree, gitdir) if last and hold and quiet is None else quiet,
            changes=UNREAD if hold else told(self.every_change if last else lambda: self.changes),
            stopped=stopped_in(gitdir),
            head=head_of(tree) if last else UNREAD,
            last=touched,
        )
        lock = told(lock_in, gitdir)
        return found._replace(
            lock=lock,
            session=ship_locks.session(ship_locks.owner_part(lock)) if isinstance(lock, str) else None,
            now=datetime.now(UTC),
        )


def registered(main: Path, most: float = 120) -> list[Tree]:
    found, cur = [], {}
    for line in [*run(main, "git", "worktree", "list", "--porcelain", timeout=most).splitlines(), ""]:
        key, _, value = line.partition(" ")
        if line:
            cur[key] = value
        elif cur.get("worktree"):
            branch = cur.get("branch", "").removeprefix("refs/heads/")
            found.append(Tree(Path(cur["worktree"]), branch, cur.get("HEAD", ""), cur.get("locked", "")))
            cur = {}
    if not found:  # why: git always lists the main checkout
        raise ShipError("git worktree list is empty")
    return found


def in_place(main: Path, tree: Tree) -> bool:
    return tree.path.parent == main / ".claude/worktrees"


def idle_on_main(look: Look) -> str:
    """When a worktree with nothing of its own (HEAD on origin/main, no merged PR) was last touched, once idle."""
    tree = look.tree
    try:
        if not tree.head or not look.on_main:
            return ""
    except (OSError, subprocess.SubprocessError) as exc:
        doubt(f"cannot tell if {tree.path.name} is on origin/main ({exc})")
        return ""
    gitdir = tree.path / ".git"
    try:
        if gitdir.is_file():
            gitdir = Path(gitdir.read_text().split("gitdir:", 1)[1].strip())
    except (OSError, ValueError, IndexError):
        return ""
    stamp = ship_locks.idle_stamp(tree.path, gitdir)
    # why: a detached one is a review's or a trial's; its session may read it for hours and touch nothing
    return stamp if tree.branch or (age_of(stamp, time.time()) or 0) >= HOLD_AFTER else ""


def entries(folder: Path) -> list[str]:
    try:
        return os.listdir(folder)
    except FileNotFoundError:
        return []


def gitlinks(work: Path, deadline: float = math.inf) -> dict[str, str]:
    rows = ship_locks.read_git(work, "ls-files", "-s", "-z", deadline=deadline).split("\0")
    return {row.split("\t", 1)[1]: row.split()[1] for row in rows if row.startswith("160000 ")}


def stored_repos(home: Path) -> set[Path]:
    found = set()

    def fail(exc: OSError) -> None:
        if not isinstance(exc, FileNotFoundError):
            raise exc

    for folder, dirs, files in os.walk(home, onerror=fail):
        if files:  # why: a git dir always has files, and a broken one must be found too
            found.add(Path(folder))
            dirs.clear()
    return found


def lacking(clone: Path, commits: list[str]) -> list[str]:
    """Those of the commits that the main checkout's own clone of the submodule does not hold."""
    if not commits or not (clone / ".git").exists():
        return commits
    argv, names = ("git", "cat-file", "--batch-check"), "\n".join(commits)
    try:
        done = subprocess.run(argv, cwd=clone, input=names, capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired as exc:
        raise ShipError(doubt("cannot tell which commits the main checkout's clone holds")) from exc
    if done.returncode:
        return commits
    return [row.split()[0] for row in done.stdout.splitlines() if row.endswith(" missing")]


def own_work(repo: Path, clone: Path) -> str:
    """What the submodule's repository holds that neither its remote nor the main checkout's clone of it does."""
    if entries(repo / "worktrees"):
        return "has worktrees of its own"
    here = ("--git-dir=.", "--work-tree=.")  # why: a deinitialized one still names the checkout that is gone
    if ship_locks.read_git(repo, *here, "for-each-ref", "refs/stash"):
        return "has a stash"
    read = ship_locks.read_git
    if not (lost := lacking(clone, read(repo, *here, "rev-list", "--all", "--reflog", "--not", "--remotes").split())):
        return ""
    written = "--format=%ae %at %s"  # why: an amend or a rebase keeps these, so an earlier draft of held work has them
    theirs = read(clone, "log", written, "--all") if (clone / ".git").exists() else ""
    held = set((read(repo, *here, "log", written, "--remotes") + theirs).splitlines())
    named = set(read(repo, *here, "rev-list", "--all", "--not", "--remotes").split())
    lost = [c for c in lost if c in named or read(repo, *here, "log", "-1", written, c).strip("\n") not in held]
    return f"has commit {lost[0][:12]} that neither its remote nor the main checkout's clone holds" if lost else ""


def submodule_risk(tree: Tree, gitdir: Path | None = None, links: dict[str, str] | None = None) -> str:
    # why: a forced removal deletes each submodule's git dir, with its branches and stash
    top, name = tree.path.resolve(), "its submodules"
    try:
        gitdir = git_dir(tree) if gitdir is None else gitdir
        home = gitdir / "modules"
        repos = {os.path.relpath(repo, home): repo for repo in stored_repos(home)}
        for name in gitlinks(top) if links is None else links:
            sub = top / name
            files = entries(sub)
            if not files:
                continue
            if ".git" not in files:
                return f"{name} has files but no repository"
            repo, work = ship_locks.read_git(sub, "rev-parse", "--absolute-git-dir", "--show-toplevel").splitlines()
            if work != str(sub):
                return f"{name} is not the checkout of its own repository ({repo})"
            if rows := ship_locks.changes(sub, tree.deadline):
                return f"{name} has changes: {rows[0]}"
            repos[name] = Path(repo)
        for name, repo in repos.items():
            if risk := own_work(repo, gitdir.parents[2] / name):
                return f"{name} {risk}"
    except (OSError, ValueError, subprocess.SubprocessError, ShipError) as exc:
        return f"submodule {name} cannot be read ({cause(exc)})"
    return ""


def process_in(path: Path, most: float = 10, mine: str = ".git") -> str:
    # why: fail closed; a lsof that cannot run or finish leaves the worktree in place
    unsure, me = "cannot tell if a process uses it", str(os.getpid())
    if (lsof := shutil.which("lsof", path=LSOF_PATH)) is None:
        return f"{unsure} (no lsof)"
    try:
        with (path / mine).open("rb"):  # why: lsof exits 1 with no words on "none" and on failure; it must list this
            done = subprocess.run([lsof, "-t", "+D", str(path)], capture_output=True, text=True, timeout=most)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return f"{unsure} ({type(exc).__name__})"
    if done.returncode not in (0, 1):  # why: below 0 a signal ended it, and its list may be cut short
        return f"{unsure} (lsof ended with {done.returncode})"
    if done.stderr.strip():
        return f"{unsure} (lsof: {done.stderr.strip().splitlines()[0][:80]})"
    pids = done.stdout.split()
    if me not in pids:
        return f"{unsure} (lsof did not list the sweep's own open file)"
    return next((f"process {p} uses it" for p in pids if p != me and not file_watcher(p)), "")


def file_watcher(pid: str) -> bool:
    """Whether it is git's own file watcher, which ends by itself once its tree is gone."""
    try:
        done = subprocess.run(["ps", "-ww", "-o", "command=", "-p", pid], capture_output=True, text=True, timeout=10)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    ours = os.path.basename(done.stdout.partition(" ")[0]) == "git"
    return done.returncode == 0 and ours and done.stdout.rstrip("\n").endswith(" fsmonitor--daemon run")


def stopped_in(gitdir: Path) -> str:
    try:
        found = STOPPED.intersection(os.listdir(gitdir))
    except OSError as exc:
        return doubt(f"cannot tell if a git operation is stopped in it ({exc})")
    return f"a git operation is under way or stopped part way in it ({min(found)})" if found else ""


def why_kept(look: Look, quiet: bool = True) -> str:
    """Why the last look keeps the worktree; `quiet` says whether a tree to be moved must be a day without a change."""
    numbers, held = told(open_pr, look.main, look.tree), bool(look.tree.hold)
    facts = look.facts(held, last=True, quiet=None if quiet else "")
    return decide(facts._replace(open=numbers), held).why


def git_dir(tree: Tree) -> Path:
    return Path(run(tree.path, "git", "rev-parse", "--absolute-git-dir", timeout=left(tree)))


def head_of(tree: Tree) -> tuple[str, ...]:
    words = ("rev-parse", "HEAD", "--symbolic-full-name", "HEAD")
    return tuple(git_in(tree.path, *words, most=left(tree, 10)).split())


def lock_in(gitdir: Path) -> str | None:
    """The worktree's lock text (it may be empty), or None when it has no lock."""
    try:
        return (gitdir / "locked").read_text().strip()
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise ShipError(f"lock unreadable ({exc})") from exc


def lock_now(tree: Tree) -> str | None:
    return lock_in(git_dir(tree))


def status_lines(tree: Tree) -> tuple[str, ...]:
    try:
        return tuple(ship_locks.changes(tree.path, tree.deadline))
    except (OSError, subprocess.SubprocessError) as exc:
        how = "did not finish" if isinstance(exc, subprocess.SubprocessError) else "failed"
        raise ShipError(f"git status {how} ({cause(exc)})") from exc


def inner_repository(tree: Tree, links: dict[str, str] | None = None) -> str:
    try:
        own = {str(tree.path / rel / ".git") for rel in ("", *(gitlinks(tree.path) if links is None else links))}
        found = ship_locks.inner_repository(tree.path, own, tree.deadline)
    except TimeoutError as exc:
        raise OutOfTime(f"{tree.path.name} is kept: {exc}") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        return doubt(f"cannot tell if it holds a repository ({cause(exc)})")
    return f"changes: {found} holds a repository of its own" if found else ""


def rescue(main: Path, tree: Tree) -> str:
    """The new or matching rescue ref that holds the worktree's head; a ref that holds another commit is never moved."""
    name, why = RESCUE + tree.branch, ""
    for ref in (name, f"{name}-{datetime.now(UTC):%Y%m%d-%H%M%S}"):
        try:
            if git_in(main, "rev-parse", "--verify", "-q", ref) != tree.head:
                git(main, "update-ref", ref, tree.head, "")
        except ShipError as exc:
            why = cause(exc)
            continue
        if git_in(main, "rev-parse", "--verify", "-q", ref) == tree.head:
            return ref
        why = f"{ref} does not hold {tree.head[:12]}"
    raise ShipError(f"{tree.path.name} is kept: its unpushed commits could not be saved ({why})")


def late_why(tree: Tree, lock: str | None) -> str:
    """Why a held worktree is no longer the one the checks passed: a git operation, another HEAD or another lock."""
    gitdir = git_dir(tree)
    return stopped_in(gitdir) or moved_on(head_of(tree), lock_in(gitdir), Was(tree.head, tree.branch, lock))


def unsettled(tree: Tree, gitdir: Path) -> str:
    """Why a worktree with changes is not moved yet: something in it or in its git folder changed in the last day."""
    try:
        last = ship_locks.newest(tree.path, gitdir, tree.deadline)
    except TimeoutError as exc:
        raise OutOfTime(str(exc)) from exc
    except OSError as exc:
        return doubt(f"cannot tell when it last changed ({exc})")
    except ValueError as exc:
        return str(exc)
    return QUIET if time.time() - last < HOLD_AFTER else ""


def bad_place(root: Path) -> str:
    outer = next((p for p in (root, *root.parents) if (p / ".git").exists()), None)
    return linked(root) or (f"the hold folder {root} is inside the checkout {outer}" if outer else "")


def owns(work: Path, gitdir: Path) -> bool:
    return (work / ".git").read_bytes().rstrip(b"\n") == os.fsencode(f"gitdir: {gitdir}")


def point(gitdir: Path, work: Path) -> None:
    """Tell git the worktree's new place; one rename, so a stop leaves the old place or the new one, never a part."""
    part = gitdir / "gitdir.part"
    part.write_bytes(os.fsencode(f"{work}/.git\n"))
    os.replace(part, gitdir / "gitdir")


def worktree_git(main: Path, tree: Tree, *args: str) -> None:
    run(main, "git", "worktree", *args, timeout=left(tree))


def relock(main: Path, tree: Tree, old: str | None, new: str | None) -> None:
    """Change the worktree's lock text; ShipError when it does not hold `old` or another lock came in between."""
    if lock_now(tree) != old:
        raise ShipError("its lock changed after the check")
    if old is not None:
        worktree_git(main, tree, "unlock", str(tree.path))
    if new is not None:
        worktree_git(main, tree, "lock", "--reason", new, str(tree.path))


def checked_again(main: Path, tree: Tree, gitdir: Path) -> str:
    look = Look(main, tree)
    now = next((t for t in look.trees if t.path == tree.path), None)
    if now is None or now[:3] != tree[:3] or not owns(tree.path, gitdir):
        return f"it is no longer the worktree that was checked, or its .git file does not name {gitdir}"
    return why_kept(look)


def how_back(main: Path, tree: Tree, spot: Path) -> str:
    old, again = str(tree.path), ("git", "-C", str(main), "worktree")
    steps = (("mv", str(spot / "tree"), old), (*again, "repair", old), (*again, "unlock", old))
    return (
        f"The worktree sweep moved {tree.path.name} here whole: its PR merged {tree.hold} and it had uncommitted work.\n"
        f"Branch: {tree.branch}\nHEAD: {tree.head}\nOld path: {old}\n"
        "It is still a worktree of the repository, locked. 30 days after the move it is deleted, with its unsaved and\n"
        "ignored files, commits on no branch and its submodules' own commits; an unmerged branch is kept. With a\n"
        "submodule in it, git status fails here and works at the old path. To put it back, run the three commands. If\n"
        "that path is taken, use another free path in all three; with a submodule in the tree, free the old path instead.\n"
        + "".join(f"{shlex.join(step)}\n" for step in steps)
    )


def hold(main: Path, tree: Tree, lock: str | None, gitdir: Path) -> str:
    """Lock the worktree, check it again, move it whole under HELD with one rename and tell git its new place."""
    root, mine = Path.home() / HELD, f"{HELD_LOCK} was {tree.path}"
    spot = root / f"{tree.path.name}-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    if why := bad_place(root):
        raise ShipError(why)
    try:
        root.mkdir(parents=True, exist_ok=True)
        with ship_locks.gate(main):
            spot.mkdir()
            try:
                relock(main, tree, lock, mine)
                if why := checked_again(main, tree, gitdir):
                    raise ShipError(why)
                ship_locks.save_progress(tree.path, main, ())
                (spot / NOTE).write_text(how_back(main, tree, spot), encoding="utf-8")
                if lock_now(tree) != mine:
                    raise ShipError("its lock changed after the check")
                if time.monotonic() > tree.deadline:
                    raise OutOfTime("out of time")
                os.rename(tree.path, spot / "tree")
            except (OSError, ShipError):
                with contextlib.suppress(OSError):
                    (spot / NOTE).unlink(missing_ok=True)
                    spot.rmdir()
                with contextlib.suppress(ShipError):  # why: a lock that stays is taken over by the next sweep
                    relock(main, tree, mine, lock)
                raise
            said = f"moved {tree.path.name} whole to {spot}; {NOTE} there says how to put it back"
            try:  # why: inside the gate, as in mend(); a failure undoes no move
                point(gitdir, spot / "tree")
            except OSError as exc:
                said += f"; git does not know its new place yet, the next sweep tells it ({exc})"
    except OSError as exc:
        raise ShipError(f"it could not be moved to {spot} ({exc})") from exc
    job_record.end(*filter(None, (tree.branch, tree.path.name)))
    return said


def astray(tree: Tree) -> bool:
    return HELD_LOCK in tree.lock and not (tree.path / ".git").exists()


def mend(main: Path, listed: list[Tree], dry: bool = False) -> list[str]:
    """Tell git the place of each held worktree whose sweep stopped right after the rename."""
    if not any(map(astray, listed)):
        return []
    lines, knows = [], "would know" if dry else "knows"
    try:
        with ship_locks.gate(main, dry):
            lost = {f"{t.path}/.git": t.path for t in registered(main, left(listed[0])) if astray(t)}
            for work in sorted((Path.home() / HELD).glob("*/tree")):
                with contextlib.suppress(OSError):  # why: the tree stays in `lost` and gets the line below
                    named = Path(os.fsdecode((work / ".git").read_bytes()).strip())
                    gitdir = main / ".git/worktrees" / named.name
                    old = os.fsdecode((gitdir / "gitdir").read_bytes()).strip()
                    if old in lost and owns(work, gitdir):
                        if not dry:
                            point(gitdir, work)
                        lines.append(f"held worktree {lost.pop(old)}: git {knows} its new place again")
    except ship_locks.GateShut as exc:
        return [f"held worktrees: not looked at ({exc})"]
    return lines + [f"held worktree {path}: not found under the hold folder" for path in lost.values()]


def take_down(main: Path, tree: Tree, seen: Facts) -> None:
    """Remove the worktree if a new look at every fact but GitHub's answer, which was asked just before, lets it go."""
    look, lock = Look(main, tree), known(seen.lock)
    try:  # why: git itself refuses a submodule that comes after this line, and the look below sees one that is here
        submodule = (look.gitdir / "modules").is_dir() or any((tree.path / r / ".git").exists() for r in SUBMODULES)
        facts = look.facts(last=True)._replace(open=seen.open)
        submodule = submodule or bool(look.pins)
        if why := decide(facts, was=Was(tree.head, tree.branch, lock)).why:
            raise ShipError(why)
        if late := ship_locks.save_progress(tree.path, main, ()):
            raise ShipError(f"its notes changed after the check: {late[0].name}")
        if lock_in(look.gitdir) != lock:
            raise ShipError("its lock changed after the check")
    except OutOfTime:
        raise
    except (OSError, subprocess.SubprocessError, ShipError) as exc:
        raise ShipError(f"{tree.path.name} is kept: {' '.join(str(exc).splitlines())}") from exc
    if time.monotonic() > tree.deadline:
        raise OutOfTime(f"{tree.path.name} is kept: out of time")
    if lock is not None:
        git(main, "worktree", "unlock", str(tree.path))
    try:
        git(main, "worktree", "remove", *(["--force"] if submodule else []), str(tree.path))
    except ShipError as exc:
        why = cause(exc)
        listed = git_in(main, "worktree", "list", "--porcelain")
        if listed != "?" and f"worktree {tree.path}" not in listed.splitlines():
            raise ShipError(f"{PARTLY} {tree.path.name}: {tree.path} is no longer a worktree ({why})") from exc
        if lock is not None:
            try:
                git(main, "worktree", "lock", "--reason", lock, str(tree.path))
            except ShipError as again:
                why += f"; its lock was not put back ({cause(again)})"
        raise ShipError(f"{tree.path.name} is kept: {why}") from exc


def stopped_on(main: Path, branch: str) -> str:
    home = Path(git(main, "rev-parse", "--absolute-git-dir"))
    names = ("rebase-merge/head-name", "rebase-merge/update-refs", "rebase-apply/head-name", "BISECT_START")
    for path in (base / name for base in (home, *home.glob("worktrees/*")) for name in names):
        try:
            if {branch, f"refs/heads/{branch}"} & set(path.read_text().splitlines()):
                return f"a rebase or bisect uses it ({path})"
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            return doubt(f"cannot tell if a rebase or bisect uses it ({exc})")
    return ""


def drop_branch(main: Path, tree: Tree) -> str:
    """Delete the branch if it still points at the listed head and no worktree uses it; else the words that say why not."""
    if not tree.branch:
        return ""
    ref = f"refs/heads/{tree.branch}"
    now, _, used = git(main, "for-each-ref", "--format=%(objectname) %(worktreepath)", ref).partition(" ")
    if not now:
        return ""
    why = f"it is checked out in {used}" if used else f"it moved to {now[:12]}" if now != tree.head else ""
    why = why or stopped_on(main, tree.branch)
    if not why:
        try:
            git(main, "update-ref", "-d", ref, tree.head)
        except ShipError as exc:
            why = cause(exc)
    if why:
        return f"; branch {tree.branch} kept: {why}"
    git_in(main, "config", "--local", "--remove-section", f"branch.{tree.branch}")
    return ""


def remove(main: Path, tree: Tree, seen: Facts, rule: str = "") -> str:
    try:
        drafts = ship_locks.drafts(tree.path) if known(seen.changes) else {}
        notes = ship_locks.save_progress(tree.path, main, drafts)
        on_remote = ship_locks.read_git(main, "branch", "-r", "--contains", tree.head) if tree.head else ""
        saved = f"; unpushed commits saved as {rescue(main, tree)}" if tree.head and not on_remote else ""
        with ship_locks.without_leftovers(tree.path, drafts):
            take_down(main, tree, seen)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ShipError(f"{tree.path.name} is kept: its notes or commits were not saved ({exc})") from exc
    job_record.end(*filter(None, (tree.branch, tree.path.name)))
    git(main, "worktree", "prune")
    branch = drop_branch(main, tree)
    why = f" ({rule})" if rule else ""
    kept = f"; progress notes copied: {', '.join(n.name for n in notes)}" if notes else ""
    return f"removed {tree.path.name}{why}{kept}{saved}{branch}"


def rm(repo: Path, target: str) -> str:
    main = main_checkout(repo)
    if not target:
        raise ShipError("set TOPIC=<topic> or WT=<path or folder>")
    home, given = Path(".claude/worktrees"), Path(target)
    path = (main / (given if given.is_relative_to(home) else home / given)).resolve()  # why: an absolute path wins
    tree = next((t for t in registered(main) if in_place(main, t) and t.path.resolve() == path), None)
    if tree is None:
        raise ShipError(f"{target} is not a worktree under .claude/worktrees (the main checkout is never removed)")
    try:
        with ship_locks.gate(main):
            look, numbers = Look(main, tree), open_pr(main, tree)
            facts, (why, rule) = look.weigh(look.facts()._replace(open=numbers))
            if why := process_in(tree.path) if why == ASK_AGAIN else why:
                raise ShipError(f"{tree.path.name} is kept: {why}")
            return remove(main, tree, facts, rule)
    except ship_locks.GateShut as exc:
        raise ShipError(f"{tree.path.name} is kept: {exc}") from exc


def standing(main: Path, tree: Tree, look: Look) -> str:
    """The reason code of a worktree the sweep prints no line for: detached, elsewhere, or with no merged PR."""
    try:
        if stopped_in(look.gitdir):
            return "stopped"
        if not tree.branch:
            remote = look.on_main or ship_locks.read_git(main, "branch", "-r", "--contains", tree.head)
            return "idle" if remote else "unpushed"
        states = [pr["state"] for pr in ask(main, tree, "all", "state")]
        if "OPEN" in states:
            return "open-pr"
        own = "no-pr-ahead" if not look.on_main else "no-pr-dirty" if first_change(look.changes) else ""
        return ("reused" if own else "idle") if states else own or "fresh"
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, ShipError):
        return "unknown"


def entry(main: Path, tree: Tree, line: str, stamp: str, merged: bool, look: Look) -> dict[str, str | None]:
    """What the sweep did with a worktree, for the hourly job, the owner alarms and the report card."""
    action, code = verdict(tree.path.name, line) if line else ("", "")
    if not line or (code == "dirty" and not merged):  # why: changes in a tree with no merged PR are live work
        code = standing(main, tree, look)
        action = "waiting" if code in WAITING else "kept"
    if not stamp:
        with contextlib.suppress(OSError, ShipError):
            stamp = last.isoformat() if (last := ship_locks.touched(look.gitdir)) else ""
    since = stamp.replace("Z", "+00:00") if age_of(stamp, time.time()) is not None else None
    label = tree.branch or tree.head[:8]
    return {"action": action, "path": str(tree.path), "branch": label, "reason": code, "since": since}


def strays(main: Path, listed: list[Tree], report: list[dict] | None) -> list[str]:
    """A line for each thing in a worktrees folder, here or in a submodule, that git does not list here; it stays."""
    known, found, lines = {t.path for t in listed}, [], []
    for home in (main / rel / ".claude/worktrees" for rel in ("", *SUBMODULES)):
        try:
            inside = [home] * os.path.lexists(home) if linked(home) else sorted(home.iterdir())
            found += [p for p in inside if p.name[0] != "."]
        except FileNotFoundError:
            continue
        except OSError:
            found.append(home)  # why: it then has the line of a thing that cannot be read
    for path in (p for p in found if p not in known):
        try:
            if time.time() - (made := path.lstat().st_mtime) < STRAY_AFTER:
                continue
            since, (action, what) = datetime.fromtimestamp(made, UTC).isoformat(), stray(main, path)
        except FileNotFoundError:
            continue
        except OSError as exc:
            since, action, what = None, "kept", f"it cannot be read ({exc}); look at it"
        lines.append(f"{action} {path.name}: {what}")
        if report is not None:
            code = "stray" if action == "kept" else "submodule"
            report.append({"action": action, "path": str(path), "branch": "", "reason": code, "since": since})
    return lines


def would(main: Path, tree: Tree, gitdir: Path | None, rule: str) -> str:
    root, name = Path.home() / HELD, tree.path.name
    if gitdir is None:
        return f"would remove {name}{f' ({rule})' if rule else ''}"
    try:
        with ship_locks.gate(main, dry=True):
            why = bad_place(root) or ("" if owns(tree.path, gitdir) else f"its .git file does not name {gitdir}")
    except OSError as exc:
        why = f"it could not be moved to {root} ({exc})"
    return f"kept {name}: {why}" if why else f"would move {name} whole to {root}"


def judge(main: Path, tree: Tree, look: Look, only: str, fetch: bool, stamps: list[str], dry: bool = False) -> str:
    """The sweep's line for one worktree: empty when it is not merged, closed for a day or idle; OutOfTime when no removal may start.
    `tree` holds GitHub's answer; the facts `look` has read are kept for the second call, with the live answer."""
    stamp, rules, idle = merged_at(main, tree, fetch), [], False
    if (
        not stamp
        and not only
        and (age_of(shut := merged_at(main, tree, fetch, "closed"), time.time()) or 0) >= HOLD_AFTER
    ):
        stamp, rules = shut, [CLOSED]
    if not stamp and not only and (stamp := idle_on_main(look)):
        idle, rules = True, [f"{NO_PR} for {ship_locks.idle_limit(tree.path)}"]
    wait = LEFT_AFTER if idle else HOLD_AFTER
    change = first_change(look.changes) if (age_of(stamp, time.time()) or 0) >= wait else ""
    tree, gitdir = tree._replace(hold=stamp if change else ""), look.gitdir if change else None
    if not stamp:
        return ""
    stamps += [stamp, NO_PR] if idle else [stamp]
    with contextlib.nullcontext() if gitdir else ship_locks.gate(main, dry):  # why: hold() takes the gate itself
        facts = (look.seen or look.facts(bool(change)))._replace(open=told(open_pr, main, tree))
        facts, (why, rule) = look.weigh(facts, bool(change))
        look.seen = facts
        if why == ASK_AGAIN and tree.prs is None:  # why: lsof is the slow check, so it runs once nothing else keeps it
            facts = facts._replace(process=process_in(tree.path, left(tree, 10)))
            why, rule = decide(facts, bool(change))
        if why and why != ASK_AGAIN:
            return f"kept {tree.path.name}: {f'{change}; ' if change and why == facts.quiet else ''}{why}"
        if time.monotonic() > tree.deadline:
            raise OutOfTime(f"{tree.path.name} is kept: out of time")
        if why:
            return why
        rule = "; ".join([*rules, *([rule] if rule else [])])
        if dry:
            return would(main, tree, gitdir, rule)
        if gitdir:
            return hold(main, tree, known(facts.lock), gitdir)
        return remove(main, tree, facts, rule)


def sweep(
    repo: Path, only: str = "", budget: float = BUDGET, report: list[dict] | None = None, dry: bool = False
) -> list[str]:
    """One line per worktree it acts on or keeps; `report` gets an entry() for every worktree but a held one."""
    main = main_checkout(repo)
    lines, started = [], time.monotonic()
    DOUBTS.clear()
    try:
        if not dry:
            ship_locks.read_git(main, "fetch", "-q", "origin", "main", deadline=started + budget)
        online = not dry
    except (OSError, subprocess.SubprocessError):
        online = False  # why: no PR head is fetched either
        lines.append("fetch failed, using last-fetched refs")  # why: as the old sweep did, offline it still sweeps
    end = started + budget
    listed = [t._replace(deadline=end) for t in registered(main, max(1.0, end - time.monotonic()))]
    lines += mend(main, listed, dry)
    mine = [t for t in listed if in_place(main, t) and not astray(t)]
    mine = [t for t in mine if not only or t.branch == only]
    rest = [t for t in listed[1:] if t not in mine and not ship_locks.held(t.path) and (t.path / ".git").exists()]
    todo = mine + (rest if report is not None else [])
    asked = [] if only or time.monotonic() > end else [t.branch for t in todo if t.branch]
    prs = by_branch(main, asked, max(1.0, min(GH_TIMEOUT, end - time.monotonic())))
    for i, tree in enumerate(todo):
        listing, look, stamps = tree._replace(prs=prs.get(tree.branch)), Look(main, tree), []
        if time.monotonic() - started > budget:
            lines.append(doubt(f"left {len(todo) - i}: out of time, the next sweep goes on"))
            break
        try:
            fetch = online and time.monotonic() - started < budget
            line = judge(main, listing, look, only, fetch, stamps, dry) if tree in mine else ""
            if line == ASK_AGAIN:  # why: the one list call only spares calls; no tree goes on its answer
                stamps.clear()
                vars(look).pop("on_main", None)  # why: the idle rule rests on it, and GitHub took its time
                line = judge(main, tree, look, only, fetch, stamps, dry)
        except (ShipError, ship_locks.GateShut) as exc:
            text = str(exc).splitlines()[0]
            late = isinstance(exc, OutOfTime) or time.monotonic() - started > budget
            if late and not text.startswith(PARTLY):  # why: the checks ran long; no removal starts past the budget
                lines.append(doubt(f"left {len(todo) - i}: out of time, the next sweep goes on"))
                break
            line = text if text.startswith(PARTLY) else f"kept {tree.path.name}: {text}"
        if report is not None:
            report.append(entry(main, listing, line, stamps[0] if stamps else "", NO_PR not in stamps, look))
        if line.startswith("kept ") and verdict(tree.path.name, line)[0] == "waiting":
            line = line.replace("kept", "waiting", 1)
        if line:
            lines.append(line)
    lines += [] if only else strays(main, listed, report)
    return lines or ["worktree sweep: nothing merged to remove"]


def warm_golden(main: Path) -> str:
    # why: a cold golden snapshot costs the next make ready a full build; the start is a call by path (debt: factory/agent)
    script = main / "factory/agent/golden_warm.py"
    if not script.is_file():
        return "golden warm: skipped, golden_warm.py is missing"
    try:
        out = run(main, PY, str(script), "start", timeout=120)
    except ShipError as exc:
        return f"golden warm: not started ({str(exc).splitlines()[0]})"
    return (out.splitlines() or ["golden warm: started"])[-1]


def say_all(lines: list[str]) -> None:
    for line in lines:
        say(line)
