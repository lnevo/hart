#!/usr/bin/env python3
"""A takeover branch takes in origin/main, its own Coordinator line kept (wiki/projects/scores-uplift.md, S-L2)."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo", root=hartlib.root.find_root(__file__))
import lanes  # noqa: E402
import ready  # noqa: E402


def resync(tree: Path, rel: str, rewrite: Callable[[str], str]) -> bool:
    ready.git(tree, "fetch", "-q", "origin", "main")
    base = ready.git(tree, "merge-base", "HEAD", "origin/main")
    if subprocess.run(["git", "diff", "--quiet", base, "origin/main", "--", rel], cwd=tree).returncode == 0:
        return False
    done = subprocess.run(
        ["git", "merge", "--no-ff", "--no-commit", "origin/main"], cwd=tree, capture_output=True, text=True
    )
    started = subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=tree, capture_output=True)
    if started.returncode != 0:
        # why: a refused merge (say, untracked files in the way) has nothing to finish; committing would skip main
        why = (done.stdout + done.stderr).strip() or f"exit {done.returncode}"
        raise ready.ReadyError(f"git merge origin/main did not start: {why}")
    try:
        stuck = set(ready.git_paths(tree, "diff", "--name-only", "--diff-filter=U")) - {rel}
        if stuck:
            raise ready.ReadyError(
                f"merging origin/main conflicts outside the page ({' '.join(sorted(stuck))}); aborted"
            )
        (tree / rel).write_text(rewrite(ready.run(tree, "git", "show", f"origin/main:{rel}")), encoding="utf-8")
        msg = f"Merge origin/main: keep this takeover's Coordinator line in {rel}"
        ready.commit(tree, [rel], msg, ready.read_attribution(tree))
    except BaseException:
        # why: a merge left half done blocks the next make ready in this worktree
        subprocess.run(["git", "merge", "--abort"], cwd=tree, capture_output=True)
        raise
    ready.push(tree, ready.git(tree, "rev-parse", "--abbrev-ref", "HEAD"))
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("tree", type=Path)
    ap.add_argument("page", help="the project page, relative to the tree")
    ap.add_argument("--name", required=True)
    ap.add_argument("--at", required=True, help="the coordinator event's time, ISO 8601")
    args = ap.parse_args(argv)
    try:
        at = datetime.fromisoformat(args.at).astimezone()
        merged = resync(args.tree, args.page, lambda text: lanes.set_coordinator_line(text, args.name, at))
    except (ValueError, OSError, ready.ReadyError, lanes.LaneError) as err:
        print(f"takeover_resync: {err}", flush=True)
        return 1
    print("merged" if merged else "unchanged", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
