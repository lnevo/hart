from __future__ import annotations

import contextlib
import json
import math
import os
import shlex
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from hartlib.core.paths import main_checkout
import job_record
import ship_locks
from ship_base import PY, ShipError, gh, git, run, say

RESCUE = "refs/rescue/"
SUBMODULES = ("external/model-railroad-skills",)
FETCH = "remote.origin.fetch +refs/heads/*:refs/remotes/origin/*"
PLAIN_REFS = ("refs/heads/", "refs/tags/", "refs/remotes/origin/")
GRACE = 30 * 60  # why: the session that merged may still read the worktree
HOLD_AFTER = 24 * 3600  # why: owner decision 1 of wiki/projects/housekeeping-rest.md
HELD, NOTE = ".cache/hart/held-worktrees", "how-to-put-it-back.txt"
LSOF_PATH = "/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin:/opt/homebrew/bin"  # why: cron's PATH has no /usr/sbin
STOPPED = frozenset(
    "CHERRY_PICK_HEAD MERGE_HEAD REVERT_HEAD BISECT_START BISECT_LOG rebase-merge rebase-apply sequencer".split()
) | {"index.lock"}
GH_TIMEOUT = 10  # why: each tree costs up to two gh calls, and the hook stops the sweep at 45 s
PARTLY = "partly removed"
BUDGET = 20  # why: the session-start hook stops the sweep at 45 s, and one removal can take 10 s


class OutOfTime(ShipError):
    pass


class Tree(NamedTuple):
    path: Path
    branch: str
    head: str
    hold: str = ""  # why: the merge time of a tree with changes, which is moved aside and never deleted


def trees(main: Path) -> list[Tree]:
    found, cur = [], {}
    for line in [*git(main, "worktree", "list", "--porcelain").splitlines(), ""]:
        key, _, value = line.partition(" ")
        if line:
            cur[key] = value
        elif cur.get("worktree"):
            branch = cur.get("branch", "").removeprefix("refs/heads/")
            found.append(Tree(Path(cur["worktree"]), branch, cur.get("HEAD", "")))
            cur = {}
    return [t for t in found if t.path.parent == main / ".claude/worktrees"]


