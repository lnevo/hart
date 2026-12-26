from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path

MODELS = ("sonnet", "opus", "fable")
SCAN_BYTES = 64 * 1024


# why: log.jsonl is a stream of events; only the first line with a model field matters, so the read stops at SCAN_BYTES
def model_of(folder: Path) -> str:
    try:
        with (folder / "log.jsonl").open("rb") as handle:
            head = handle.read(SCAN_BYTES)
    except OSError:
        return "unknown"
    for raw in head.splitlines():
        try:
            event = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        name = event.get("model") if isinstance(event, dict) else None
        if isinstance(name, str) and name:
            lowered = name.lower()
            return next((m for m in MODELS if m in lowered), "other")
    return "unknown"


def summarize(path: Path, jobs: Path, opened: datetime, local: datetime) -> dict[str, object] | None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[1:]
    except OSError:
        return None
    total = 0.0
    by_model: dict[str, float] = {}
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
        # why: the id names a folder; one with a slash or a dot-dot would read outside the jobs folder
        model = model_of(jobs / parts[0]) if re.fullmatch(r"[\w.-]+", parts[0]) and ".." not in parts[0] else "unknown"
        by_model[model] = by_model.get(model, 0.0) + cost
    models = [{"name": n, "spent": round(v, 2)} for n, v in sorted(by_model.items(), key=lambda kv: -kv[1]) if v]
    return {"spent": round(total, 2), "by_model": models}
