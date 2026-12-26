from __future__ import annotations

import contextlib
import json
import math
import os
import shlex
import shutil
import subprocess
import time
from datetime import datetime, UTC
from pathlib import Path
from typing import NamedTuple

from hartlib.core.paths import main_checkout
import job_record
import ship_locks
from ship_base import PY, ShipError, gh, git, run, say
from ship_report import HOLD_AFTER, NO_PR, PARTLY, QUIET, WAITING, doubt, DOUBTS, verdict

RESCUE = "refs/rescue/"
SUBMODULES = ("external/model-railroad-skills",)
FETCH = "remote.origin.fetch +refs/heads/*:refs/remotes/origin/*"
PLAIN_REFS = ("refs/heads/", "refs/tags/", "refs/remotes/origin/")
GRACE = 30 * 60  # why: the session that merged may still read the worktree
HELD, NOTE = ship_locks.HELD, "how-to-put-it-back.txt"
HELD_LOCK = "held by the sweep:"  # why: with no pid in it, the other lock readers take it as a lock that binds
LSOF_PATH = "/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin:/opt/homebrew/bin"  # why: cron's PATH has no /usr/sbin
STOPPED = frozenset(
    "CHERRY_PICK_HEAD MERGE_HEAD REVERT_HEAD BISECT_START BISECT_LOG rebase-merge rebase-apply sequencer".split()
) | {"index.lock"}
GH_TIMEOUT = 10  # why: each tree costs up to two gh calls, and the hook stops the sweep at 45 s
BUDGET = 20  # why: the session-start hook stops the sweep at 45 s, and one removal can take 10 s


class OutOfTime(ShipError):
    pass


class Tree(NamedTuple):
    path: Path
    branch: str
    head: str
    lock: str = ""
    hold: str = ""  # why: the merge time of a tree with changes, which is moved aside and never deleted
    deadline: float = math.inf


def left(tree: Tree, most: float = 120) -> float:
    return max(1.0, min(most, tree.deadline - time.monotonic()))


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


def ask(main: Path, tree: Tree, state: str, fields: str) -> subprocess.CompletedProcess[str]:
    how = ("--head", tree.branch, "--state", state, "--json", fields)
    try:
        return gh(main, "pr", "list", *how, check=False, timeout=left(tree, GH_TIMEOUT))
    except OSError as exc:
        raise ShipError(f"gh did not run ({exc})") from exc


def open_pr(main: Path, tree: Tree) -> str:
    done = ask(main, tree, "open", "number")
    try:
        return ", ".join(f"#{p['number']}" for p in json.loads(done.stdout)) if done.returncode == 0 else "unreadable"
    except ValueError:
        return "unreadable"


def merged_at(main: Path, tree: Tree, fetch: bool = True) -> str:
    done = ask(main, tree, "merged", "mergedAt,headRefOid")
    try:
        listed = json.loads(done.stdout if done.returncode == 0 else "")
    except ValueError as exc:
        raise ShipError("cannot tell if its PR merged (gh pr list failed)") from exc
    # why: a new worktree that reuses an old topic is not merged; only a PR whose head is this HEAD or holds it is
    verdicts = [holds(main, str(p.get("headRefOid") or ""), tree, fetch) if tree.head else False for p in listed]
    own = [p for p, v in zip(listed, verdicts) if v]
    if not own and None in verdicts:
        raise ShipError("PR head not local")
    return (max(str(p.get("mergedAt") or "") for p in own) or "unknown") if own else ""


def holds(main: Path, pr_head: str, tree: Tree, fetch: bool = True) -> bool | None:
    """Whether the PR head is the tree's or holds it; None when git cannot tell (even after a fetch of the PR head)."""
    if not pr_head:
        return False
    if pr_head == tree.head:
        return True

    def ask_git(*args: str) -> int:
        return subprocess.run(["git", *args], cwd=main, capture_output=True, timeout=left(tree, GH_TIMEOUT)).returncode

    ancestor = ("merge-base", "--is-ancestor", tree.head, pr_head)
    try:
        code = ask_git(*ancestor)
        if code == 128 and fetch:  # why: git cannot read the commit: this clone never fetched the PR's branch
            ask_git("fetch", "-q", "origin", pr_head)
            code = ask_git(*ancestor)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ShipError(f"cannot tell if its PR merged ({exc})") from exc
    return None if code == 128 else code == 0


