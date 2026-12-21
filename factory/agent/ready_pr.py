"""make ready PR=N and make sync-main PR=N: the open PR whose branch a fix agent continues (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from git_cmd import git

Gh = Callable[[Path, Sequence[str]], "subprocess.CompletedProcess[str]"]
MAIN_REFSPEC = "+refs/heads/main:refs/remotes/origin/main"
BINDING = "hart-continues-pr"


def open_head(repo: Path, gh: Gh, number: int, valid: Callable[[str], object]) -> str:
    view = gh(
        repo, ["pr", "view", str(number), "--json", "number,url,state,headRefName,isDraft,body,isCrossRepository"]
    )
    if view.returncode != 0:
        raise ValueError(f"gh pr view {number} failed: {(view.stdout + view.stderr).strip()}")
    try:
        data = json.loads(view.stdout)
        state, head = str(data["state"]), str(data["headRefName"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"gh pr view {number} gave no state and head: {view.stdout.strip()}") from exc
    if state != "OPEN" or data.get("isCrossRepository") or not valid(head):
        raise ValueError(f"PR #{number} is {state.lower()}, head {head}: only an open agent/claude/* PR here")
    return head


def fetch(repo: Path, head: str) -> str:
    if not git("ls-remote", "--heads", "origin", f"refs/heads/{head}", cwd=repo, error=ValueError, timeout=None):
        raise ValueError(f"{head} is not on origin")
    git(
        "fetch",
        "-q",
        "origin",
        f"+refs/heads/{head}:refs/remotes/origin/{head}",
        MAIN_REFSPEC,
        cwd=repo,
        error=ValueError,
        timeout=None,
    )
    return f"origin/{head}"


def lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def is_ancestor(repo: Path, commit: str, of: str) -> bool:
    done = subprocess.run(["git", "merge-base", "--is-ancestor", commit, of], cwd=repo, capture_output=True, text=True)
    if done.returncode not in (0, 1):
        raise ValueError(f"git merge-base --is-ancestor {commit} {of} failed: {done.stderr.strip()}")
    return done.returncode == 0


def on_main(repo: Path, commit: str) -> bool:
    return is_ancestor(repo, commit, "origin/main")


def binding_path(repo: Path) -> Path:
    return (
        Path(git("rev-parse", "--path-format=absolute", "--git-dir", cwd=repo, error=ValueError, timeout=None))
        / BINDING
    )


def bind(repo: Path, number: int, ref: str) -> None:
    binding_path(repo).write_text(
        json.dumps({"pr": number, "tip": git("rev-parse", ref, cwd=repo, error=ValueError, timeout=None)})
    )


def bound(repo: Path) -> int:
    path = binding_path(repo)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        number, tip = int(data["pr"]), str(data["tip"])
    except FileNotFoundError:
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{path} names no PR and tip ({exc}): this folder may hold another PR's work") from exc
    if not is_ancestor(repo, tip, "HEAD"):
        return 0
    git("fetch", "-q", "origin", MAIN_REFSPEC, cwd=repo, error=ValueError, timeout=None)
    return 0 if on_main(repo, tip) else number


def check_bound(repo: Path, number: int) -> None:
    # why: after make sync-main PR=N every later commit looks like N's own; only the folder's binding tells tasks apart
    held = bound(repo)
    if held and held != number:
        asked = f"make ready PR={number}" if number else "a new PR"
        raise ValueError(
            f"this folder continues PR #{held} (make sync-main PR={held}) and its branch holds that PR's unmerged "
            f"commits, so {asked} would carry them: ship PR #{held}'s fixes with "
            f'make ready PR={held} MSG="<what changed>"; other work goes in its own worktree (make wt TOPIC=<topic>)'
        )


def foreign(repo: Path, ref: str) -> list[str]:
    # why: a commit on neither main nor the PR, made before HEAD took in the PR, is another PR's work (#1723)
    listed = lines(
        git("rev-list", "--no-merges", "HEAD", "^origin/main", f"^{ref}", cwd=repo, error=ValueError, timeout=None)
    )
    found = subprocess.run(["git", "merge-base", "HEAD", ref], cwd=repo, capture_output=True, text=True)
    base = found.stdout.strip() if found.returncode == 0 else ""
    if not listed or not base or on_main(repo, base):
        return listed
    after = set(lines(git("rev-list", "--ancestry-path", f"{base}..HEAD", cwd=repo, error=ValueError, timeout=None)))
    return [c for c in listed if c not in after]


def holder(repo: Path, head: str) -> str:
    folder = ""
    for line in lines(git("worktree", "list", "--porcelain", cwd=repo, error=ValueError, timeout=None)):
        if line.startswith("worktree "):
            folder = line.removeprefix("worktree ")
        elif line == f"branch refs/heads/{head}":
            return folder
    return ""


def check_own(repo: Path, number: int, head: str, ref: str) -> None:
    extra = foreign(repo, ref)
    if not extra:
        return
    branch = git("branch", "--show-current", cwd=repo, error=ValueError, timeout=None) or "a detached HEAD"
    shown = "; ".join(
        git("log", "-1", "--format=%h %s", c, cwd=repo, error=ValueError, timeout=None) for c in extra[:3]
    )
    more = f" and {len(extra) - 3} more" if len(extra) > 3 else ""
    there = holder(repo, head)
    where = f"; {head} is checked out in {there}" if there else ""
    raise ValueError(
        f"this folder's branch {branch} holds {len(extra)} commit(s) on neither main nor PR #{number} "
        f"({shown}{more}): they would ride PR #{number} to main. Continue PR #{number} from a worktree that holds "
        f"no other work (make wt TOPIC=<topic>){where}"
    )


def own_branch(repo: Path, gh: Gh, valid: Callable[[str], object]) -> bool:
    # why: make sync-main PR=N run on N's own branch binds it too; a plain make ready there ships to N and carries
    # why: nothing (#2944 was refused and told to rerun with PR=N)
    try:
        held = bound(repo)
        branch = git("branch", "--show-current", cwd=repo, error=ValueError, timeout=None)
        return bool(held) and open_head(repo, gh, held, valid) == branch
    except ValueError:
        return False  # why: check_bound then reads the binding again and refuses with its reason


def continued(repo: Path, gh: Gh, number: int, valid: Callable[[str], object]) -> str:
    if not number:
        if not own_branch(repo, gh, valid):
            check_bound(repo, 0)
        return ""
    head = open_head(repo, gh, number, valid)
    ref = fetch(repo, head)
    if on_main(repo, git("merge-base", "HEAD", ref, cwd=repo, error=ValueError, timeout=None)):
        raise ValueError(f"HEAD holds no commit of PR #{number}: run make sync-main PR={number} before editing")
    check_own(repo, number, head, ref)
    check_bound(repo, number)
    return head
