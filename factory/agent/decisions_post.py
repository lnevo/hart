#!/usr/bin/env hart-python
"""Lane T11a of wiki/projects/headquarters.md: chat picks go to the GM page's answer history (D1219-e550 A)."""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import time
import urllib.error
import urllib.request
from datetime import timedelta

import decisions_feed
import events
from decisions import Answer, DecisionError, as_answer
from decisions_side import ANSWER_DAYS, append_once, read_jsonl, side_file

POST_TIMEOUT_S = 8


def post_url() -> str | None:
    url = os.environ.get("HART_DECISIONS_POST_URL")
    if url:
        return url
    # why: a scratch answers file (tests, HART_DECISIONS_FILE) never reaches the live site
    return None if os.environ.get("HART_DECISIONS_FILE") else decisions_feed.FEED_URL


def post_signature(secret: str, t: int, body: bytes) -> str:
    # why: the same text www/admin-feed/decisions.php checks: the word, the time as sent and the body as sent
    return hmac.new(secret.encode(), b"post\n" + str(t).encode() + b"\n" + body, hashlib.sha256).hexdigest()


def send(rec: Answer, url: str, now: float | None = None) -> None:
    sent = {"id": rec["id"], "pick": rec["pick"], "option": rec["option"], "question": rec["question"],
            "note": rec["note"], "answered": rec["at"]}  # fmt: skip
    body = json.dumps(sent, ensure_ascii=False).encode()
    t = int(now if now is not None else time.time())
    req = urllib.request.Request(  # noqa: S310
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Hart-Time": str(t),
            "X-Hart-Sig": post_signature(decisions_feed.read_secret(), t, body),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=POST_TIMEOUT_S) as resp:  # noqa: S310  # nosec B310
            reply = json.loads(resp.read(100_000))
    except urllib.error.HTTPError as err:
        raise DecisionError(f"the site answered {err.code}") from err
    except (OSError, ValueError, http.client.HTTPException) as err:
        raise DecisionError(f"the site was not reached ({type(err).__name__})") from err
    if not (isinstance(reply, dict) and reply.get("ok")):
        raise DecisionError("the site did not take it")


def post_chat(rec: Answer) -> str:
    url = post_url()
    if url is None:
        return "Not posted to the GM page's history: a scratch answers file (HART_DECISIONS_FILE) is in use."
    try:
        send(rec, url)
    except DecisionError as err:
        append_once(
            side_file("unposted.jsonl"), dict(rec), lambda old: (old.get("id"), old.get("at")) == (rec["id"], rec["at"])
        )
        return f"Not posted to the GM page's history yet ({err}); the portal build tries again."
    return "Posted to the GM page's answer history."


def post_pending() -> list[str]:
    # why: the portal build calls this; an answer the site missed goes up while the history still shows it
    url = post_url()
    if url is None:
        return []
    since = (events.now() - timedelta(days=ANSWER_DAYS)).isoformat()
    done = {(r.get("id"), r.get("at")) for r in read_jsonl(side_file("posted.jsonl"))}
    sent = []
    for rec in read_jsonl(side_file("unposted.jsonl")):
        key = (rec.get("id"), rec.get("at"))
        if key in done or str(rec.get("at", "")) < since:
            continue
        send(as_answer(rec), url)
        append_once(
            side_file("posted.jsonl"),
            {"id": key[0], "at": key[1]},
            lambda old, k=key: (old.get("id"), old.get("at")) == k,
        )
        done.add(key)
        sent.append(str(key[0]))
    return sent