def idle_on_main(main: Path, tree: Tree) -> str:
    """When a worktree with nothing of its own (HEAD on origin/main, no merged PR) was last touched, once idle."""
    ancestor = ["git", "merge-base", "--is-ancestor", tree.head, "origin/main"]
    if not tree.head or subprocess.run(ancestor, cwd=main, capture_output=True).returncode != 0:
        return ""
    gitdir = tree.path / ".git"
    try:
        if gitdir.is_file():
            gitdir = Path(gitdir.read_text().split("gitdir:", 1)[1].strip())
    except (OSError, IndexError):
        return ""
    return ship_locks.idle_stamp(tree.path, gitdir)


def age_of(stamp: str) -> float | None:
    try:
        return time.time() - datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC).timestamp()
    except ValueError:
        return None


def waiting(stamp: str) -> str:
    if (age := age_of(stamp)) is None:
        return ""
    return f"merged {int(age // 60)} minutes ago, the {GRACE // 60}-minute grace has not passed" if age < GRACE else ""


def git_in(path: Path, *args: str) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=path, capture_output=True, text=True, timeout=10)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "?"
    return done.stdout.strip() if done.returncode == 0 else "?"


def entries(folder: Path) -> list[str]:
    try:
        return os.listdir(folder)
    except FileNotFoundError:
        return []


def gitlinks(work: Path) -> dict[str, str]:
    rows = ship_locks.read_git(work, "ls-files", "-s", "-z").split("\0")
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


def published(work: Path, rel: str, pin: str) -> bool:
    """Whether origin/main's first-parent history recorded the pin for this path: CI checked it out from its remote."""
    how = ("--first-parent", "--diff-merges=first-parent", "--raw", "--no-abbrev", "--no-renames", "--format=")
    rows = ship_locks.read_git(work, "log", *how, "refs/remotes/origin/main", "--", f":(top,literal){rel}")
    return any(row.split()[1] == "160000" and row.split()[3] == pin for row in rows.splitlines() if row[:1] == ":")


def backed_up(sub: Path, clone: Path, pin: str) -> bool:
    """Whether a remote branch of the submodule, or the main checkout's own clone of it, holds the pin."""
    if ship_locks.read_git(sub, "for-each-ref", "--count=1", "--contains", pin, "refs/remotes/origin/"):
        return True
    return (clone / ".git").exists() and git_in(clone, "cat-file", "-e", f"{pin}^{{commit}}") != "?"


def own_work(sub: Path, repo: Path, pin: str) -> str:
    """What the submodule's repository holds that its remote does not."""
    status = ("status", "--porcelain", "-z", "--untracked-files=normal", "--ignored=matching")
    rows = [r for r in ship_locks.read_git(sub, *status, "--ignore-submodules=none").split("\0") if r]
    if any(not row.startswith("!! ") for row in rows):
        return "has changes"
    if ignored := [r[3:] for r in rows if not ship_locks.CACHES.intersection(r[3:].split("/"))]:
        return f"has gitignored files that removal would delete: {ignored[0]}"
    if entries(repo / "worktrees"):
        return "has worktrees of its own"
    if entries(repo / "modules") or any(entries(sub / rel) for rel in gitlinks(sub)):
        return "has a submodule of its own in use"
    if ship_locks.read_git(sub, "config", "--get-regexp", r"^remote\..*\.fetch$").splitlines() != [FETCH]:
        return "has a remote or a fetch rule that is not the standard origin"
    urls = [row.split("\t", 1)[1] for row in ship_locks.read_git(sub, "remote", "-v").splitlines()]
    if local := [u for u in urls if u.startswith("file:") or ":" not in u.split("/", 1)[0]]:
        return f"has a local origin: {local[0]}"
    for row in ship_locks.read_git(sub, "for-each-ref", "--format=%(objecttype) %(refname)").splitlines():
        kind, ref = row.split(" ", 1)
        if kind != "commit" or not ref.startswith(PLAIN_REFS):
            return "has a stash" if ref == "refs/stash" else f"has the {kind} {ref} of its own"
    loose = ship_locks.read_git(sub, "rev-list", "-n1", "--all", "--reflog", "--not", pin, "--remotes=origin")
    return f"has commit {loose[:12]} that its remote does not hold" if loose else ""


