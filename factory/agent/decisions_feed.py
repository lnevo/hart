#!/usr/bin/env hart-python

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import events
from decisions import (
    TICKET_ID,
    Answer,
    DecisionError,
    Pick,
    answer,
    asks,
)
from decisions_side import append_once, side_file

FEED_URL = "https://www.hartrailroad.com/admin-feed/decisions.php"
FEED_TIMEOUT_S = 8
LOOKBACK_DAYS = 30


def feed_secret_file() -> Path:
    return Path(
        os.environ.get("HART_DECISIONS_FEED_SECRET_FILE") or Path.home() / ".config" / "hart" / "decisions-feed.secret"
    )


def feed_seq_file() -> Path:
    return Path(
        os.environ.get("HART_DECISIONS_FEED_SEQ_FILE") or Path.home() / ".cache" / "hart" / "decisions-feed.seq"
    )


def feed_signature(secret: str, since: int, t: int) -> str:
    # why: the same text www/admin-feed/decisions.php signs: the word, the cursor and the time as sent
    return hmac.new(secret.encode(), f"feed\n{since}\n{t}".encode(), hashlib.sha256).hexdigest()


def read_secret() -> str:
    path = feed_secret_file()
    try:
        mode = path.stat().st_mode
        if mode & 0o077:
            raise DecisionError(f"{path.name} must be mode 600")
        secret = path.read_text(encoding="utf-8").strip()
    except OSError:
        raise DecisionError(f"no feed secret file {path.name}") from None
    if not secret:
        raise DecisionError(f"{path.name} is empty")
    return secret


def read_seq() -> int:
    try:
        return max(0, int(feed_seq_file().read_text(encoding="utf-8").strip()))
    except (OSError, ValueError):
        return 0


def write_seq(seq: int) -> None:
    path = feed_seq_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(f"{seq}\n", encoding="utf-8")
    tmp.replace(path)


def fetch_feed(since: int, secret: str, now: float | None = None) -> tuple[list[dict[str, Any]], int]:
    url = os.environ.get("HART_DECISIONS_FEED_URL") or FEED_URL
    t = int(now if now is not None else time.time())
    query = urllib.parse.urlencode({"since": since, "t": t, "sig": feed_signature(secret, since, t)})
    try:
        with urllib.request.urlopen(f"{url}?{query}", timeout=FEED_TIMEOUT_S) as resp:  # noqa: S310  # nosec B310
            body = json.loads(resp.read(1_000_000))
    except urllib.error.HTTPError as err:
        raise DecisionError(f"the feed answered {err.code}") from err
    except (OSError, ValueError, http.client.HTTPException) as err:
        # why: the message never carries the URL query, which holds the signature
        raise DecisionError(f"the feed was not read ({type(err).__name__})") from err
    lines = body.get("lines") if isinstance(body, dict) else None
    if not isinstance(lines, list):
        raise DecisionError("the feed reply has no lines")
    top = body.get("max_seq")
    return [ln for ln in lines if isinstance(ln, dict) and isinstance(ln.get("seq"), int)], top if isinstance(
        top, int
    ) else 0


def record_ticket(ln: dict[str, Any], now: datetime) -> bool:
    tid, text = str(ln.get("id") or ""), " ".join(str(ln.get("text") or "").split())
    if not TICKET_ID.fullmatch(tid) or not text:
        raise DecisionError(f"ticket {tid!r} has no id or text")
    rec = {
        "id": tid,
        "at": now.isoformat(),
        "sent": str(ln.get("at") or ""),
        "user": str(ln.get("user") or ""),
        "text": text,
    }
    return append_once(side_file("tickets.jsonl"), rec, lambda old: old.get("id") == tid)


