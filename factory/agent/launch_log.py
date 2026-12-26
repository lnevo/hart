#!/usr/bin/env hart-python
# why: lane L1 of archive/history/wiki/projects/budget-controls.md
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
END = "end"
PACE = "pace"  # why: api_pace.py (L4) writes one hold or launch line per desk tick; read() skips them
OVERRUN = 0.25
NO_RESULT = "no result file"


class LaunchError(ValueError):
    pass


@dataclass(frozen=True)
class Launch:
    at: datetime
    pool: str
    cap: float | None
    brief: str
    name: str


@dataclass(frozen=True)
class End:
    at: datetime
    pool: str
    cap: float | None
    brief: str
    name: str
    cost: float | None
    tokens_in: int | None
    tokens_out: int | None
    status: str

    @property
    def overrun(self) -> bool:
        # why: L2 flags a job that spent more than 25% over its cap; exactly 25% over is not flagged
        if self.cost is None or self.cap is None:
            return False
        return round(self.cost, 6) > round(self.cap * (1 + OVERRUN), 6)


@dataclass
class PoolTotal:
    launches: int = 0
    cap: float = 0.0
    ended: int = 0
    spent: float = 0.0
    unknown: int = 0


@dataclass
class Totals:
    since: datetime
    pools: dict[str, PoolTotal] = field(default_factory=dict)
    unreadable: int = 0
    overruns: list[End] = field(default_factory=list)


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
    cap = NONE if launch.cap is None else f"{launch.cap:.12g}"
    return "\t".join((launch.at.isoformat(timespec="seconds"), launch.pool, cap, launch.brief, launch.name)) + "\n"


def _clean(value: object) -> str:
    text = "".join(c if c.isprintable() else " " for c in str(value or "")).strip()
    return text[:MAX_FIELD] or NONE


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


# why: model_usage (camelCase, per model) is the whole job; usage (snake_case) is the fallback
TOKEN_KEYS = {
    "model_usage": (("inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"), "outputTokens"),
    "usage": (("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"), "output_tokens"),
}


def _tokens(result: dict[str, object]) -> tuple[int | None, int | None]:
    per_model = result.get("model_usage")
    if isinstance(per_model, dict) and per_model:
        rows, (ins, out) = list(per_model.values()), TOKEN_KEYS["model_usage"]
    elif isinstance(usage := result.get("usage"), dict):
        rows, (ins, out) = [usage], TOKEN_KEYS["usage"]
    else:
        return None, None
    if not all(isinstance(r, dict) for r in rows):
        return None, None
    total_in = total_out = 0
    for r in rows:
        ins_n = [_number(r.get(k, 0)) for k in ins]
        out_n = _number(r.get(out, 0))
        if out_n is None or any(n is None for n in ins_n):
            return None, None
        total_in += int(sum(n for n in ins_n if n is not None))
        total_out += int(out_n)
    return total_in, total_out


@dataclass(frozen=True)
class JobTags:
    pool: str
    cap: str | None = None
    brief: str | None = None
    name: str | None = None


def read_result(result_file: Path) -> tuple[dict[str, object], str]:
    try:
        result = json.loads(result_file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, NO_RESULT
    except (OSError, ValueError):
        return {}, "unreadable result file"
    if not isinstance(result, dict):
        return {}, "unreadable result file"
    return result, _clean(result.get("status"))


def end_from_result(result_file: Path, tags: JobTags, now: datetime) -> End:
    pool = (tags.pool or "").strip().lower()
    if pool not in POOLS:
        raise LaunchError(f"pool must be one of {', '.join(POOLS)}, not {pool!r}")
    result, status = read_result(result_file)
    amount = _cap(tags.cap) if (tags.cap or "").strip() else _number(result.get("budget"))
    label = _text("name", tags.name or _clean(result.get("id") or result_file.parent.name), True)
    tokens_in, tokens_out = _tokens(result)
    cost = _number(result.get("cost_usd"))
    return End(now, pool, amount, _text("brief", tags.brief, False), label, cost, tokens_in, tokens_out, status)


def end_line(end: End) -> str:
    def show(value: float | int | None) -> str:
        return NONE if value is None else f"{value:.12g}" if isinstance(value, float) else str(value)

    fields = (
        end.at.isoformat(timespec="seconds"),
        END,
        end.pool,
        show(end.cap),
        end.brief,
        end.name,
        show(end.cost),
        show(end.tokens_in),
        show(end.tokens_out),
        end.status,
    )
    return "\t".join(fields) + "\n"


def parse_end(text: str) -> End | None:
    parts = text.rstrip("\n").split("\t")
    if len(parts) != 10 or parts[1] != END:
        return None
    at, _, pool, cap, brief, name, cost, tokens_in, tokens_out, status = parts
    try:
        when = datetime.fromisoformat(at)
        amount = None if cap == NONE else _cap(cap)
        spent = None if cost == NONE else _cap(cost)
        t_in = None if tokens_in == NONE else int(tokens_in)
        t_out = None if tokens_out == NONE else int(tokens_out)
    except (ValueError, LaunchError):
        return None
    if when.tzinfo is None or pool not in POOLS or not name:
        return None
    if (cap != NONE and amount is None) or (cost != NONE and spent is None):  # why: only NONE means unknown
        return None
    return End(when, pool, amount, brief, name, spent, t_in, t_out, status)


def append(path: Path, launch: Launch | End) -> None:
    append_text(path, end_line(launch) if isinstance(launch, End) else line(launch))


def append_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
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


def _before(raw: str, since: datetime | None) -> bool:
    try:
        return since is not None and datetime.fromisoformat(raw.split("\t")[0]) < since
    except (ValueError, TypeError):
        return False


def read(path: Path, since: datetime | None = None) -> tuple[list[Launch | End], int]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], 0
    launches, unreadable = [], 0
    for raw in text.split("\n"):
        if not raw.strip() or raw.split("\t")[1:2] == [PACE]:
            continue
        launch = parse_end(raw) or parse(raw)
        if launch is None:
            unreadable += not _before(raw, since)
        else:
            launches.append(launch)
    return launches, unreadable


