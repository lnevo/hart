from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

MIRRORS = ("media", "ops/car-cards", "ops/hart-ops/.venv")
SUBMODULES = ("external/model-railroad-skills",)
RETRY = 600  # why: seconds; longer than a checkout may run, and a failed one is not started at every Bash call
WORKTREES = os.sep + os.path.join(".claude", "worktrees") + os.sep
EXCLUDE_HEADER = "# agent worktree mirror links (factory/ship.py)"


def worktree_of(cwd: str | Path) -> tuple[Path, Path] | None:
    text = os.path.abspath(str(cwd)) + os.sep
    at = text.find(WORKTREES)
    if at <= 0:
        return None
    main = Path(text[:at])
    name = text[at + len(WORKTREES) :].split(os.sep, 1)[0]
    if not name:
        return None
    tree = main / ".claude" / "worktrees" / name
    # why: only a real main checkout (.git folder) and a real worktree (.git file) get links, not a stray folder
    if not (main / ".git").is_dir() or not (tree / ".git").is_file():
        return None
    return tree, main


def exclude_mirrors(common: Path) -> None:
    # why: .gitignore's `.venv/` matches only a folder, so an unlisted link shows as untracked and the sweep keeps it
    exclude = common / "info" / "exclude"
    have = exclude.read_text(encoding="utf-8").splitlines() if exclude.exists() else []
    missing = [f"/{rel}" for rel in MIRRORS if f"/{rel}" not in have]
    if missing:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as f:
            f.write("".join(f"{line}\n" for line in [EXCLUDE_HEADER, *missing]))


def link_mirrors(tree: Path, main: Path, common: Path | None = None) -> list[str]:
    if os.path.realpath(tree) == os.path.realpath(main):
        return []
    # why: lexists, so a path already there (even a broken link) is never replaced
    todo = [rel for rel in MIRRORS if (main / rel).exists() and not os.path.lexists(tree / rel)]
    if not todo:
        return []
    exclude_mirrors(common or main / ".git")
    linked = []
    for rel in todo:
        dst = tree / rel
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.symlink_to(main / rel)
        except FileExistsError:  # why: another call made it between the check and here
            continue
        linked.append(rel)
    return linked


def git_dir(folder: Path) -> Path:
    link = folder / ".git"
    return link if link.is_dir() else folder / link.read_text(encoding="utf-8").removeprefix("gitdir:").strip()


def checked_out(tree: Path, rel: str) -> bool:
    return (tree / rel / ".git").exists() and (git_dir(tree / rel) / "index").exists()  # why: git writes it last


def unfinished(tree: Path) -> list[str]:
    # why: a commit without the submodule has no folder for it, so nothing to check out
    return [rel for rel in SUBMODULES if (tree / rel).is_dir() and not checked_out(tree, rel)]


def submodule_lock(tree: Path) -> Path:
    return git_dir(tree) / "hart-submodules.lock"


def start_submodules(tree: Path) -> bool:
    # why: detached, as a checkout may take a minute; ship.py holds the lock while it runs and make ready waits for it
    script, lock = tree / "factory/ship.py", submodule_lock(tree)
    if not script.is_file() or not unfinished(tree):
        return False
    if lock.exists() and time.time() - lock.stat().st_mtime < RETRY:
        return False
    lock.touch()
    subprocess.Popen(
        [sys.executable, str(script), "submodules"],
        cwd=tree,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return True


def link_for(cwd: str | Path) -> list[str]:
    found = worktree_of(cwd)
    if found is None:
        return []
    tree, main = found
    linked = link_mirrors(tree, main)
    names = ", ".join(f"{rel}/" for rel in linked)
    said = [f"Linked {names} from the main checkout into {tree.name} (read only use)."] if linked else []
    if start_submodules(tree):
        said.append(f"The submodules of {tree.name} are being checked out; make ready waits for them.")
    return [" ".join(said)] if said else []
