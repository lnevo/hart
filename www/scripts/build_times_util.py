from __future__ import annotations

import re
from datetime import UTC, datetime


def job_name(job: dict) -> str:
    # why: since 2026-12-31 one job, check, runs the path's checks; the page keeps the name of the job that ran them before
    ran = [s["name"] for s in job.get("steps", []) if s.get("conclusion") in ("success", "failure")]
    if job["name"] != "check":
        return job["name"]
    return (
        "checks"
        if any(n.endswith("check.sh") for n in ran)
        else "docs-light"
        if "Quick docs checks" in ran
        else "check"
    )


# why: the job that runs check.sh: "checks", or one of the three shards of a run before 2026-12-30
SHARD = re.compile(r"check shard (\d+)/\d+|checks$")


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


def seconds_between(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    try:
        gap = (parse(end) - parse(start)).total_seconds()
    except ValueError:
        return None
    return int(gap) if gap > 0 else None


def number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None
