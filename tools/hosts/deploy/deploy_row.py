#!/usr/bin/env hart-python
"""The deploy scripts' row in the event log, read by the status portal (wiki/pipelines/factory-status.md)."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import deploy_lock

OFF = "off"  # why: HART_EVENTS_DIR=off writes nothing; the unit runs set it
NUMBERS = ("pr", "exit")  # why: the only fields stored as numbers, as events.py stores them


def events_dir() -> Path:
    return Path(os.environ.get("HART_EVENTS_DIR") or Path.home() / ".cache" / "hart" / "events")


def write_line(event: dict[str, Any], when: datetime, folder: Path) -> None:
    # why: one write call per line, so lines from several processes never interleave
    folder.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(event, ensure_ascii=False) + "\n").encode()
    fd = os.open(folder / f"{when.date().isoformat()}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def parse_fields(pairs: list[str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for kv in pairs:
        key, sep, raw = kv.partition("=")
        if not sep or not key:
            raise ValueError(f"not key=value: {kv!r}")
        if key in NUMBERS and not raw.strip().lstrip("-").isdigit():
            raise ValueError(f"{key} must be an integer, not {raw!r}")
        fields[key] = int(raw) if key in NUMBERS else raw
    return fields


def deploy_row(text: str, fields: dict[str, Any]) -> None:
    when = datetime.now().astimezone().replace(microsecond=0)
    event = {
        "at": when.isoformat(),
        "kind": "deploy",
        **({"text": text} if text else {}),
        **{k: v for k, v in fields.items() if v is not None and v != ""},
    }
    if os.environ.get("HART_EVENTS_DIR") != OFF:
        write_line(event, when, events_dir())


def host_rows(text: str, fields: dict[str, Any]) -> None:
    # why: done=pi is a host that got the whole deploy before a later one failed, so each host has its own result
    done = fields.get("done")
    fields = {k: v for k, v in fields.items() if k != "done"}
    if not done:
        deploy_row(text, fields)
        return
    for host in str(fields.get("host", "")).split("+"):
        code = 0 if host == done else fields.get("exit")
        deploy_row(f"layout deploy to {host} exit {code}", {**fields, "host": host, "exit": code})


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print("usage: deploy_row.py TEXT [key=value ...]", file=sys.stderr)
        return 2
    try:
        fields = parse_fields(args[1:])
    except ValueError as err:
        print(f"deploy_row.py: error: {err}", file=sys.stderr)
        return 2
    try:
        host_rows(args[0], fields)
    except OSError as err:  # why: the log is a record, never a reason for the calling tool to fail
        print(f"events: not written: {err}", file=sys.stderr)
    deploy_lock.flow_rows().deploy_end(fields)  # why: the step-timings row; the timings lane moves it
    return 0


if __name__ == "__main__":
    sys.exit(main())
