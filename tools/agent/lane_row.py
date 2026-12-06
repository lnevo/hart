#!/usr/bin/env python3
"""Lane P-L32 of wiki/projects/process-reset.md: make wt warns when a lane has no Lanes table row."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/status")
import work  # noqa: E402

USAGE = "usage: python3 tools/agent/lane_row.py <wiki/projects page, no .md> <lane id>"


def warning(project: str, lane: str, pages: dict[str, str] | None) -> str:
    if not project or not lane:
        return ""
    page = f"wiki/projects/{project}.md"
    if pages is None:
        return f"warning: git could not read {page} on origin/main; the Lanes table row for {lane} was not checked"
    if project not in pages:
        return f"warning: {page} is not on origin/main; the status portal shows no description for {lane}"
    if work.lane_what(work.lane_whats(pages[project]), lane):
        return ""
    return (
        f"warning: {page} has no row for {lane} in its Lanes table (| Lane | What |); "
        "add one before the lane starts, so the status portal says what the lane is"
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(USAGE, file=sys.stderr)
        return 0
    try:
        pages: dict[str, str] | None = work.read_pages(only={args[0]})
    except (OSError, subprocess.SubprocessError):
        pages = None
    msg = warning(args[0], args[1], pages)
    if msg:
        print(msg, file=sys.stderr)
    return 0  # why: a missing row is a warning; make wt goes on


if __name__ == "__main__":
    sys.exit(main())
