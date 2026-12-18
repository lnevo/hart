"""The Claude weekly allowance stamp from Claude Code's existing statusline."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple


class Weekly(NamedTuple):
    used_percentage: int | float
    resets_at: int
    observed_at: int


def stamp_path() -> Path:
    folder = Path(os.environ.get("HART_STATUSLINE_DIR") or Path.home() / ".cache" / "hart" / "statusline")
    return folder / "claude-weekly.json"


def read(path: Path, now: datetime) -> Weekly | None:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(saved, list) or len(saved) != 3:
            return None
        last = reading(*saved)
    except (OSError, ValueError):
        return None
    return last if last and last.observed_at <= now.timestamp() < last.resets_at else None


def reading(percent: object, reset: object, observed: int) -> Weekly | None:
    if (
        isinstance(percent, bool)
        or not isinstance(percent, (int, float))
        or not 0 <= percent <= 100
        or type(reset) is not int
        or type(observed) is not int
        or not 0 < observed < reset <= observed + timedelta(days=7, minutes=1).total_seconds()
    ):
        return None
    return Weekly(percent, reset, observed)


def capture(path: Path, percent: object, reset: object, now: datetime) -> None:
    current = reading(percent, reset, int(now.timestamp()))
    if current is None:
        return
    last = read(path, now)
    if last and last.resets_at == current.resets_at and current.observed_at - last.observed_at < 3600:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            json.dump(current, tmp)
            tmp.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
