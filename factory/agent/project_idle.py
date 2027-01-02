#!/usr/bin/env hart-python
"""make orient's close-project warning by a project page's Status line (archive/history/wiki/projects/housekeeping-rest.md)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Literal

import orient_pages

Kind = Literal["active", "open", "watching"]
HELD = ("done", "paused", "parked", "proposed")  # why: done.md lists parked as an owner hold
CLOSE_IDLE = timedelta(hours=6)  # why: a page whose lanes all merged this long ago is a project left open
DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def status_text(text: str) -> str:
    for _, line in orient_pages.readable_lines(text):
        m = orient_pages.STATUS.match(line)
        if m:
            return m.group(1).strip()
    return ""


def kind(text: str) -> Kind | None:
    status = status_text(text)
    first = status.split()[0].lower().rstrip(":;,.") if status else ""
    if not first or first in HELD:
        return None
    return first if first in ("active", "watching") else "open"  # type: ignore[return-value]


def watch_until(text: str) -> date | None:
    days = []
    for s in DATE.findall(status_text(text)):
        try:
            days.append(date.fromisoformat(s))
        except ValueError:
            continue
    return max(days, default=None)


def open_pages(slugs: Iterable[str], read: Callable[[str], str]) -> dict[str, str]:
    out = {}
    for slug in slugs:
        try:
            text = read(slug)
        except (OSError, UnicodeDecodeError):
            continue
        if kind(text) is not None:
            out[slug] = text
    return out


def close_lines(slug: str, text: str, merged: int, last: datetime, now: datetime) -> list[str]:
    fix = f"make close-project PROJECT={slug}"
    k = kind(text)
    if k in ("active", "open") and merged and now - last >= CLOSE_IDLE:
        hours = CLOSE_IDLE // timedelta(hours=1)
        return [f"  warning: {slug}'s {merged} lane(s) all merged, no PR open and no lane event for {hours} h; {fix}"]
    until = watch_until(text) if k == "watching" else None
    if until is not None and now.date() > until:
        return [f"  warning: {slug} is watching until {until}, which has passed; {fix}"]
    return []
