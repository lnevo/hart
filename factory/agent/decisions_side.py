#!/usr/bin/env hart-python

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import events

ANSWER_DAYS = 3


def answers_file() -> Path:
    return Path(
        os.environ.get("HART_DECISIONS_FILE") or Path.home() / ".cache" / "hart" / "decisions" / "answers.jsonl"
    )


def side_file(name: str) -> Path:
    # why: tickets and comments sit beside the answers file, outside git, as the answers do
    return answers_file().parent / name


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict):
                    out.append(rec)
    except OSError:
        return []
    return out


def append_once(path: Path, rec: dict[str, Any], same: Callable[[dict[str, Any]], bool]) -> bool:
    if any(same(old) for old in read_jsonl(path)):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (json.dumps(rec, ensure_ascii=False) + "\n").encode())
    finally:
        os.close(fd)
    return True


def recent(name: str, now: datetime | None = None) -> list[dict[str, Any]]:
    since = ((now or events.now()) - timedelta(days=ANSWER_DAYS)).isoformat()
    return [r for r in read_jsonl(side_file(name)) if str(r.get("at", "")) >= since]


def ticket_ids(now: datetime | None = None) -> list[str]:
    return [str(t["id"]) for t in recent("tickets.jsonl", now) if t.get("id")]


def refused_ids(now: datetime | None = None) -> list[str]:
    return [str(r["id"]) for r in recent("refused.jsonl", now) if r.get("id")]


def ticket_lines(now: datetime | None = None) -> list[str]:
    found = recent("tickets.jsonl", now)
    if not found:
        return []
    out = [f"Owner tickets for the front desk, last {ANSWER_DAYS} days ({len(found)}):"]
    out += [f"  {t.get('id')} {str(t.get('sent') or t.get('at'))[:16]}: {t.get('text')}" for t in found]
    return out


def comment_ids(now: datetime | None = None) -> list[str]:
    return [str(c["id"]) for c in recent("comments.jsonl", now) if c.get("id")]


def comment_lines(now: datetime | None = None) -> list[str]:
    found = recent("comments.jsonl", now)
    if not found:
        return []
    out = [f"Owner comments on open decisions, last {ANSWER_DAYS} days ({len(found)}; the decision stays open):"]
    out += [
        f"  {c.get('id')} {c.get('project', '')} {c.get('lane', '')}".rstrip() + f": {c.get('note')}" for c in found
    ]
    return out