def ask(main: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return gh(main, "pr", "list", *args, check=False, timeout=GH_TIMEOUT)
    except OSError as exc:
        raise ShipError(f"gh did not run ({exc})") from exc


def open_pr(main: Path, branch: str) -> str:
    done = ask(main, "--head", branch, "--state", "open", "--json", "number")
    try:
        return ", ".join(f"#{p['number']}" for p in json.loads(done.stdout)) if done.returncode == 0 else "unreadable"
    except ValueError:
        return "unreadable"


def merged_at(main: Path, tree: Tree, fetch: bool = True) -> str:
    done = ask(main, "--head", tree.branch, "--state", "merged", "--json", "mergedAt,headRefOid")
    try:
        listed = json.loads(done.stdout if done.returncode == 0 else "")
    except ValueError as exc:
        raise ShipError("cannot tell if its PR merged (gh pr list failed)") from exc
    # why: a new worktree that reuses an old topic is not merged; only a PR whose head is this HEAD or holds it is
    verdicts = [holds(main, str(p.get("headRefOid") or ""), tree.head, fetch) if tree.head else False for p in listed]
    own = [p for p, v in zip(listed, verdicts) if v]
    if not own and None in verdicts:
        raise ShipError("PR head not local")
    return (max(str(p.get("mergedAt") or "") for p in own) or "unknown") if own else ""


def holds(main: Path, pr_head: str, head: str, fetch: bool = True) -> bool | None:
    """Whether the PR head is `head` or holds it; None when the PR head is not in the repository (even after a fetch)."""
    if not pr_head:
        return False
    if pr_head == head:
        return True
    ancestor = ["git", "merge-base", "--is-ancestor", head, pr_head]
    code = subprocess.run(ancestor, cwd=main, capture_output=True).returncode
    if code == 128 and fetch:  # why: git cannot read the commit: this clone never fetched the PR's branch
        try:
            subprocess.run(["git", "fetch", "-q", "origin", pr_head], cwd=main, capture_output=True, timeout=GH_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            return None
        code = subprocess.run(ancestor, cwd=main, capture_output=True).returncode
    return None if code == 128 else code == 0


def merged(main: Path, tree: Tree) -> bool:
    return bool(merged_at(main, tree))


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
        return time.time() - datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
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
            if risk := own_work(sub, Path(repo), pin):
                return f"{name} {risk}"
            if head != pin or not published(top, name, pin):
                return f"{name} is at {head[:12]}, not at a pin that origin/main recorded"
        if stored:
            name = os.path.relpath(min(stored), home)
            return f"submodule {name} is deinitialized or cannot be read (its git directory has no checkout)"
    except (OSError, ValueError, subprocess.SubprocessError, ShipError) as exc:
        return f"submodule {name} is deinitialized or cannot be read ({cause(exc)})"
    return ""


def process_in(path: Path) -> str:
    # why: fail closed; a lsof that cannot run or finish leaves the worktree in place
    unsure, me = "cannot tell if a process uses it", str(os.getpid())
    if (lsof := shutil.which("lsof", path=LSOF_PATH)) is None:
        return f"{unsure} (no lsof)"
    try:
        with (path / ".git").open("rb"):  # why: lsof exits 1 with no words on "none" and on failure; it must list this
            done = subprocess.run([lsof, "-t", "+D", str(path)], capture_output=True, text=True, timeout=10)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return f"{unsure} ({type(exc).__name__})"
    if done.stderr.strip():
        return f"{unsure} (lsof: {done.stderr.strip().splitlines()[0][:80]})"
    pids = done.stdout.split()
    if me not in pids:
        return f"{unsure} (lsof did not list the sweep's own open file)"
    return next((f"process {p} uses it" for p in pids if p != me), "")


def stopped_in(tree: Tree) -> str:
    try:
        found = STOPPED.intersection(os.listdir(git_dir(tree)))
    except OSError as exc:
        return f"cannot tell if a git operation is stopped in it ({exc})"
    return f"a git operation is under way or stopped part way in it ({min(found)})" if found else ""


def why_kept(main: Path, tree: Tree, here: Path | None, rules: list[str] | None = None, any_lock: bool = False) -> str:
    if here is not None and (here == tree.path or here.is_relative_to(tree.path)):
        return "it is the current folder"
    if tree.path.is_symlink():
        return "its path is a symbolic link"
    if not tree.branch:
        return "detached HEAD; remove it by hand"
    if numbers := open_pr(main, tree.branch):
        return f"open PR {numbers}"
    if why := stopped_in(tree):
        return why
    last = ship_locks.touched(git_dir(tree))  # why: git status below may refresh the index time this reads
    return content_why(tree) or lock_why(lock_now(tree), last, rules, any_lock) or process_in(tree.path)


def git_dir(tree: Tree) -> Path:
    return Path(run(tree.path, "git", "rev-parse", "--absolute-git-dir"))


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
        changes = ship_locks.changes(tree.path)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ShipError(f"git status failed ({cause(exc)})") from exc
    return next((f"changes: {line}" for line in changes if late or not ship_locks.LEFTOVER.fullmatch(line)), "")


def content_why(tree: Tree, late: bool = False) -> str:
    """Why the worktree's files keep it: changes, a submodule's work, or gitignored files. A move takes them all along."""
    if tree.hold:
        return ""
    try:
        return changed(tree, late) or submodule_risk(tree) or ship_locks.ignored_why(tree.path)
    except ShipError as exc:
        return str(exc)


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
    for ref in (name, f"{name}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"):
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
    if tree.hold and (age_of(str(ship_locks.touched(git_dir(tree)))) or 0) < HOLD_AFTER:
        return "its git files changed after the check"  # why: the saved staged files may be older than its index
    now = git_in(tree.path, "rev-parse", "HEAD", "--symbolic-full-name", "HEAD").split()
    if now != [tree.head, f"refs/heads/{tree.branch}"]:
        return "its HEAD moved after the check"
    return "" if lock_now(tree) == lock else "its lock changed after the check"


def put_aside(main: Path, tree: Tree) -> str:
    """Move the worktree's git folder and then the worktree, whole, to a new folder under HELD; return that folder."""
    name, gitdir = tree.path.name, git_dir(tree)
    if gitdir.parent.resolve() != Path(git(main, "rev-parse", "--absolute-git-dir")).resolve() / "worktrees":
        raise ShipError(f"{name} is kept: {gitdir} is not a worktree's git folder")
    spot = Path.home() / HELD / f"{name}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    moves, done = ((gitdir, spot / "gitdir"), (tree.path, spot / "tree")), []
    back = [("mkdir", "-p", gitdir.parent, tree.path.parent), *(("mv", new, old) for old, new in reversed(moves))]
    text = (
        f"The worktree sweep moved {name} here whole: its PR merged {tree.hold} and it had uncommitted work.\n"
        f"Branch: {tree.branch}\nHEAD: {tree.head}\nOld path: {tree.path}\n"
        "To put it back, check that nothing is at the two old places, then run (the first only if the branch is gone):\n"
        f"{shlex.join(['git', '-C', str(main), 'branch', tree.branch, tree.head])}\n"
        + "".join(f"{shlex.join(map(str, line))}\n" for line in back)
    )
    try:
        spot.mkdir(parents=True)
    except OSError as exc:
        raise ShipError(f"{name} is kept: no hold folder ({exc})") from exc
    try:
        (spot / NOTE).write_text(text, encoding="utf-8")
        for old, new in moves:
            os.rename(old, new)
            done.append((old, new))
    except OSError as exc:
        try:
            for old, new in reversed(done):
                os.rename(new, old)
        except OSError as again:
            raise ShipError(f"{PARTLY} {name}: see {spot / NOTE} ({exc}; not put back: {again})") from exc
        with contextlib.suppress(OSError):
            (spot / NOTE).unlink(missing_ok=True)
            spot.rmdir()
        raise ShipError(f"{name} is kept: it could not be moved ({exc})") from exc
    return str(spot)


def take_down(main: Path, tree: Tree, lock: str | None, deadline: float) -> str:
    """Delete the worktree, or put it aside when it has changes; return what was done."""
    submodule = (git_dir(tree) / "modules").is_dir() or any((tree.path / rel / ".git").exists() for rel in SUBMODULES)
    if why := late_why(tree, lock):
        raise ShipError(f"{tree.path.name} is kept: {why}")
    if time.monotonic() > deadline:
        raise OutOfTime(f"{tree.path.name} is kept: out of time")
    if tree.hold:
        return f"moved {tree.path.name} whole to {put_aside(main, tree)}"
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
    return f"removed {tree.path.name}"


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
            return f"cannot tell if a rebase or bisect uses it ({exc})"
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
        if tree.hold:  # why: git's clean-up could drop the staged files once the tree is no worktree
            staged = ship_locks.staged_commit(tree.path, git_dir(tree) / "index", tree.hold, deadline)
            saved = f"; commits and staged files also in {rescue(main, tree._replace(head=staged))}"
        else:
            on_remote = ship_locks.read_git(main, "branch", "-r", "--contains", tree.head) if tree.head else ""
            saved = f"; unpushed commits saved as {rescue(main, tree)}" if tree.head and not on_remote else ""
        ship_locks.drop_leftovers({} if tree.hold else drafts)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ShipError(f"{tree.path.name} is kept: its notes or commits were not saved ({exc})") from exc
    done = take_down(main, tree, lock, deadline)
    job_record.end(tree.branch, tree.path.name)
    git(main, "worktree", "prune")
    branch = drop_branch(main, tree)
    why = f" ({rule})" if rule else ""
    kept = f"; progress notes copied: {', '.join(n.name for n in notes)}" if notes else ""
    return f"{done}{why}{kept}{saved}{branch}"


def rm(repo: Path, target: str) -> str:
    main = main_checkout(repo)
    given = Path(target)
    path = (given if given.is_absolute() else main / ".claude/worktrees" / given).resolve()
    tree = next((t for t in trees(main) if t.path.resolve() == path), None)
    if tree is None:
        raise ShipError(f"{target} is not a worktree under .claude/worktrees (the main checkout is never removed)")
    if why := why_kept(main, tree, Path.cwd().resolve(), any_lock=True):  # why: make wt-rm refuses any lock
        raise ShipError(f"{tree.path.name} is kept: {why}")
    return remove(main, tree)


def judge(main: Path, tree: Tree, only: str, fetch: bool, deadline: float) -> str:
    """The sweep's line for one worktree: empty when it is not merged or idle; OutOfTime when no removal may start."""
    stamp, rules = merged_at(main, tree, fetch), []
    change = changed(tree) if (age_of(stamp) or 0) >= HOLD_AFTER else ""
    tree = tree._replace(hold=stamp if change else "")
    if not stamp and not only:
        stamp = idle_on_main(main, tree)
        rules = [f"idle on origin/main with no PR for {ship_locks.idle_limit(tree.path)}"] if stamp else []
    if not stamp:
        return ""
    if why := waiting(stamp):
        return f"waiting {tree.path.name}: {why}"
    lock = lock_now(tree)
    if why := why_kept(main, tree, Path.cwd().resolve(), rules):
        return f"kept {tree.path.name}: {why}"
    if tree.hold:
        try:
            last = ship_locks.newest((tree.path, git_dir(tree)), deadline)
        except OSError as exc:
            raise ShipError(f"{change}; cannot tell when it last changed ({exc})") from exc
        if time.time() - last < HOLD_AFTER:
            return f"kept {tree.path.name}: {change}; it changed in the last {HOLD_AFTER // 3600} hours"
    if time.monotonic() > deadline:
        raise OutOfTime(f"{tree.path.name} is kept: out of time")
    return remove(main, tree, "; ".join(rules), lock, deadline)


def sweep(repo: Path, only: str = "", budget: float = BUDGET) -> list[str]:
    main = main_checkout(repo)
    lines, started = [], time.monotonic()
    try:
        ship_locks.read_git(main, "fetch", "-q", "origin", "main")
        online = True
    except (OSError, subprocess.SubprocessError):
        online = False  # why: no PR head is fetched either
        lines.append("fetch failed, using last-fetched refs")  # why: as the old sweep did, offline it still sweeps
    todo = [t for t in trees(main) if t.branch and (not only or t.branch == only)]
    for i, tree in enumerate(todo):
        if time.monotonic() - started > budget:
            lines.append(f"left {len(todo) - i}: out of time, the next sweep goes on")
            break
        try:
            line = judge(main, tree, only, online and time.monotonic() - started < budget, started + budget)
        except OutOfTime:  # why: the checks ran long; no removal starts past the budget
            lines.append(f"left {len(todo) - i}: out of time, the next sweep goes on")
            break
        except ShipError as exc:
            text = str(exc).splitlines()[0]
            line = text if text.startswith(PARTLY) else f"kept {tree.path.name}: {text}"
        if line:
            lines.append(line)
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
