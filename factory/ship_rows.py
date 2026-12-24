from __future__ import annotations

import functools
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "pipeline"))
sys.path.insert(0, str(HERE))
import timing_rows  # noqa: E402
from ship_base import PY  # noqa: E402

STAMP = "%Y-%m-%dT%H:%M:%SZ"


def recorded(fn):
    # why: a row is a record, never a reason a run fails
    @functools.wraps(fn)
    def safe(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
            print(f"{fn.__name__}: row not written: {exc}", file=sys.stderr)

    return safe


CURRENT = {"step": "", "began": time.monotonic()}


def step(name: str):
    CURRENT["step"] = name
    return timing_rows.timed("ready", name)


def sub(name: str):
    return timing_rows.timed("ready-step", name)


def wt_row(topic: str):
    timing_rows.note("created", detail=f"topic={topic}", runner="wt")
    return timing_rows.timed("wt", "created")


def begin_run() -> None:
    run = f"{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}"
    handle, waits = tempfile.mkstemp(prefix="hart-run-waits-")
    os.close(handle)
    os.environ[timing_rows.RUN_ENV], os.environ[timing_rows.WAITS_ENV] = run, waits
    CURRENT.update(step="", began=time.monotonic())


def end_run() -> None:
    if file := os.environ.pop(timing_rows.WAITS_ENV, ""):
        Path(file).unlink(missing_ok=True)
    os.environ.pop(timing_rows.RUN_ENV, None)


def events_dir() -> Path | None:
    value = os.environ.get("HART_EVENTS_DIR")
    return None if value == "off" else Path(value or Path.home() / ".cache/hart/events")


def branch_of(repo: Path) -> str:
    done = subprocess.run(["git", "branch", "--show-current"], cwd=repo, capture_output=True, text=True, timeout=30)
    return done.stdout.strip()


@recorded
def ready_event(repo: Path, error: Exception | None) -> None:
    text = "make ready passed" if error is None else f"make ready failed at {CURRENT['step'] or 'start'}"
    fields = {"branch": branch_of(repo), "exit": 0 if error is None else 1}
    if error is not None:
        reason = str(error).splitlines()[0] if str(error) else type(error).__name__
        seconds = f"{time.monotonic() - CURRENT['began']:.0f}"
        fields |= {"step": CURRENT["step"] or "start", "reason": reason[:300], "seconds": seconds}
    argv = [PY, str(HERE / "agent/events.py"), "ready", text, *(f"{k}={v}" for k, v in fields.items())]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    if done.returncode:
        print(f"make ready: run not logged in the event log: {done.stderr.strip()[-120:]}", file=sys.stderr)


@recorded
def friction(repo: Path, text: str, tool: str, ref: str) -> None:
    folder = events_dir()
    if folder is None:
        return
    now = datetime.now().astimezone()
    event = {"at": now.isoformat(timespec="seconds"), "kind": "friction", "text": text, "sub": "conflict"}
    event |= {"tool": tool, "ref": ref, "branch": branch_of(repo)}
    try:
        (folder / "friction").mkdir(parents=True, exist_ok=True)
        fd = os.open(
            folder / "friction" / f"{now.date().isoformat()}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644
        )
        try:
            os.write(fd, (json.dumps(event, ensure_ascii=False) + "\n").encode())
        finally:
            os.close(fd)
    except OSError as exc:
        print(f"{tool}: friction event not written: {exc}", file=sys.stderr)


def log_rows() -> list[list[str]]:
    path = timing_rows.store()
    try:
        with path.open("rb") as handle:  # type: ignore[union-attr]
            handle.seek(max(0, handle.seek(0, os.SEEK_END) - timing_rows.TAIL_BYTES))
            text = handle.read().decode("utf-8", errors="replace")
    except (OSError, AttributeError):
        return []
    return [ln.split("\t") for ln in text.splitlines() if ln.count("\t") >= 4]


def stamp(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, STAMP).replace(tzinfo=UTC)
    except ValueError:
        return None


@recorded
def pr_row(number: int, worktree: str) -> None:
    rows, mine = log_rows(), str(number)
    words = timing_rows.detail_words
    prior = [c for c in rows if len(c) > 2 and c[1:3] == ["ready", "pr"] and words(c).get("pr") == mine]
    starts, first, passed = 0, "", False
    for c in reversed([c for c in rows if len(c) > 6 and c[1] == "ready" and c[6] == worktree]):
        if c[2] == "pr":
            if words(c).get("pr", mine) != mine:
                break
            passed = passed or c[4] == "ok"
        if c[2] == "start" and c[5] == "ran":
            starts += not passed
            began = stamp(c[0])
            first = (
                datetime.fromtimestamp(began.timestamp() - float(c[3] or 0), UTC).strftime(STAMP) if began else first
            )
    retry = starts > 1
    attempt = 1 + sum(1 for c in prior if words(c).get("retry") == "1") + retry
    detail = f"pr={number} attempt={attempt} pushes={1 + len(prior)}" + (" retry=1" if retry else "")
    timing_rows.note("pr", detail=detail + (f" first={first}" if first else ""))


def landed(number: int) -> None:
    start = next(
        (
            timing_rows.detail_words(c).get("first", "")
            for c in reversed(log_rows())
            if c[1:3] == ["ready", "pr"]
            and timing_rows.detail_words(c).get("pr") == str(number)
            and timing_rows.detail_words(c).get("first")
        ),
        "",
    )
    began = stamp(start)
    if not began:
        print(f"landed row: skipped, no ready row for #{number}")
        return
    seconds = max(0.0, time.time() - began.timestamp())
    timing_rows.note("landed", detail=f"pr={number} start={start}", runner="land")
    timing_rows.record("land", "landed", seconds, "ok")


def noticed(key: str) -> bool:
    folder = events_dir()
    if folder is None:
        return False
    try:
        return any(f'"key": "{key}"' in f.read_text(encoding="utf-8") for f in folder.glob("*.jsonl"))
    except OSError:
        return False


@recorded
def merge_event(number: int, sha: str, body: str) -> None:
    lane = re.match(r"\s*Lane:\s*(\S+)\s+of\s+(\S+)", body or "")
    fields = {"pr": number, "commit": sha} | ({"project": lane.group(2), "lane": lane.group(1)} if lane else {})
    argv = [PY, str(HERE / "agent/events.py"), "merge", f"merged {sha}", *(f"{k}={v}" for k, v in fields.items())]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    if done.returncode:
        print(f"merge event not written: {done.stderr.strip()[-120:]}", file=sys.stderr)