def record_comment(ln: dict[str, Any], now: datetime, folder: Path | None) -> bool:
    did, note = str(ln.get("id") or ""), " ".join(str(ln.get("note") or "").split())
    found, _answered = asks(events.read((now - timedelta(days=LOOKBACK_DAYS)).date(), folder))
    ev = found.get(did)
    if ev is None or not note:
        raise DecisionError(f"no decision {did} to comment on, or no note")
    rec = {"at": now.isoformat(), "id": did, "project": str(ev.get("project", "")), "lane": str(ev.get("lane", "")),
           "session": str(ev.get("session", "")), "branch": str(ev.get("branch", "")), "note": note}  # fmt: skip
    return append_once(side_file("comments.jsonl"), rec, lambda old: old.get("id") == did and old.get("note") == note)


def line_key(ln: dict[str, Any]) -> tuple[str, str]:
    # why: the latest line per type and id wins; an info request and an answer on one decision are both kept
    return str(ln.get("type") or "answer"), str(ln.get("id"))


def pull(
    *,
    now: datetime | None = None,
    folder: Path | None = None,
    path: Path | None = None,
    tickets: list[str] | None = None,
) -> list[Answer]:
    # why: the latest feed line per id wins, as an edit on the GM page is a later line; tickets, if given, gets the id of each new ticket
    since = read_seq()
    when = now or events.now()
    fetched, top = fetch_feed(since, read_secret())
    if top < since:
        # why: the server's file was emptied or recreated, so its seq restarted; start over, since recorded lines are skipped
        write_seq(0)
        raise DecisionError(f"the feed's last seq {top} is below the cursor {since}; cursor reset to 0")
    lines = sorted((ln for ln in fetched if ln["seq"] > since), key=lambda ln: ln["seq"])
    latest = {line_key(ln): ln for ln in lines}
    done: list[Answer] = []
    for ln in lines:
        # why: a chat line is this Mac's own make answer, posted for the GM page's history; it is recorded already
        if latest.get(line_key(ln)) is ln and ln.get("where") != "chat":
            try:
                if ln.get("type") == "info":
                    import decisions_ask  # why: it imports decisions, as this module does; loaded when an info line comes

                    decisions_ask.record_info(ln, when, folder)
                elif ln.get("type") == "ticket":
                    if record_ticket(ln, when) and tickets is not None:
                        tickets.append(str(ln["id"]))
                elif not str(ln.get("pick") or "").strip():
                    record_comment(ln, when, folder)  # why: a note with no pick leaves the decision open
                else:
                    done.append(
                        answer(Pick(str(ln.get("id") or ""), str(ln.get("pick") or ""), str(ln.get("note") or "")),
                               folder=folder, path=path, now=now)
                    )  # fmt: skip
            except DecisionError as err:
                # why: an id answered already or gone is not retried; the line is passed and the cursor moves on
                print(f"decisions pull: seq {ln['seq']} skipped: {err}", file=sys.stderr)
                if ln.get("type") in (None, "answer") and str(ln.get("pick") or "").strip():
                    # why: the page tells the owner a pick that came too late was not applied
                    append_once(side_file("refused.jsonl"), {"id": ln.get("id"), "at": when.isoformat(), "seq": ln["seq"]},
                                lambda old: old.get("seq") == ln["seq"])  # fmt: skip
        write_seq(ln["seq"])
    return done


def pull_quietly() -> None:
    # why: the portal cron calls this; a failure is one log line and never stops the build
    try:
        tickets: list[str] = []
        done = pull(tickets=tickets)
        if done:
            print(f"decisions pull: recorded {', '.join(r['id'] for r in done)}", file=sys.stderr)
        if tickets:
            print(f"decisions pull: recorded ticket {', '.join(tickets)}", file=sys.stderr)
    except (DecisionError, OSError, ValueError) as err:
        print(f"decisions pull: {err}", file=sys.stderr)
    try:
        import decisions_post  # why: it imports this module

        posted = decisions_post.post_pending()
        if posted:
            print(f"decisions post: chat answer {', '.join(posted)} posted", file=sys.stderr)
    except (DecisionError, OSError, ValueError) as err:
        print(f"decisions post: {err}", file=sys.stderr)
