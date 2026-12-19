#!/usr/bin/env hart-python
"""Session hand-off record: see factory/pipeline/map/factory.toml (L9 of wiki/projects/factory-features.md)."""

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
MAX_AGE = (
    24 * 3600
)  # why: an unread hand-off older than this is dropped, so a stale one neither blocks a send nor starts a later session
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
    # why: a check for honest agents; names are caller-supplied, so a false FROM passes (accepted known gap)
    if session_inbox.slug(to) == session_inbox.slug(sender):
        raise HandoffError("a session does not hand off to itself; name the successor")
    text = text.strip()
    if not text:
        raise HandoffError("the hand-off text is empty")
    if len(text) > MAX_CHARS:
        raise HandoffError(f"the hand-off text is {len(text)} characters; at most {MAX_CHARS}")
    record, mark = paths(to, base)
    if load(to, base) is not None and not is_read(to, base) and not is_stale(to, base, now):
        raise HandoffError(
            f"a hand-off for {to} is waiting unread; wait for `make handoff-status TO={to}` to say read, or for it to expire after {MAX_AGE // 3600} hours"
        )
    record.parent.mkdir(parents=True, exist_ok=True)
    mark.unlink(missing_ok=True)
    body = json.dumps({"from": sender, "to": to, "sent": now or time.time(), "text": text})
    temp = record.with_suffix(f".tmp{os.getpid()}")
    temp.write_text(body, encoding="utf-8")
    os.replace(temp, record)
    return record


def load(to: str, base: Path | None = None) -> dict[str, object] | None:
    try:
        data = json.loads(paths(to, base)[0].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("text"), str) else None


def is_read(to: str, base: Path | None = None) -> bool:
    # why: the mark holds the record's "sent" value, so a mark left by an older hand-off does not count
    data = load(to, base)
    try:
        return data is not None and paths(to, base)[1].read_text(encoding="utf-8").strip() == str(data.get("sent"))
    except OSError:
        return False


def is_stale(to: str, base: Path | None = None, now: float | None = None) -> bool:
    data = load(to, base)
    sent = data.get("sent") if data else None
    return not isinstance(sent, (int, float)) or (now or time.time()) - sent > MAX_AGE


def take(to: str, base: Path | None = None, now: float | None = None) -> str:
    # why: an empty string means nothing waits, so the hook prints nothing
    data = load(to, base)
    if data is None or is_read(to, base) or is_stale(to, base, now):
        return ""
    paths(to, base)[1].write_text(str(data.get("sent")), encoding="utf-8")
    return f"HAND-OFF from {data.get('from', '?')}: read it, then reply to {data.get('from', 'the sender')} that you have it.\n{data['text']}"


def status(to: str, base: Path | None = None, live: dict[str, int] | None = None) -> str:
    data = load(to, base)
    if data is None:
        return f"{to}: no hand-off"
    state = "read" if is_read(to, base) else "expired unread" if is_stale(to, base) else "waiting"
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
    print(
        f"hand-off for {args.to} filed; SendMessage to it with notify_when_idle, then `make handoff-status TO={args.to}`"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
