#!/usr/bin/env hart-python

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import events

ANSWER_DAYS = 3
PROJECT_FOLDERS = ("wiki/projects", "archive/history/wiki/projects")


def answers_file() -> Path:
    return Path(
        os.environ.get("HART_DECISIONS_FILE") or Path.home() / ".cache" / "hart" / "decisions" / "answers.jsonl"
    )


def side_file(name: str) -> Path:
    # why: tickets and comments sit beside the answers file, outside git, as the answers do
    return answers_file().parent / name


def picks_file() -> Path:
    # why: AskUserQuestion picks (decisions_pick.py); news.py reads only the answers file, so these stay off the site
    return side_file("picks.jsonl")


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


def closed_ticket_ids() -> set[str]:
    return {str(r["id"]) for r in read_jsonl(side_file("ticket-closed.jsonl")) if r.get("id")}


def open_tickets(now: datetime | None = None) -> list[dict[str, Any]]:
    since = ((now or events.now()) - timedelta(days=ANSWER_DAYS)).isoformat()
    closed = closed_ticket_ids()
    return [
        t
        for t in read_jsonl(side_file("tickets.jsonl"))
        if str(t.get("at") or t.get("sent") or "") >= since and str(t.get("id")) not in closed
    ]


def close_ticket(tid: str, note: str = "", now: datetime | None = None) -> bool:
    # why: an id not in tickets.jsonl is an error; False means it was already closed
    tid = tid.strip()
    if not any(str(t.get("id")) == tid for t in read_jsonl(side_file("tickets.jsonl"))):
        raise ValueError(f"no owner ticket {tid!r} in {side_file('tickets.jsonl')}")
    rec = {"id": tid, "at": (now or events.now()).isoformat(), "note": " ".join(note.split())}
    return append_once(side_file("ticket-closed.jsonl"), rec, lambda old: old.get("id") == tid)


def ticket_ids(now: datetime | None = None) -> list[str]:
    return [str(t["id"]) for t in open_tickets(now) if t.get("id")]


def refused_ids(now: datetime | None = None) -> list[str]:
    return [str(r["id"]) for r in recent("refused.jsonl", now) if r.get("id")]


def ticket_lines(now: datetime | None = None) -> list[str]:
    found = open_tickets(now)
    if not found:
        return []
    out = [f"Owner tickets waiting, last {ANSWER_DAYS} days ({len(found)}; close one with make ticket-done ID=<T-id>):"]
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="make ticket-done: close an owner ticket so no list shows it")
    ap.add_argument("--id", required=True)
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)
    try:
        new = close_ticket(args.id, args.note)
    except ValueError as err:
        print(f"ticket-done: {err}", file=sys.stderr)
        return 2
    print(f"{args.id.strip()} closed" if new else f"{args.id.strip()} was already closed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
