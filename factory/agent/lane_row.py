#!/usr/bin/env hart-python
"""Lane U-L12 of wiki/projects/ux-eight.md: make wt stops when a lane has neither a Lanes table row nor WHAT=."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status")
import work  # noqa: E402

FIX = 'add the row to the page on main first, or give the lane one line: make wt ... LANE={lane} WHAT="<what it does>"'


def problem(project: str, lane: str, pages: dict[str, str] | None, what: str = "") -> str:
    if not project or not lane or what.strip():
        return ""
    if project == work.unowned.ID:  # why: one-off work has no page, so no Lanes table to read the line from
        return f'unowned has no page and no Lanes table; give the lane one line: make wt ... LANE={lane} WHAT="..."'
    page = f"wiki/projects/{project}.md"
    if pages is None:
        return (
            f"git could not read {page} on origin/main, so the Lanes table row for {lane} was not checked; "
            + FIX.format(lane=lane)
        )
    if project not in pages:
        return f"{page} is not on origin/main, so {lane} has no Lanes table row; " + FIX.format(lane=lane)
    if work.lane_what(work.lane_whats(pages[project]), lane):
        return ""
    return f"{page} has no row for {lane} in its Lanes table (| Lane | What |); " + FIX.format(lane=lane)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stop make wt when a lane has no description for the status portal.")
    ap.add_argument("project", help="the wiki/projects page, no .md")
    ap.add_argument("lane", help="the lane id, as in 3-L7")
    ap.add_argument("--what", default="", help="the lane's one-line description (make wt WHAT=)")
    args = ap.parse_args(argv)
    try:
        pages: dict[str, str] | None = work.read_pages(only={args.project})
    except (OSError, subprocess.SubprocessError):
        pages = None
    msg = problem(args.project, args.lane, pages, args.what)
    if msg:
        print(f"make wt: stopped, no worktree made: {msg}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
