from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path


def summarize(path: Path, opened: datetime, local: datetime) -> dict[str, object] | None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[1:]
    except OSError:
        return None
    total = 0.0
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        try:
            when = datetime.strptime(parts[0][:15], "%Y%m%d-%H%M%S").replace(tzinfo=opened.tzinfo)
            cost = float(parts[3])
        except ValueError:
            continue
        if not math.isfinite(cost) or cost < 0 or not opened <= when <= local:
            continue
        total += cost
    return {"spent": round(total, 2)}
