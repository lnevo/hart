#!/usr/bin/env hart-python
"""Session hand-off record: the sender files the hand-off for its successor, the successor's SessionStart hook reads it.

The live steps are Claude Code tools: ListAgents shows which sessions are live, SendMessage with notify_when_idle tells
the chosen successor to start. This file holds the text, so it survives the successor's /clear, and the read mark that
tells the sender the successor has it (the old session stands down only after that). The Superintendent clears the
desk and the desk clears the Superintendent (D1214-8f14); a session never hands off to itself, so the desk cannot
clear itself through this file.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import session_inbox
import session_registry

MAX_CHARS = 6000  # why: the text reaches the successor as start-up context, whose preview is a few KB
HOW = (
    "Hand-off: run ListAgents, ask the idle sessions, pick the first that says yes, run `make handoff-send TO=<name> "
    "FROM=<you> FILE=<text>`, then SendMessage to it with notify_when_idle. Stand down after `make handoff-status` says read."
)


class HandoffError(Exception):
    pass


def folder(base: Path | None = None) -> Path:
    return (base or Path(os.environ.get("HART_CACHE") or Path.home() / ".cache" / "hart")) / "handoff"


def paths(to: str, base: Path | None = None) -> tuple[Path, Path]:
    key = session_inbox.slug(to)
    return folder(base) / f"{key}.json", folder(base) / f"{key}.read"


def send(to: str, sender: str, text: str, base: Path | None = None, now: float | None = None) -> Path:
    if session_inbox.slug(to) == session_inbox.slug(sender):
        raise HandoffError("a session does not hand off to itself; name the successor")
    text = text.strip()
    if not text:
        raise HandoffError("the hand-off text is empty")
    if len(text) > MAX_CHARS:
        raise HandoffError(f"the hand-off text is {len(text)} characters; at most {MAX_CHARS}")
    record, mark = paths(to, base)
    record.parent.mkdir(parents=True, exist_ok=True)
    mark.unlink(missing_ok=True)
    record.write_text(json.dumps({"from": sender, "to": to, "sent": now or time.time(), "text": text}), encoding="utf-8")
    return record


def load(to: str, base: Path | None = None) -> dict[str, object] | None:
    try:
        data = json.loads(paths(to, base)[0].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("text"), str) else None


def is_read(to: str, base: Path | None = None) -> bool:
    return paths(to, base)[1].exists()


def take(to: str, base: Path | None = None, now: float | None = None) -> str:
    """The unread hand-off text for `to`, marked read; an empty string when none waits."""
    data = load(to, base)
    if data is None or is_read(to, base):
        return ""
    paths(to, base)[1].write_text(str(now or time.time()), encoding="utf-8")
    return f"HAND-OFF from {data.get('from', '?')}: read it, then reply to {data.get('from', 'the sender')} that you have it.\n{data['text']}"


def status(to: str, base: Path | None = None, live: dict[str, int] | None = None) -> str:
    data = load(to, base)
    if data is None:
        return f"{to}: no hand-off"
    state = "read" if is_read(to, base) else "waiting"
    where = "" if live is None else (", session live" if to in live else ", session not live")
    return f"{to}: from {data.get('from')}, {state}{where}"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("send", help="file a hand-off for the successor")
    one.add_argument("--to", required=True)
    one.add_argument("--from", dest="sender", required=True)
    one.add_argument("--file", required=True)
    two = sub.add_parser("status", help="waiting or read, and whether the session is live")
    two.add_argument("--to", required=True)
    sub.add_parser("how", help="the steps")
    sub.add_parser("take", help="print this session's unread hand-off (by its registry name) and mark it read")
    args = parser.parse_args(argv)
    if args.cmd == "how":
        print(HOW)
        return 0
    if args.cmd == "take":
        try:
            text = take(session_registry.own_name())
        except session_registry.RegistryError:
            return 0
        if text:
            print(text)
        return 0
    if args.cmd == "status":
        try:
            live = session_registry.running_sessions()
        except session_registry.RegistryError:
            live = None
        print(status(args.to, live=live))
        return 0
    try:
        send(args.to, args.sender, Path(args.file).read_text(encoding="utf-8"))
    except (HandoffError, OSError) as err:
        print(f"handoff-send: {err}", file=sys.stderr)
        return 1
    print(f"hand-off for {args.to} filed; SendMessage to it with notify_when_idle, then `make handoff-status TO={args.to}`")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