def submodule_risk(tree: Tree) -> str:
    # why: a forced removal deletes each submodule's git dir, with its branches and stash
    top, name = tree.path.resolve(), "its submodules"
    try:
        home = git_dir(tree) / "modules"
        stored = stored_repos(home)
        links = gitlinks(top)
        if plain := [rel for rel in SUBMODULES if rel not in links and entries(top / rel)]:
            return f"{plain[0]} has files but is not a submodule"
        for name, pin in links.items():
            sub = top / name
            files = entries(sub)
            if not files:
                continue
            if ".git" not in files:
                return f"{name} has files but no repository"
            repo, work, head = ship_locks.read_git(
                sub, "rev-parse", "--absolute-git-dir", "--show-toplevel", "HEAD"
            ).splitlines()
            if work != str(sub) or Path(repo) not in {*stored, sub / ".git"}:
                return f"{name} is not the checkout of its own repository ({repo})"
            stored.discard(Path(repo))
            if unseen := ship_locks.hidden(sub):
                return f"{name}/{unseen[0]}"
            if risk := own_work(sub, Path(repo), pin):
                return f"{name} {risk}"
            if head != pin or not published(top, name, pin):
                return f"{name} is at {head[:12]}, not at a pin that origin/main recorded"
            if not backed_up(sub, git_dir(tree).parents[2] / name, pin):
                lacks = "which no remote branch of it holds and the main checkout's clone lacks"
                return f"{name} is at its pin {pin[:12]}, {lacks}"
        if stored:
            name = os.path.relpath(min(stored), home)
            return f"submodule {name} is deinitialized or cannot be read (its git directory has no checkout)"
    except (OSError, ValueError, subprocess.SubprocessError, ShipError) as exc:
        return f"submodule {name} is deinitialized or cannot be read ({cause(exc)})"
    return ""


def process_in(path: Path, most: float = 10) -> str:
    # why: fail closed; a lsof that cannot run or finish leaves the worktree in place
    unsure, me = "cannot tell if a process uses it", str(os.getpid())
    if (lsof := shutil.which("lsof", path=LSOF_PATH)) is None:
        return f"{unsure} (no lsof)"
    try:
        with (path / ".git").open("rb"):  # why: lsof exits 1 with no words on "none" and on failure; it must list this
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


def stopped_in(tree: Tree) -> str:
    try:
        found = STOPPED.intersection(os.listdir(git_dir(tree)))
    except OSError as exc:
        return doubt(f"cannot tell if a git operation is stopped in it ({exc})")
    return f"a git operation is under way or stopped part way in it ({min(found)})" if found else ""


def why_kept(main: Path, tree: Tree, here: Path | None, rules: list[str] | None = None, any_lock: bool = False) -> str:
    if here is not None and (here == tree.path or here.is_relative_to(tree.path)):
        return "it is the current folder"
    if tree.path.is_symlink():
        return "its path is a symbolic link"
    if why := linked(tree.path.parent):
        return why
    if not tree.branch:
        return "detached HEAD; remove it by hand"
    if inner := [t.path for t in registered(main, left(tree)) if tree.path in t.path.parents]:
        return f"another worktree is inside it ({inner[0]})"
    if numbers := open_pr(main, tree):
        return f"open PR {numbers}"
    if why := stopped_in(tree):
        return why
    last = ship_locks.touched(git_dir(tree))  # why: git status below may refresh the index time this reads
    lock = lock_now(tree)
    if tree.hold and (lock or "").startswith(HELD_LOCK):  # why: a stopped sweep's; hold() lets one sweep in at a time
        lock = None
    return content_why(tree) or lock_why(lock, last, rules, any_lock) or process_in(tree.path, left(tree, 10))


def git_dir(tree: Tree) -> Path:
    return Path(run(tree.path, "git", "rev-parse", "--absolute-git-dir", timeout=left(tree)))


def lock_now(tree: Tree) -> str | None:
    """The worktree's lock text (it may be empty), or None when it has no lock."""
    try:
        return (git_dir(tree) / "locked").read_text().strip()
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise ShipError(f"lock unreadable ({exc})") from exc


