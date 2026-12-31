from __future__ import annotations

import json
import math
import os
import re
import stat
import subprocess
import tomllib
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from xml.etree import ElementTree  # nosec B405
from zoneinfo import ZoneInfo

import api_spend as api_spend_rows
import model_pools
import session_spend

BACKUPS = {
    "roster": "jmri/layouts/hart/roster",
    "operations": "jmri/layouts/hart/operations",
    "sts": "ops/hart-ops/data/sts_snapshot/meta.json",
}
RULINGS = "wiki/rulings.toml"
CHECKS = "factory/pipeline/checks.toml"
ROSTER = "jmri/layouts/hart/roster/roster.xml"
SPEED_RUNS = "www/data/speedmatch/index.json"
PI_UNPULLED = "tools/hosts/deploy/pi_unpulled.sh"
STORE = re.compile(r"pi-\d{8}-\d{6}\.xml")


def age(epoch: float, now: datetime) -> dict[str, Any] | None:
    if epoch > now.timestamp():
        return None
    return {
        "saved_at": datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds"),
        "age_seconds": int(now.timestamp() - epoch),
    }


def pi_tables(folder: Path, now: datetime) -> dict[str, Any] | None:
    times = []
    for path in folder.iterdir():
        if not STORE.fullmatch(path.name) or path.is_symlink():
            continue
        try:
            info = path.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode) and info.st_size and path.with_suffix(".xml.base").is_file():
            times.append(info.st_mtime)
    return age(max(times), now) if times else {"none": True}  # why: iterdir raises if folder missing


