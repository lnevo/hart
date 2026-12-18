#!/usr/bin/env hart-python
from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import decisions
import gh_gate

LESSON = re.compile(r"^- (\d{4}-\d{2}-\d{2}), ([^:]+): (.+)$")
_SESSION = r"\bsessions?\b"
_MON = r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b\.?"
_WHEN = rf"(?:\d\d?:\d\d|\b\d\d?\s*[ap]\.?m\b|\b\d\d?[/.-]\d\d?\b|\b\d\d?[a-z]{{0,2}}\W*(?:of\s+)?{_MON}|{_MON}\W*\d)"
# why: paths, hosts and operating-session dates or times stay off the public portal, in either word order
PRIVATE = re.compile(rf"(/Users/|~/|\.local\b|\bssh\b|\.ssh|{_SESSION}.*{_WHEN}|{_WHEN}.*{_SESSION})", re.I | re.S)
LIMIT = 40
LESSON_CHARS = 320

TAG = re.compile(r"^\s*(Brief|Decision):\s*(\S.*?)\s*$")
TAG_KINDS = {"Brief": "brief", "Decision": "decision-note"}
TAG_CHARS = 200
TAG_DAYS = 7
TAG_LIMIT = 20
FETCH_EVERY = 10 * 60
FULL_EVERY = timedelta(hours=6)
OVERLAP = timedelta(minutes=10)  # why: GitHub's index can trail a comment by some minutes
REPO_SLUG = "lnevo/hart"
TAG_CACHE = Path.home() / ".cache" / "hart" / "status" / "news-tags.json"
JQ = ".[] | {body, html_url, created_at, user: .user.login, pr: (.pull_request != null)}"
Run = Callable[[list[str]], str]


def clean(*texts: str, check: Callable[[str], bool] | None = None) -> bool:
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
        if not m:
            continue
        date, project, body = m.groups()
        if not clean(project, body, check=check):  # why: the line's own date is not a session's
            continue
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


def when(stamp: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    return t.astimezone() if t.tzinfo else None


def records(text: str) -> list[dict[str, Any]]:
    dec, i = json.JSONDecoder(), 0
    out: list[dict[str, Any]] = []
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            return out
        obj, i = dec.raw_decode(text, i)
        if not isinstance(obj, dict):
            raise ValueError("gh api gave a value that is not an object")
        out.append(obj)


def tag_lines(rec: dict[str, Any]) -> list[dict[str, str]]:
    at = when(str(rec.get("created_at") or ""))
    if at is None:
        return []
    out = []
    for line in str(rec.get("body") or "").splitlines():
        m = TAG.match(line)
        if m:
            out.append(
                {
                    "kind": TAG_KINDS[m.group(1)],
                    "text": m.group(2),
                    "url": str(rec.get("html_url") or ""),
                    "author": str(rec.get("user") or ""),
                    "at": at.isoformat(timespec="seconds"),
                }
            )
    return out


def gh(args: list[str]) -> str:
    return gh_gate.run(["gh", *args], capture_output=True, text=True, check=True, timeout=90).stdout


def fetch(now: datetime, run: Run = gh, after: datetime | None = None) -> dict[str, Any]:
    # why: `after` reads only what GitHub changed since then (its `since=` parameter), not the whole window
    since = ((after or now - timedelta(days=TAG_DAYS))).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    query = f"since={since}&per_page=100"
    bodies = records(run(["api", "--paginate", f"repos/{REPO_SLUG}/issues?state=all&{query}", "--jq", JQ]))
    comments = records(run(["api", "--paginate", f"repos/{REPO_SLUG}/issues/comments?{query}", "--jq", JQ]))
    lines = [t for rec in bodies + comments for t in tag_lines(rec)]
    opened = [str(r["created_at"]) for r in bodies if r.get("pr") and r.get("created_at")]
    return {"fetched": now.isoformat(timespec="seconds"), "lines": lines, "opened": opened}


def load(cache: Path) -> dict[str, Any]:
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def merged_tags(old: dict[str, Any], new: dict[str, Any], now: datetime) -> dict[str, Any]:
    cut = now - timedelta(days=TAG_DAYS)
    seen, lines = set(), []
    for t in [*new["lines"], *old.get("lines", [])]:
        key = (t.get("url"), t.get("text"), t.get("at"), t.get("kind"))
        at = when(str(t.get("at") or ""))
        if key not in seen and at is not None and at >= cut:
            seen.add(key)
            lines.append(t)
    opened = sorted(
        {s for s in [*new["opened"], *old.get("opened", [])] if (w := when(str(s))) is not None and w >= cut}
    )
    return {"fetched": new["fetched"], "lines": lines, "opened": opened}


def fetch_tags(
    now: datetime, cache: Path = TAG_CACHE, run: Run = gh, every: int = FETCH_EVERY
) -> tuple[dict[str, Any], list[str]]:
    old = load(cache)
    last = when(str(old.get("fetched") or ""))
    if last is not None and (now - last).total_seconds() < every:
        return old, []
    full = when(str(old.get("full") or ""))
    # why: a tag line edited out of a comment stays in the kept lines until the next full read
    inc = last is not None and full is not None and now - full < FULL_EVERY
    try:
        new = fetch(now, run, (last - OVERLAP) if inc and last else None)
        if inc:
            new = merged_tags(old, new, now)
        new["full"] = str(old["full"]) if inc else now.isoformat(timespec="seconds")
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as e:
        kept = old.get("fetched") or "none"
        return old, [f"news tagged lines not fetched, kept the copy from {kept}: {str(e)[:200]}"]
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps(new), encoding="utf-8")
        os.replace(tmp, cache)
    except OSError as e:
        return new, [f"news tagged lines not cached: {e}"]
    return new, []


