#!/usr/bin/env hart-python
"""The portal news feed: decisions and lessons from recorded data (owner D1214-6f9f)."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import decisions

LESSON = re.compile(r"^- (\d{4}-\d{2}-\d{2}), ([^:]+): (.+)$")
# why: paths, hosts and operating-session dates stay off the public portal
PRIVATE = re.compile(
    r"(/Users/|~/|\.local\b|\bssh\b|\.ssh|\bsessions?\b.*\d{1,2}:\d{2}|\bsessions?\b.*20\d\d-\d\d-\d\d)", re.I
)
LIMIT = 40
LESSON_CHARS = 320


def clean(*texts: str, check: Callable[[str], bool] | None = None) -> bool:
    """True when no text needs hiding."""
    return not any(PRIVATE.search(t) or decisions.public_problem(t, check) for t in texts if t)


def trim(text: str, n: int = LESSON_CHARS) -> str:
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(",;:") + " ..."


def from_decisions(path: Path | None, check: Callable[[str], bool] | None) -> list[dict[str, str]]:
    out = []
    for r in decisions.recorded(path):
        if not clean(r["question"], r["option"], r["note"], r["project"], check=check):
            continue
        out.append(
            {
                "kind": "decision",
                "date": r["at"][:10],
                "at": r["at"],
                "project": r["project"],
                "title": trim(r["question"]),
                "decided": trim(r["option"]),
                "why": trim(r["note"]),
            }
        )
    return out


def from_lessons(text: str, check: Callable[[str], bool] | None) -> list[dict[str, str]]:
    log = text.split("\n## Log", 1)[-1].split("\n## ", 1)[0]
    out = []
    for line in log.splitlines():
        m = LESSON.match(line)
        if not m or not clean(line, check=check):
            continue
        date, project, body = m.groups()
        out.append(
            {
                "kind": "lesson",
                "date": date,
                "at": date,
                "project": project,
                "title": trim(body),
                "decided": "",
                "why": "",
            }
        )
    return out


def build(lessons_text: str, path: Path | None = None, check: Callable[[str], bool] | None = None) -> dict[str, Any]:
    """{schema, items}, newest first."""
    items = from_decisions(path, check) + from_lessons(lessons_text, check)
    items.sort(key=lambda i: i["at"], reverse=True)
    return {"schema": 1, "items": items[:LIMIT]}