def totals(launches: list[Launch | End], since: datetime, unreadable: int = 0) -> Totals:
    out = Totals(since, unreadable=unreadable)
    for launch in launches:
        if launch.at < since:
            continue
        pool = out.pools.setdefault(launch.pool, PoolTotal())
        if isinstance(launch, Launch):
            pool.launches += 1
            pool.cap += launch.cap or 0.0
            continue
        pool.ended += 1
        if launch.cost is None:
            pool.unknown += 1
        else:
            pool.spent += launch.cost
        if launch.overrun:
            out.overruns.append(launch)
    return out


def summary(path: Path, now: datetime, days: int = 7) -> Totals | None:
    if not path.is_file():
        return None
    launches, unreadable = read(path)
    return totals(launches, now - timedelta(days=days), unreadable)


def _pool_json(pool: str, t: PoolTotal, overruns: list[End]) -> dict[str, object]:
    entry: dict[str, object] = {"launches": t.launches, "cap": round(t.cap, 2)}
    if t.ended:
        # why: counts, cap sums and spent dollars only; job names and brief ids stay out of the public portal (headquarters.launch_pools)
        entry |= {
            "ended": t.ended,
            "spent": round(t.spent, 2),
            "unknown": t.unknown,
            "overruns": sum(e.pool == pool for e in overruns),
        }
    return entry


def as_json(result: Totals) -> dict[str, object]:
    return {
        "since": result.since.isoformat(timespec="seconds"),
        "pools": {pool: _pool_json(pool, t, result.overruns) for pool in POOLS if (t := result.pools.get(pool))},
        "unreadable": result.unreadable,
    }


def render(result: Totals, days: int) -> str:
    parts = []
    for pool in POOLS:
        t = result.pools.get(pool)
        if not t:
            continue
        cap = f", ${t.cap:.2f} cap" if t.cap else ""
        spent = f", ${t.spent:.2f} spent in {t.ended} ended" if t.ended else ""
        unknown = f" ({t.unknown} with no spend figure)" if t.unknown else ""
        parts.append(f"{pool} {t.launches}{cap}{spent}{unknown}")
    text = f"Launches by pool, last {days} day{'' if days == 1 else 's'}: " + ("; ".join(parts) if parts else "none")
    if result.unreadable:
        text += f" ({result.unreadable} unreadable lines in the launch log)"
    if result.overruns:
        jobs = ", ".join(f"{e.name} ${e.cost:.2f} of ${e.cap:.2f}" for e in result.overruns if e.cost is not None)
        text += f"\nOVERRUN, more than {OVERRUN:.0%} over the cap: {jobs}"
    return text


def _record_end(path: Path, args: argparse.Namespace, now: datetime) -> int:
    try:
        end = end_from_result(args.result, JobTags(args.pool, args.cap, args.brief, args.name), now)
        if any(isinstance(e, End) and (e.pool, e.name) == (end.pool, end.name) for e in read(path)[0]):
            print(f"launch-log: {end.pool} {end.name} already ended; not recorded twice", file=sys.stderr)
            return 0
        append(path, end)
    except (LaunchError, OSError) as exc:
        print(f"launch-log: {exc}", file=sys.stderr)
        return 2
    if end.cost is None:
        print(f"launch-log: {end.name}: {end.status}, no spend figure; recorded in {path}", file=sys.stderr)
        return 1
    print(f"launch-log: {end.pool} {end.name} ended, ${end.cost:.2f} spent; recorded in {path}")
    if end.overrun:
        print(
            f"launch-log: OVERRUN: {end.name} spent ${end.cost:.2f}, more than {OVERRUN:.0%} over its ${end.cap:.2f} cap",
            file=sys.stderr,
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="launch log: record a launch with its pool, or total launches by pool")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="append one launch")
    a.add_argument("--pool", required=True, help=" | ".join(POOLS))
    a.add_argument("--cap", default="", help="spend cap; dollars, required for api")
    a.add_argument("--brief", default="", help="brief id, such as a lane id")
    a.add_argument("--name", required=True, help="agent or job name")
    e = sub.add_parser("end", help="append the real spend of a job that ended, from its result.json")
    e.add_argument("--result", required=True, type=Path, help="the job's result.json (~/.cache/hart/api-jobs/<id>/)")
    e.add_argument("--pool", default="api", help=" | ".join(POOLS))
    e.add_argument("--cap", default="", help="spend cap in dollars; default: the result's budget")
    e.add_argument("--brief", default="", help="brief id, such as a lane id")
    e.add_argument("--name", default="", help="job name; default: the result's id")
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
    if args.cmd == "end":
        return _record_end(path, args, now)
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