def from_tags(lines: Iterable[dict[str, Any]], now: datetime, check: Callable[[str], bool] | None) -> list[dict]:
    out = []
    for t in lines:
        at = when(str(t.get("at") or ""))
        text = str(t.get("text") or "")
        if at is None or now - at > timedelta(days=TAG_DAYS) or t.get("kind") not in TAG_KINDS.values():
            continue
        if not text or not clean(text, str(t.get("author") or ""), check=check):
            continue
        url = str(t.get("url") or "")
        out.append(
            {
                "kind": t["kind"],
                "agent_written": True,
                "date": at.date().isoformat(),
                "at": at.isoformat(timespec="seconds"),
                "author": str(t.get("author") or ""),
                "url": url if url.startswith(f"https://github.com/{REPO_SLUG}/") else "",
                "title": trim(text, TAG_CHARS),
            }
        )
    out.sort(key=lambda i: i["at"], reverse=True)
    return out[:TAG_LIMIT]


def count(stamps: Iterable[str], now: datetime) -> tuple[int, int]:
    ages = [now - t for t in map(when, stamps) if t is not None and t <= now]
    return sum(a <= timedelta(days=1) for a in ages), sum(a <= timedelta(days=TAG_DAYS) for a in ages)


def decision_stamps(now: datetime, path: Path | None = None, folder: Path | None = None) -> tuple[list, list]:
    since = now - timedelta(days=TAG_DAYS)
    found, _ = decisions.asks(decisions.events.read(since.date(), folder, kinds=("ask", "answer")))
    return [str(ev["at"]) for ev in found.values()], [r["at"] for r in decisions.recorded(path, since)]


def facts(
    work: dict[str, Any], opened: list[str] | None, asked: list[str], answered: list[str], now: datetime
) -> list[dict[str, Any]]:
    lanes = [ln for p in work.get("projects") or [] for ln in p.get("lanes") or []]
    blocked = [ln.get("updated", "") for ln in lanes if ln.get("status") == "blocked" or ln.get("blocker")]
    rows = [
        ("PRs merged", [str(m.get("at", "")) for m in work.get("merged") or []]),
        ("PRs opened", opened),
        ("Decisions asked", asked),
        ("Decisions answered", answered),
        ("Lanes started", [str(ln.get("started", "")) for ln in lanes]),
        ("Lanes blocked", [str(b) for b in blocked]),
    ]
    out = []
    for what, stamps in rows:
        day, week = count(stamps, now) if stamps is not None else (None, None)
        out.append({"what": what, "day": day, "week": week})
    return out


@dataclass
class Sources:
    tags: dict[str, Any] = field(default_factory=dict)
    work: dict[str, Any] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)
    answered: list[str] = field(default_factory=list)
    now: datetime | None = None


def build(
    lessons_text: str, path: Path | None = None, check: Callable[[str], bool] | None = None, src: Sources | None = None
) -> dict[str, Any]:
    src = src or Sources()
    now = src.now or decisions.events.now()
    items = from_decisions(path, check) + from_lessons(lessons_text, check)
    items.sort(key=lambda i: i["at"], reverse=True)
    # why: no GitHub copy yet means the count is unknown, not zero
    opened = src.tags.get("opened")
    return {
        "schema": 2,
        "built": now.isoformat(timespec="seconds"),
        "tags_fetched": str(src.tags.get("fetched") or ""),
        "tagged": from_tags(src.tags.get("lines") or [], now, check),
        "facts": facts(src.work, opened, src.asked, src.answered, now),
        "items": items[:LIMIT],
    }