def pi_unsaved(
    repo: Path, run: Callable[..., Any] = subprocess.run, env: dict[str, str] | None = None, wait: float = 30
) -> list[str] | None:
    """What the Pi holds that the repo lacks (ops, tables, roster), from the deploy gate's own read-only check; None: no reading."""
    try:
        done = run(
            [str(repo / PI_UNPULLED)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            cwd=str(repo),
            timeout=wait,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    words = done.stdout.split()
    return words if done.returncode == 0 and set(words) <= {"ops", "tables", "roster"} else None


def operating_flag(path: Path) -> str | None:
    try:
        path.lstat()
    except FileNotFoundError:
        return "clear"
    except OSError:
        return None
    return "set"


def _text(read: Callable[[str], str], path: str) -> str | None:
    try:
        return read(path)
    except (OSError, subprocess.SubprocessError):
        return None


# why: same selector rules as factory/audit/check_rulings.py enforcer_problem, read at the selected ref
def has_enforcer(
    enforcer: str, checks: dict[str, list[str]], exists: Callable[[str], bool], read: Callable[[str], str]
) -> bool:
    if enforcer == "judgment":
        return True
    kind, _, target = enforcer.partition(":")
    if kind == "check":
        command = checks.get(target) or []
        return bool(command) and all(exists(arg) for arg in command if "/" in arg and arg.endswith((".py", ".sh")))
    if kind == "tool":
        return bool(target) and exists(target)
    if kind == "hook":
        path, _, rule = target.partition(":")
        text = _text(read, path) if rule and exists(path) else None
        named = re.compile(rf"^(?:def\s+)?{re.escape(rule)}\s*[=(]", re.M)
        return text is not None and (f'"{rule}"' in text or f"'{rule}'" in text or bool(named.search(text)))
    if kind == "test":
        path, *names = target.split("::")
        text = _text(read, path) if names and exists(path) else None
        return text is not None and all(re.search(rf"^\s*(?:class|def)\s+{re.escape(n)}\b", text, re.M) for n in names)
    return False


def speed_match(roster: str, index: str) -> dict[str, Any]:
    """Locomotives with a speed-matching run that was used, against the whole roster; and the newest run."""
    # why: the roster is this repo's own file, written by JMRI
    locos = {
        f"{x.get('roadName', '')} {x.get('roadNumber', '')}".strip()
        for x in ElementTree.fromstring(roster).iter("locomotive")  # nosec B314
    }
    runs = json.loads(index)["runs"]
    matched = sorted({run["road"] for run in runs if run["outcome"] == "used"} & locos)
    last = max(runs, key=lambda run: run["start"], default=None)
    return {
        "matched": matched,
        "unmatched": len(locos) - len(matched),
        "latest": {"loco": last["road"], "at": int(last["start"])} if last else None,
    }


def rules(rulings: str, manifest: str, exists: Callable[[str], bool], read: Callable[[str], str]) -> dict[str, Any]:
    checks = {step["name"]: step["cmd"] for step in tomllib.loads(manifest)["step"]}
    rows = tomllib.loads(rulings)["ruling"]
    missing = [
        row["id"]
        for row in rows
        if not row.get("enforcer") or not all(has_enforcer(e.strip(), checks, exists, read) for e in row["enforcer"])
    ]
    return {"count": len(missing), "ids": missing}


NY = ZoneInfo("America/New_York")
API_CAP = 200
CURSOR_FRESH = timedelta(hours=48)


def as_ny(now: datetime) -> datetime:
    return now.astimezone(NY) if now.tzinfo else now.replace(tzinfo=NY)


# why: Thursday 19:00 ET is the grant already open; before that hour the previous Thursday still holds
def week_open(now: datetime) -> datetime:
    local = as_ny(now)
    days = (local.weekday() - 3) % 7
    opened = local.replace(hour=19, minute=0, second=0, microsecond=0) - timedelta(days=days)
    if opened > local:
        opened -= timedelta(days=7)
    return opened


def _percent(value: object) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
        return None
    return value


# why: a missing or stale included-percent file is not recorded, so the page does not keep an old snapshot
def cursor_pool(path: Path, now: datetime) -> dict[str, Any] | None:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        checked = datetime.fromisoformat(str(saved["checked_at"]).replace("Z", "+00:00"))
        day = datetime.fromisoformat(str(saved["resets_on"]))
        percent = _percent(saved["used_percent"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    local = as_ny(now)
    reset = day.astimezone(NY) if day.tzinfo else day.replace(tzinfo=NY)
    checked_ny = checked.astimezone(NY) if checked.tzinfo else None
    if (
        percent is None
        or checked_ny is None
        or checked_ny > local
        or local - checked_ny > CURSOR_FRESH
        or reset <= local
    ):
        return None
    return {"used_percentage": percent, "resets_at": int(reset.timestamp())}


def _stamp(value: object) -> float | None:
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at.timestamp() if at.tzinfo else None


# why: returns the newest rate_limits and the time of its event, or None for the time when the line has no stamp
def _limits(path: Path) -> tuple[dict[str, Any], float | None] | None:
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if size > 524288:  # why: only the tail is read, so a long session file cannot stall the minute build
                handle.seek(size - 524288)
                handle.readline()
            text = handle.read().decode("utf-8", "replace")
    except OSError:
        return None
    found = None
    for line in text.splitlines():
        if '"rate_limits"' not in line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        at = _stamp(obj.get("timestamp")) if isinstance(obj, dict) and "timestamp" in obj else None
        stack: list[Any] = [obj]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                limits = item.get("rate_limits")
                if isinstance(limits, dict):
                    found = (limits, at)
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
    return found


def _newest_sessions(folder: Path) -> list[Path]:
    found: list[tuple[float, Path]] = []
    try:
        paths = folder.rglob("*.jsonl")
    except OSError:
        return []
    for path in paths:
        try:
            found.append((path.stat().st_mtime, path))
        except OSError:
            continue
    found.sort(reverse=True)
    return [path for _, path in found[:5]]


# why: the newest session log holding rate_limits, as (reading time, weekly limit); the time is the event's, else the file's
def _weekly(limits: dict[str, Any]) -> dict[str, Any] | None:
    # why: the weekly limit is the one with a 10080-minute window, in either slot; a log that gives no window length
    # why: keeps it in secondary. Any other window length (the 5-hour one) is never read as the week
    for key in ("secondary", "primary"):
        if isinstance(found := limits.get(key), dict) and found.get("window_minutes") == 10080:
            return found
    found = limits.get("secondary")
    return found if isinstance(found, dict) and found.get("window_minutes") is None else None


def _session_reading(folder: Path) -> tuple[float, Any] | None:
    if not folder.is_dir():
        return None
    for path in _newest_sessions(folder):
        got = _limits(path)
        if not got or (weekly := _weekly(got[0])) is None:
            continue
        at = got[1]
        if at is None:
            try:
                at = path.stat().st_mtime
            except OSError:
                continue
        return at, weekly
    return None


# why: the owner's reading from the Codex usage page covers use off this Mac (cloud, app); only the numbers are read
def _owner_reading(path: Path | None, now: datetime) -> tuple[float, Any] | None:
    if path is None:
        return None
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        at = _stamp(saved["checked_at"])
        weekly = {"used_percent": saved["weekly_used_percent"], "resets_at": saved["weekly_resets_at"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if at is None or at > now.timestamp():
        return None
    return at, weekly


# why: Plus weekly percent from the newer of the last session log and the owner's reading; a passed reset is not recorded
def codex_pool(folder: Path, now: datetime, reading: Path | None = None) -> dict[str, Any] | None:
    found = [r for r in (_session_reading(folder), _owner_reading(reading, now)) if r]
    if not found:
        return None
    weekly = max(found, key=lambda r: r[0])[1]
    if not isinstance(weekly, dict):
        return None
    percent = _percent(weekly.get("used_percent"))
    reset = weekly.get("resets_at")
    if percent is None or type(reset) is not int or reset <= now.timestamp():
        return None
    return {"used_percentage": percent, "resets_at": reset}


# why: a missing ledger is not recorded; a present one sums cost since Thursday 19:00 ET against the locked cap
def api_spend(path: Path, now: datetime) -> dict[str, Any] | None:
    sessions = session_spend.sessions_path(path)
    if not path.is_file() and not sessions.is_file():
        return None
    opened = week_open(now)
    local = as_ny(now)
    summary = api_spend_rows.summarize(path, opened, local) or {"spent": 0.0}
    rec = session_spend.summarize(sessions, opened, local)
    if rec:
        summary = {**summary, "spent": round(float(summary["spent"]) + rec["api"], 2), "sessions": rec}
    reset = opened + timedelta(days=7)
    out = {**summary, "cap": API_CAP, "resets_at": int(reset.timestamp())}
    out.update(api_left(path, now) or {})
    return out


# why: the API grant is given on the 21st (New York time) and ends a month later, so a balance reading holds until the next one
def grant_open(now: datetime) -> datetime:
    opened = as_ny(now).replace(day=21, hour=0, minute=0, second=0, microsecond=0)
    if opened > as_ny(now):
        opened = (opened.replace(day=1) - timedelta(days=1)).replace(day=21)
    return opened


# why: the owner's console reading (balance, at) is the anchor; ledger spend since it is subtracted, so the figure is an estimate
def api_left(ledger: Path, now: datetime) -> dict[str, Any] | None:
    named = os.environ.get("HART_API_BALANCE")
    try:
        saved = tomllib.loads(
            (Path(named) if named else Path.home() / ".config/hart/api-balance.toml").read_text("utf-8")
        )
        balance, at = saved["balance"], datetime.fromisoformat(str(saved["at"]))
    except (OSError, ValueError, KeyError):
        return None
    if isinstance(balance, bool) or not isinstance(balance, (int, float)) or not math.isfinite(balance) or balance < 0:
        return None
    local = as_ny(now)
    at = as_ny(at)
    if at > local or at < grant_open(now):
        return None
    since = api_spend_rows.summarize(ledger, at, local)
    rec = session_spend.summarize(session_spend.sessions_path(ledger), at, local)
    if since is None and rec is None:
        return None
    spent = float(since["spent"]) if since else 0.0
    spent += rec["api"] if rec else 0.0  # why: plan-billed sessions are recorded for visibility, never subtracted
    return {
        "left": round(max(balance - spent, 0.0), 2),
        "read_at": int(at.timestamp()),
        "reading": round(float(balance), 2),
        "estimate": True,
    }


def usage_file(env: str, name: str) -> Path:
    # why: outside Documents, which macOS guards and may hold a program until someone answers on the screen
    return Path(os.environ.get(env) or Path.home() / ".cache/hart/usage" / name)


def build(
    now: datetime,
    ref: str,
    git: Callable[..., str],
    read: Callable[[str], str],
    exists: Callable[[str], bool],
) -> tuple[dict[str, Any], list[str]]:
    backups: dict[str, Any] = dict.fromkeys((*BACKUPS, "pi_tables"))
    pools: dict[str, Any] = {
        "claude": None,
        "grok": cursor_pool(usage_file("HART_CURSOR_USAGE", "cursor.json"), now),
        "codex": codex_pool(
            Path(os.environ.get("HART_CODEX_DIR") or Path.home() / ".codex/sessions"),
            now,
            usage_file("HART_CODEX_USAGE", "codex.json"),
        ),
    }
    data: dict[str, Any] = {
        "built": now.isoformat(timespec="seconds"),
        "backup_ages": backups,
        "operating_flag": operating_flag(
            Path(os.environ.get("HART_OPERATING_FLAG") or Path.home() / ".hart_operating")
        ),
        "model_pools": pools,
        "api_spend": api_spend(
            Path(os.environ.get("HART_API_LEDGER") or Path.home() / ".cache/hart/api-jobs/ledger.tsv"), now
        ),
        "rules_without_enforcer": None,
        "speed_match": None,
    }
    warnings = []
    for name, path in BACKUPS.items():
        if not exists(path):  # why: a deleted backup would otherwise show its deleting commit as the save time
            continue
        try:
            timestamp = git("log", "-1", "--format=%ct", ref, "--", path).strip()
            backups[name] = age(int(timestamp), now) if timestamp else None
        except (OSError, subprocess.SubprocessError, ValueError):
            warnings.append(f"headquarters.json: {name} backup history unavailable")
    try:
        pulled = os.environ.get("HART_PULLED_DIR")
        if not pulled:
            common = git("rev-parse", "--path-format=absolute", "--git-common-dir").strip()
            pulled = str(Path(common).parent / "media" / "pulled-stores")
        backups["pi_tables"] = pi_tables(Path(pulled), now)
    except (OSError, subprocess.SubprocessError):
        warnings.append("headquarters.json: Pi tables backup age unavailable")
    try:
        data["rules_without_enforcer"] = rules(read(RULINGS), read(CHECKS), exists, read)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        warnings.append("headquarters.json: rule coverage unavailable")
    try:
        data["speed_match"] = speed_match(read(ROSTER), read(SPEED_RUNS))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, ElementTree.ParseError):
        warnings.append("headquarters.json: speed matching unavailable")
    weekly = model_pools.read(model_pools.stamp_path(), now)
    if weekly:
        pools["claude"] = weekly._asdict()
    return data, warnings
