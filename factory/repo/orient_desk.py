from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from pathlib import Path

DESK_ENV = "HART_DESK_QUEUE"  # why: the tests point the Desk line at a temporary file
DESK_FRESH = timedelta(
    minutes=90
)  # why: the desk rewrites its queue at each launch or merge; 90 minutes unchanged is a desk gone
DESK_LINES = 4
DESK_WIDTH = 110
DESK_NONE = "Desk: none (first-come on make capacity)"
HOLDER = re.compile(r"^\s*(?:Holder|Desk):\s*(\S.*?)\s*$", re.I)


def desk_path() -> Path:
    return Path(os.environ.get(DESK_ENV) or Path.home() / ".cache" / "hart" / "desk-queue.md")


def short(text: str, width: int = DESK_WIDTH) -> str:
    return text if len(text) <= width else text[: width - 3] + "..."


def desk_lines(path: Path | None = None, now: datetime | None = None) -> list[str]:
    path = path or desk_path()
    now = now or datetime.now().astimezone()
    try:
        changed = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [DESK_NONE]
    if now - changed > DESK_FRESH:
        return [DESK_NONE]
    holder, queue = "Dispatch", []
    for line in text.splitlines():
        if m := HOLDER.match(line):
            holder = m.group(1)
        elif line.strip() and not line.lstrip().startswith(("#", "```", "<!--")):
            queue.append(line.strip())
    if not queue:
        return [DESK_NONE]
    more = [f"  and {len(queue) - DESK_LINES} more: {path}"] if len(queue) > DESK_LINES else []
    head = f"Desk: {short(holder, 40)}, queue of {changed:%H:%M} (leads ask the desk for a launch go):"
    return [head, *[f"  {short(q)}" for q in queue[:DESK_LINES]], *more]