def changed(tree: Tree, late: bool = False) -> str:
    """The first change git status shows (a draft counts only once `late`), or an empty string."""
    try:
        changes = ship_locks.changes(tree.path, tree.deadline)
    except (OSError, subprocess.SubprocessError) as exc:
        how = "did not finish" if isinstance(exc, subprocess.SubprocessError) else "failed"
        raise ShipError(f"git status {how} ({cause(exc)})") from exc
    return next((f"changes: {line}" for line in changes if late or not ship_locks.LEFTOVER.fullmatch(line)), "")


def content_why(tree: Tree, late: bool = False) -> str:
    """Why the worktree's files keep it: changes, a submodule's work, or gitignored files. A move takes them all along."""
    if tree.hold:
        return ""
    try:
        why = changed(tree, late) or submodule_risk(tree) or ship_locks.ignored_why(tree.path)
    except ShipError as exc:
        return str(exc)
    return why or inner_repository(tree)


def inner_repository(tree: Tree) -> str:
    try:
        own = {str(tree.path / rel / ".git") for rel in ("", *gitlinks(tree.path))}
        found = ship_locks.inner_repository(tree.path, own, tree.deadline)
    except TimeoutError as exc:
        raise OutOfTime(f"{tree.path.name} is kept: {exc}") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        return doubt(f"cannot tell if it holds a repository ({cause(exc)})")
    return f"changes: {found} holds a repository of its own" if found else ""


def lock_why(lock: str | None, last: datetime | None, rules: list[str] | None, any_lock: bool) -> str:
    if lock is None:
        return ""
    kept, rule = (f"locked ({lock[:80]})", "") if any_lock else ship_locks.lock_check(lock, last)
    if rule and rules is not None:
        rules.append(rule)
    return kept


def cause(exc: Exception) -> str:
    return " ".join(str(exc).splitlines()[1:]) or str(exc)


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
    """Why the worktree is no longer the one the checks passed: new work, another HEAD or branch, or another lock."""
    if why := content_why(tree, late=True) or stopped_in(tree):
        return why
    now = git_in(tree.path, "rev-parse", "HEAD", "--symbolic-full-name", "HEAD").split()
    if now == ["?"]:
        return "cannot tell if its HEAD moved after the check"
    if now != [tree.head, f"refs/heads/{tree.branch}"]:
        return "its HEAD moved after the check"
    return "" if lock_now(tree) == lock else "its lock changed after the check"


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


def linked(folder: Path) -> str:
    return f"{folder} has a symbolic link in it" if folder.resolve() != folder else ""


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
    now = next((t for t in registered(main, left(tree)) if t.path == tree.path), None)
    if now is None or now[:3] != tree[:3] or not owns(tree.path, gitdir):
        return f"it is no longer the worktree that was checked, or its .git file does not name {gitdir}"
    return why_kept(main, tree, Path.cwd().resolve()) or unsettled(tree, gitdir)


