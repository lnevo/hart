"""The context-trial graphs' data, cached (wiki/projects/clear-session.md, lane F-graphs)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import hartlib.root  # why: on sys.path already; work.py, the only importer, puts tools/hartlib/src there

CACHE = Path(os.environ.get("HART_CTX_TRIAL_CACHE") or Path.home() / ".cache" / "hart" / "status" / "ctx-trial.json")
# why: the script is found from this file, not the cwd: cron runs the status code from a copy of origin/main
SCRIPT = hartlib.root.find_root(__file__) / "factory" / "agent" / "ctx_measure.py"
REFRESH = timedelta(minutes=30)
TIMEOUT = 120

# why: D1214-7ad9, wiki/projects/clear-session.md: the baseline is 12-10 to 12-13 inclusive, the trial's first full day 12-15
BASELINE_FROM = "2026-12-10"
BASELINE_TO = "2026-12-13"
TRIAL = "2026-12-15"
FIELDS = ("turns", "cost", "tokens", "big_turns", "big_cost", "compactions", "cold")


def day_row(rec: dict[str, Any]) -> dict[str, Any]:
    return {"day": str(rec["day"]), **{k: rec.get(k) or 0 for k in FIELDS}}


def parse(out: str) -> list[dict[str, Any]]:
    rows = []
    for line in out.splitlines():
        if line.lstrip().startswith("{"):
            rows.append(day_row(json.loads(line)))
    return rows


def load(cache: Path = CACHE) -> dict[str, Any] | None:
    try:
        d = json.loads(cache.read_text(encoding="utf-8"))
        return d if isinstance(d.get("rows"), list) and d.get("fetched") else None
    except (OSError, ValueError, AttributeError):
        return None


def fresh(old: dict[str, Any] | None, now: datetime) -> bool:
    try:
        return old is not None and now - datetime.fromisoformat(old["fetched"]) < REFRESH
    except (ValueError, TypeError):
        return False


def refresh(now: datetime, cache: Path = CACHE, script: Path = SCRIPT, run=subprocess.run) -> dict[str, Any] | None:
    old = load(cache)
    if fresh(old, now) or not script.is_file():
        return old
    until = (now.date() + timedelta(days=1)).isoformat()
    try:
        p = run(
            [sys.executable, str(script), "--since", BASELINE_FROM, "--until", until, "--daily"],
            capture_output=True, text=True, timeout=TIMEOUT, check=True,
        )  # fmt: skip
        new = {"fetched": now.isoformat(timespec="seconds"), "rows": parse(p.stdout)}
        tmp = cache.with_suffix(".tmp")
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(new, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, cache)
        return new
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print(f"ctx_trial: kept the old cache: {e}", file=sys.stderr)
        return old


def block(now: datetime, sample: bool = True, cache: Path = CACHE, script: Path = SCRIPT) -> dict[str, Any]:
    d = refresh(now, cache, script) if sample else load(cache)
    return {
        "rows": (d or {}).get("rows", []),
        "baseline_from": BASELINE_FROM,
        "baseline_to": BASELINE_TO,
        "trial": TRIAL,
    }


assert date.fromisoformat(BASELINE_FROM) < date.fromisoformat(BASELINE_TO) < date.fromisoformat(TRIAL)
