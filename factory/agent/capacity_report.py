"""What make capacity prints: each pool's line, or which pool should take a job. Kept out of capacity.py, which every heavy
job loads, because it reads the plans, the API spending and the owner's alerts."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory", root=hartlib.root.find_root(__file__))
import capacity  # noqa: E402
import pool_lines  # noqa: E402
import ship_locks  # noqa: E402


def worktrees_live(git: Callable[..., tuple[int, str]] = capacity.git_out) -> int | None:
    code, out = git("worktree", "list", "--porcelain")
    if code != 0:
        return None
    paths = [line.removeprefix("worktree ") for line in out.splitlines() if line.startswith("worktree ")]
    return sum(not ship_locks.held(path) for path in paths[1:])


def worktrees_line(live: int | None) -> str:
    # why: decision 2 of archive/history/wiki/projects/housekeeping-rest.md: the count is shown here, not scored on the card
    return "worktrees: not read" if live is None else f"worktrees: {live} live besides the main checkout (unscored)"


def print_slots(out: TextIO) -> int:
    print(
        *pool_lines.lines(capacity.snapshot, capacity.remote_snapshot),
        worktrees_line(worktrees_live()),
        sep="\n",
        file=out,
    )
    return capacity.EXIT_GO


def print_advice(kind: str, out: TextIO) -> int:
    print(*pool_lines.advice(kind, capacity.snapshot, capacity.remote_snapshot), sep="\n", file=out)
    return capacity.EXIT_GO


def main(argv: list[str] | None = None, out: TextIO = sys.stdout) -> int:
    opts = capacity.parse(list(sys.argv[1:] if argv is None else argv))
    if opts.job:
        return print_advice(opts.job, out)
    return capacity.main_can(opts, out) if opts.can else print_slots(out)


if __name__ == "__main__":
    sys.exit(main())
