#!/usr/bin/env hart-python
# why: lane session-spend of archive/history/wiki/projects/headquarters.md; one row per Claude session, billed to the API key or the plan
from __future__ import annotations

import fcntl
import math
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

HEADER = "session\tbilled\tcost_usd\tstarted\tat"
SESSION = re.compile(r"\A[A-Za-z0-9_-]{1,128}\Z")
# why: only these environment variables mean a key pays for the session; their values are never read, only whether they are set
KEY_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


def sessions_path(ledger: Path | None = None) -> Path:
    named = os.environ.get("HART_API_SESSIONS")
    if named:
        return Path(named)
    return (ledger.parent if ledger else Path.home() / ".cache/hart/api-jobs") / "sessions.tsv"


def billed_to(env: dict[str, str] | os._Environ[str]) -> str | None:
    # why: make api jobs set HART_API_JOB and have a ledger row of their own; counting their session too would double them
    if env.get("HART_API_JOB"):
        return None
    return "api" if any(env.get(k) for k in KEY_VARS) else "plan"


def cost_of(data: Any) -> float | None:
    cost = data.get("cost") if isinstance(data, dict) else None
    value = cost.get("total_cost_usd") if isinstance(cost, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return None
    return float(value)


def load(path: Path) -> dict[str, list[str]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[1:]
    except OSError:
        return {}
    rows = (line.split("\t") for line in lines)
    return {r[0]: r for r in rows if len(r) == 5}


def upsert(path: Path, session: str, billed: str, cost: float, now: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # why: two statuslines can write at once; the lock keeps one from replacing the file with a copy that lacks the other's row
    with open(path.with_name(path.name + ".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = load(path)
        old = rows.get(session)
        started = old[3] if old else now.isoformat()
        total = f"{max(cost, float(old[2]) if old and old[1] == billed else 0.0):.4f}"
        if old and old[1:3] == [billed, total]:
            return  # why: the status line redraws many times a minute; a row that would only get a new time is not a change
        rows[session] = [
            session,
            billed,
            total,
            started,
            now.isoformat(),
        ]
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".sessions-", delete=False) as tmp:
            try:
                tmp.write(HEADER + "\n" + "".join("\t".join(r) + "\n" for r in rows.values()))
                tmp.flush()
                os.replace(tmp.name, path)
            except BaseException:
                Path(tmp.name).unlink(missing_ok=True)
                raise


def record(data: Any, now: datetime, env: dict[str, str] | os._Environ[str] | None = None) -> bool:
    session = data.get("session_id") if isinstance(data, dict) else None
    billed, cost = billed_to(os.environ if env is None else env), cost_of(data)
    if not isinstance(session, str) or not SESSION.match(session) or billed is None or cost is None:
        return False
    upsert(sessions_path(), session, billed, cost, now)
    return True


def summarize(path: Path, opened: datetime, local: datetime) -> dict[str, Any] | None:
    # why: a cost is a running total; a session that began before the window is left out whole (an undercount, never a double count)
    if not path.is_file():
        return None
    out = {"api": 0.0, "plan": 0.0, "sessions": 0}
    for row in load(path).values():
        try:
            started = datetime.fromisoformat(row[3])
            cost = float(row[2])
        except ValueError:
            continue
        if row[1] not in ("api", "plan") or not math.isfinite(cost) or cost < 0:
            continue
        if started.tzinfo is None or not opened <= started <= local:
            continue
        out[row[1]] += cost
        out["sessions"] += 1
    return out