def how_back(main: Path, tree: Tree, spot: Path) -> str:
    old = str(tree.path)
    again = ("git", "-C", str(main), "worktree")
    steps = (("mv", str(spot / "tree"), old), (*again, "repair", old), (*again, "unlock", old))
    return (
        f"The worktree sweep moved {tree.path.name} here whole: its PR merged {tree.hold} and it had uncommitted work.\n"
        f"Branch: {tree.branch}\nHEAD: {tree.head}\nOld path: {old}\n"
        "It is still a worktree of the repository, locked, and its branch is kept. With a submodule in it, git status\n"
        "fails here and works again at the old path. To put it back, run the three commands. If something is at the old\n"
        "path, use another free path in all three; with a submodule in the tree, free the old path instead.\n"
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
    job_record.end(tree.branch, tree.path.name)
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


def take_down(main: Path, tree: Tree, lock: str | None, deadline: float) -> None:
    submodule = (git_dir(tree) / "modules").is_dir() or any((tree.path / rel / ".git").exists() for rel in SUBMODULES)
    if why := late_why(tree, lock):
        raise ShipError(f"{tree.path.name} is kept: {why}")
    if time.monotonic() > deadline:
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


def remove(main: Path, tree: Tree, rule: str = "", lock: str | None = None, deadline: float = math.inf) -> str:
    try:
        drafts = ship_locks.drafts(tree.path)
        notes = ship_locks.save_progress(tree.path, main, drafts)
        on_remote = ship_locks.read_git(main, "branch", "-r", "--contains", tree.head) if tree.head else ""
        saved = f"; unpushed commits saved as {rescue(main, tree)}" if tree.head and not on_remote else ""
        ship_locks.drop_leftovers(drafts)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ShipError(f"{tree.path.name} is kept: its notes or commits were not saved ({exc})") from exc
    take_down(main, tree, lock, deadline)
    job_record.end(tree.branch, tree.path.name)
    git(main, "worktree", "prune")
    branch = drop_branch(main, tree)
    why = f" ({rule})" if rule else ""
    kept = f"; progress notes copied: {', '.join(n.name for n in notes)}" if notes else ""
    return f"removed {tree.path.name}{why}{kept}{saved}{branch}"


def rm(repo: Path, target: str) -> str:
    main = main_checkout(repo)
    given = Path(target)
    path = (given if given.is_absolute() else main / ".claude/worktrees" / given).resolve()
    tree = next((t for t in registered(main) if in_place(main, t) and t.path.resolve() == path), None)
    if tree is None:
        raise ShipError(f"{target} is not a worktree under .claude/worktrees (the main checkout is never removed)")
    if why := why_kept(main, tree, Path.cwd().resolve(), any_lock=True):  # why: make wt-rm refuses any lock
        raise ShipError(f"{tree.path.name} is kept: {why}")
    return remove(main, tree)


def standing(main: Path, tree: Tree) -> str:
    """The reason code of a worktree the sweep prints no line for: detached, elsewhere, or with no merged PR."""
    try:
        if stopped_in(tree):
            return "stopped"
        ancestor = ("git", "merge-base", "--is-ancestor", tree.head, "origin/main")
        on_main = subprocess.run(ancestor, cwd=main, capture_output=True, timeout=left(tree)).returncode == 0
        if not tree.branch:
            remote = on_main or ship_locks.read_git(main, "branch", "-r", "--contains", tree.head)
            return "idle" if remote else "unpushed"
        done = ask(main, tree, "all", "state")
        states = [pr["state"] for pr in json.loads(done.stdout if done.returncode == 0 else "")]
        if "OPEN" in states:
            return "open-pr"
        own = "no-pr-ahead" if not on_main else "no-pr-dirty" if changed(tree) else ""
        return ("reused" if own else "idle") if states else own or "fresh"
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, ShipError):
        return "unknown"


def entry(main: Path, tree: Tree, line: str, stamp: str, merged: bool = True) -> dict[str, str | None]:
    """What the sweep did with a worktree, for the hourly job, the owner alarms and the report card."""
    action, code = verdict(tree.path.name, line) if line else ("", "")
    if not line or (code == "dirty" and not merged):  # why: changes in a tree with no merged PR are live work
        code = standing(main, tree)
        action = "waiting" if code in WAITING else "kept"
    if not stamp:
        with contextlib.suppress(OSError, ShipError):
            stamp = last.isoformat() if (last := ship_locks.touched(git_dir(tree))) else ""
    since = stamp.replace("Z", "+00:00") if age_of(stamp) is not None else None
    label = tree.branch or tree.head[:8]
    return {"action": action, "path": str(tree.path), "branch": label, "reason": code, "since": since}


def stray(main: Path, path: Path) -> tuple[str, str]:
    """(action, the sweep's words) for a thing in a worktrees folder that git does not list; no link is followed."""
    if why := linked(path):
        return "kept", f"{why}; look at it"
    try:
        names = os.listdir(path) if path.is_dir() else []
    except OSError as exc:
        return "kept", f"it cannot be read ({exc}); look at it"
    if ".git" not in names:
        return "kept", "not a worktree git knows; look at it, then delete it by hand"
    if linked(path / ".git") or git_in(main, "-C", str(path), "rev-parse", "--git-dir") == "?":
        return "kept", "git cannot read it; look at it"
    return "waiting", "a checkout of another repository; this sweep leaves it alone"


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
            if time.time() - (made := path.lstat().st_mtime) < GRACE:  # why: git may list it by now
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


