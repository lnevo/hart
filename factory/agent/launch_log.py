#!/usr/bin/env hart-python
# why: lane L1 of wiki/projects/budget-controls.md; columns and paths are in the pipeline map desc
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

POOLS = ("plan", "api", "cloud", "codex", "grok")
NONE = "-"
MAX_FIELD = 120


class LaunchError(ValueError):
    pass


@dataclass(frozen=True)
class Launch:
    at: datetime
    pool: str
    cap: float | None
    brief: str
    name: str


@dataclass
class PoolTotal:
    launches: int = 0
    cap: float = 0.0


@dataclass
class Totals:
    since: datetime
    pools: dict[str, PoolTotal] = field(default_factory=dict)
    unreadable: int = 0


def log_path() -> Path:
    named = os.environ.get("HART_LAUNCH_LOG")
    if named:
        return Path(named)
    return Path(os.environ.get("HART_CACHE") or Path.home() / ".cache" / "hart") / "launch-log.tsv"


def _text(label: str, value: str | None, required: bool) -> str:
    value = (value or "").strip()
    if not value:
        if required:
            raise LaunchError(f"{label} is required")
        return NONE
    if len(value) > MAX_FIELD or any(ord(c) < 32 or 127 <= ord(c) < 160 or c in "\u2028\u2029" for c in value):
        raise LaunchError(f"{label} must be one line of at most {MAX_FIELD} characters with no tabs")
    return value


def _cap(value: str | None) -> float | None:
    value = (value or "").strip().lstrip("$")
    if not value:
        return None
    try:
        cap = float(value)
    except ValueError:
        raise LaunchError(f"cap must be a number, not {value!r}") from None
    if not math.isfinite(cap) or cap < 0:
        raise LaunchError(f"cap must be zero or more, not {value!r}")
    return cap


def make(pool: str, cap: str | None, brief: str | None, name: str | None, now: datetime) -> Launch:
    pool = (pool or "").strip().lower()
    if pool not in POOLS:
        raise LaunchError(f"pool must be one of {', '.join(POOLS)}, not {pool!r}")
    amount = _cap(cap)
    if pool == "api" and amount is None:
        raise LaunchError("an api launch needs a cap (dollars)")
    return Launch(now, pool, amount, _text("brief", brief, False), _text("name", name, True))


def line(launch: Launch) -> str:
    cap = NONE if launch.cap is None else f"{launch.cap:g}"
    return "\t".join((launch.at.isoformat(timespec="seconds"), launch.pool, cap, launch.brief, launch.name)) + "\n"


def append(path: Path, launch: Launch) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = line(launch).encode("utf-8")
    # why: one write on an O_APPEND descriptor keeps lines from two launchers whole
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def parse(text: str) -> Launch | None:
    parts = text.rstrip("\n").split("\t")
    if len(parts) != 5:
        return None
    at, pool, cap, brief, name = parts
    try:
        when = datetime.fromisoformat(at)
        amount = None if cap == NONE else _cap(cap)
    except (ValueError, LaunchError):
        return None
    if when.tzinfo is None or pool not in POOLS or not name:
        return None
    return Launch(when, pool, amount, brief, name)


def read(path: Path) -> tuple[list[Launch], int]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], 0
    launches, unreadable = [], 0
    for raw in text.split("\n"):
        if not raw.strip():
            continue
        launch = parse(raw)
        if launch is None:
            unreadable += 1
        else:
            launches.append(launch)
    return launches, unreadable


def totals(launches: list[Launch], since: datetime, unreadable: int = 0) -> Totals:
    out = Totals(since, unreadable=unreadable)
    for launch in launches:
        if launch.at < since:
            continue
        pool = out.pools.setdefault(launch.pool, PoolTotal())
        pool.launches += 1
        pool.cap += launch.cap or 0.0
    return out


def summary(path: Path, now: datetime, days: int = 7) -> Totals | None:
    if not path.is_file():
        return None
    launches, unreadable = read(path)
    return totals(launches, now - timedelta(days=days), unreadable)


def as_json(result: Totals) -> dict[str, object]:
    return {
        "since": result.since.isoformat(timespec="seconds"),
        "pools": {
            pool: {"launches": t.launches, "cap": round(t.cap, 2)} for pool in POOLS if (t := result.pools.get(pool))
        },
        "unreadable": result.unreadable,
    }


def render(result: Totals, days: int) -> str:
    parts = []
    for pool in POOLS:
        t = result.pools.get(pool)
        if not t:
            continue
        cap = f", ${t.cap:.2f} cap" if t.cap else ""
        parts.append(f"{pool} {t.launches}{cap}")
    text = f"Launches by pool, last {days} day{'' if days == 1 else 's'}: " + ("; ".join(parts) if parts else "none")
    if result.unreadable:
        text += f" ({result.unreadable} unreadable lines in the launch log)"
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="launch log: record a launch with its pool, or total launches by pool")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="append one launch")
    a.add_argument("--pool", required=True, help=" | ".join(POOLS))
    a.add_argument("--cap", default="", help="spend cap; dollars, required for api")
    a.add_argument("--brief", default="", help="brief id, such as a lane id")
    a.add_argument("--name", required=True, help="agent or job name")
    t = sub.add_parser("totals", help="launches and caps by pool")
    t.add_argument("--days", type=int, default=7)
    t.add_argument("--json", action="store_true")
    t.add_argument("--quiet", action="store_true", help="print nothing when no launch log exists or it is empty")
    args = ap.parse_args(argv)
    path = log_path()
    now = datetime.now().astimezone()
    if args.cmd == "add":
        try:
            launch = make(args.pool, args.cap, args.brief, args.name, now)
            append(path, launch)
        except (LaunchError, OSError) as exc:
            print(f"launch-log: {exc}", file=sys.stderr)
            return 2
        print(f"launch-log: {launch.pool} {launch.name} recorded in {path}")
        return 0
    if args.days < 1:
        print("launch-log: --days must be 1 or more", file=sys.stderr)
        return 2
    result = summary(path, now, args.days)
    if result is None or (args.quiet and not result.pools and not result.unreadable):
        if not args.quiet:
            print(f"launch-log: no launch log yet at {path}" if result is None else render(result, args.days))
        return 0
    print(json.dumps(as_json(result), indent=2) if args.json else render(result, args.days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
