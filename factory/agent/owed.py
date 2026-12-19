#!/usr/bin/env hart-python
"""Owed after-merge steps and the owner decisions inbox, for the SessionStart bulletin (factory-features L10, L3).

After-merge list: one JSON line per step in ~/.cache/hart/after-merge.jsonl ($HART_AFTER_MERGE overrides):
  {"id": "<pr>-<n>", "at": ISO time, "pr": N, "text": "..."}   a step owed
  {"done": "<id>", "at": ISO time}                              the step was done
`scan` reads merged PR bodies for an "After merge:" line (or a list under it) and adds each step once.
Nothing here changes how make land works; it only reads what land merged.

Shell:  owed.py add PR TEXT | done ID | list | scan [--limit N]   (list also prints the owner inbox)"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

HEAD = "Owed after merge (owed.py done ID when finished):"
INBOX_HEAD = "Waiting on the owner ({n}; recommended option first):"
CAP = 12  # why: the start-up text is read in a ~2 KB preview
TEXT_MAX = 110
AFTER_MERGE = re.compile(r"^\s*(?:[-*]\s*)?\**after[- ]merge\**\s*:\s*(.*)$", re.IGNORECASE)
ITEM = re.compile(r"^\s*(?:[-*]|\d+\.)\s+(.+)$")


def store() -> Path:
    return Path(os.environ.get("HART_AFTER_MERGE") or Path.home() / ".cache" / "hart" / "after-merge.jsonl")


def read(path: Path | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        for line in (path or store()).read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    except OSError:
        pass
    return out


def append(rec: dict[str, Any], path: Path | None = None) -> None:
    target = path or store()
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


def steps_from_body(body: str) -> list[str]:
    """The steps a PR body lists after 'After merge:' (same line, or the bullets under it)."""
    found: list[str] = []
    lines = body.splitlines()
    for i, line in enumerate(lines):
        m = AFTER_MERGE.match(line)
        if not m:
            continue
        if m.group(1).strip():
            found.append(m.group(1).strip())
            continue
        for nxt in lines[i + 1 :]:
            item = ITEM.match(nxt)
            if not item:
                break
            found.append(item.group(1).strip())
    return found


def add(pr: int, text: str, now: datetime, path: Path | None = None) -> str | None:
    """Record one owed step; None when the same step of that PR is already recorded."""
    recs = read(path)
    mine = [r for r in recs if r.get("pr") == pr and "text" in r]
    if any(r["text"] == text for r in mine):
        return None
    sid = f"{pr}-{len(mine) + 1}"
    append({"id": sid, "at": now.isoformat(), "pr": pr, "text": text}, path)
    return sid


def done(sid: str, now: datetime, path: Path | None = None) -> bool:
    if sid not in {r.get("id") for r in read(path)}:
        return False
    append({"done": sid, "at": now.isoformat()}, path)
    return True


def open_steps(path: Path | None = None) -> list[dict[str, Any]]:
    recs = read(path)
    closed = {r["done"] for r in recs if "done" in r}
    return [r for r in recs if "text" in r and r.get("id") not in closed]


def age(at: str, now: datetime) -> str:
    try:
        secs = (now - datetime.fromisoformat(at)).total_seconds()
    except (ValueError, TypeError):
        return "?"
    if secs < 3600:
        return f"{max(int(secs // 60), 0)}m"
    if secs < 86400:
        return f"{int(secs // 3600)}h"
    return f"{int(secs // 86400)}d"


def clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= TEXT_MAX else text[: TEXT_MAX - 3].rstrip() + "..."


def owed_lines(now: datetime, path: Path | None = None) -> list[str]:
    steps = open_steps(path)
    if not steps:
        return []
    out = [HEAD]
    out += [f"  {s['id']} (PR #{s.get('pr')}, {age(str(s.get('at')), now)}): {clip(str(s['text']))}" for s in steps[:CAP]]
    if len(steps) > CAP:
        out.append(f"  ... {len(steps) - CAP} more; owed.py list")
    return out


def inbox_lines(items: list[dict[str, Any]], tickets: list[dict[str, Any]], now: datetime) -> list[str]:
    """Owner-only items: open questions (options[0] is the recommended one) and owner tickets, oldest first."""
    rows: list[tuple[str, str]] = []
    for q in items:
        opts = q.get("options") or []
        rec = f" -> recommend: {clip(str(opts[0]))}" if opts else ""
        where = " ".join(x for x in (q.get("project"), q.get("lane")) if x)
        rows.append((str(q.get("at", "")), f"{q.get('id')} ({age(str(q.get('at')), now)}, {where or 'no project'}): "
                                          f"{clip(str(q.get('text', '')))}{rec}"))
    for t in tickets:
        at = str(t.get("sent") or t.get("at") or "")
        rows.append((at, f"ticket {t.get('id')} ({age(at, now)}): {clip(str(t.get('text', '')))}"))
    rows.sort(key=lambda r: r[0])
    if not rows:
        return []
    return [INBOX_HEAD.format(n=len(rows)), *[f"  {text}" for _, text in rows[:CAP]]]


def owner_items(now: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Open questions and tickets from the decisions module; ([], []) when it cannot be read."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import decisions  # noqa: PLC0415

        return (
            [dict(q) for q in decisions.recent_questions(now)],
            [t for t in decisions.read_jsonl(decisions.side_file("tickets.jsonl"))],
        )
    except Exception:  # why: the bulletin must never break start-up
        return [], []


def bulletin_lines(now: datetime | None = None) -> list[str]:
    when = now or datetime.now().astimezone()
    try:
        questions, tickets = owner_items(when)
        return owed_lines(when) + inbox_lines(questions, tickets, when)
    except Exception:  # why: same
        return []


def scan(limit: int, now: datetime) -> list[str]:
    # TODO(L10): gh event listen / Monitor on the land logs would add steps at merge time instead of on scan
    proc = subprocess.run(
        ["gh", "pr", "list", "--state", "merged", "--limit", str(limit), "--json", "number,body"],
        capture_output=True, text=True, timeout=60, check=True,
    )
    added = []
    for pr in json.loads(proc.stdout):
        for text in steps_from_body(pr.get("body") or ""):
            sid = add(int(pr["number"]), text, now)
            if sid:
                added.append(sid)
    return added


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("pr", type=int)
    a.add_argument("text")
    sub.add_parser("done").add_argument("id")
    sub.add_parser("list")
    sub.add_parser("scan").add_argument("--limit", type=int, default=20)
    args = ap.parse_args(argv)
    now = datetime.now().astimezone().replace(microsecond=0)
    if args.cmd == "add":
        print(add(args.pr, args.text, now) or "already recorded")
    elif args.cmd == "done":
        if not done(args.id, now):
            print(f"owed: no step {args.id}", file=sys.stderr)
            return 1
    elif args.cmd == "scan":
        print(f"added {len(scan(args.limit, now))} step(s)")
    else:
        print("\n".join(bulletin_lines(now)) or "nothing owed, nothing waiting on the owner")
    return 0


if __name__ == "__main__":
    sys.exit(main())