def judge(main: Path, tree: Tree, only: str, fetch: bool, deadline: float, stamps: list[str], dry: bool = False) -> str:
    """The sweep's line for one worktree: empty when it is not merged or idle; OutOfTime when no removal may start."""
    stamp, rules = merged_at(main, tree, fetch), []
    change = changed(tree) if (age_of(stamp) or 0) >= HOLD_AFTER else ""
    tree, gitdir = tree._replace(hold=stamp if change else ""), git_dir(tree) if change else None
    if not stamp and not only:
        stamp = idle_on_main(main, tree)
        rules = [f"{NO_PR} for {ship_locks.idle_limit(tree.path)}"] if stamp else []
    if not stamp:
        return ""
    stamps += [stamp, NO_PR] if rules else [stamp]
    if why := waiting(stamp):
        return f"waiting {tree.path.name}: {why}"
    with contextlib.nullcontext() if gitdir else ship_locks.gate(main, dry):  # why: hold() takes the gate itself
        lock = lock_now(tree)
        if why := why_kept(main, tree, Path.cwd().resolve(), rules):
            return f"kept {tree.path.name}: {why}"
        if gitdir and (why := unsettled(tree, gitdir)):
            return f"kept {tree.path.name}: {change}; {why}"
        if time.monotonic() > deadline:
            raise OutOfTime(f"{tree.path.name} is kept: out of time")
        if dry:
            return would(main, tree, gitdir, "; ".join(rules))
        if gitdir:
            return hold(main, tree, lock, gitdir)
        return remove(main, tree, "; ".join(rules), lock, deadline)


def sweep(
    repo: Path, only: str = "", budget: float = BUDGET, report: list[dict] | None = None, dry: bool = False
) -> list[str]:
    """One line per worktree it acts on or keeps; `report` gets an entry() for every worktree but a held one."""
    main = main_checkout(repo)
    lines, started = [], time.monotonic()
    try:
        if not dry:
            ship_locks.read_git(main, "fetch", "-q", "origin", "main", deadline=started + budget)
        online = not dry
    except (OSError, subprocess.SubprocessError):
        online = False  # why: no PR head is fetched either
        lines.append("fetch failed, using last-fetched refs")  # why: as the old sweep did, offline it still sweeps
    end = started + budget
    DOUBTS.clear()
    listed = [t._replace(deadline=end) for t in registered(main, max(1.0, end - time.monotonic()))]
    lines += mend(main, listed, dry)
    mine = [t for t in listed if in_place(main, t) and not astray(t)]
    mine = [t for t in mine if t.branch and (not only or t.branch == only)]
    rest = [t for t in listed[1:] if t not in mine and not ship_locks.held(t.path) and (t.path / ".git").exists()]
    todo = mine + (rest if report is not None else [])
    for i, tree in enumerate(todo):
        stamps: list[str] = []
        if time.monotonic() - started > budget:
            lines.append(doubt(f"left {len(todo) - i}: out of time, the next sweep goes on"))
            break
        try:
            fetch = online and time.monotonic() - started < budget
            line = judge(main, tree, only, fetch, started + budget, stamps, dry) if tree in mine else ""
        except (ShipError, ship_locks.GateShut) as exc:
            text = str(exc).splitlines()[0]
            late = isinstance(exc, OutOfTime) or time.monotonic() - started > budget
            if late and not text.startswith(PARTLY):  # why: the checks ran long; no removal starts past the budget
                lines.append(doubt(f"left {len(todo) - i}: out of time, the next sweep goes on"))
                break
            line = text if text.startswith(PARTLY) else f"kept {tree.path.name}: {text}"
        if report is not None:
            report.append(entry(main, tree, line, stamps[0] if stamps else "", NO_PR not in stamps))
        if line.startswith("kept ") and verdict(tree.path.name, line)[0] == "waiting":
            line = line.replace("kept", "waiting", 1)
        if line:
            lines.append(line)
    lines += [] if only else strays(main, listed, report)
    return lines or ["worktree sweep: nothing merged to remove"]


def update_pins(main: Path) -> str:
    try:
        run(main, "git", "submodule", "update", "--init", "-q", "--", *SUBMODULES, timeout=120)
    except ShipError as exc:
        return f"submodule pins: not updated ({str(exc).splitlines()[0]}); run make wt-submodules"
    return "submodule pins: updated"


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
