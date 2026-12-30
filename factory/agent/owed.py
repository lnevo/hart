#!/usr/bin/env hart-python
"""The owner inbox for the SessionStart bulletin (archive/history/wiki/projects/factory-features.md, L3)."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

INBOX_HEAD = "Owner tickets waiting ({n}; close one with make ticket-done ID=<T-id>):"
CAP = 12  # why: the start-up text is read in a ~2 KB preview
TEXT_MAX = 110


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


def inbox_lines(tickets: list[dict[str, Any]], now: datetime) -> list[str]:
    rows: list[tuple[str, str]] = []
    for t in tickets:
        at = str(t.get("sent") or t.get("at") or "")
        rows.append((at, f"ticket {t.get('id')} ({age(at, now)}): {clip(str(t.get('text', '')))}"))
    rows.sort(key=lambda r: r[0])
    if not rows:
        return []
    out = [INBOX_HEAD.format(n=len(rows)), *[f"  {text}" for _, text in rows[:CAP]]]
    if len(rows) > CAP:
        out.append(f"  ... {len(rows) - CAP} more")
    return out


def owner_items(now: datetime) -> list[dict[str, Any]]:
    try:
        hartlib.root.use("factory/agent")
        import decisions_side  # noqa: PLC0415

        return decisions_side.open_tickets(now)
    except (
        ImportError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
    ):  # why: the bulletin must never break start-up
        return []


def info_lines(session: str, now: datetime) -> list[str]:
    try:
        hartlib.root.use("factory/agent")
        import decisions_ask  # noqa: PLC0415

        return decisions_ask.start_lines(session, now)
    except Exception as err:  # noqa: BLE001  # why: the bulletin must never break start-up, nor lose a request silently
        return [f"Owner info requests not read ({type(err).__name__}: {err}); run make orient"]


def bulletin_lines(session: str = "", now: datetime | None = None) -> list[str]:
    when = now or datetime.now().astimezone()
    try:
        tickets = inbox_lines(owner_items(when), when)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):  # why: same
        tickets = []
    return tickets + info_lines(session, when)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["list"])
    ap.parse_args(argv)
    print("\n".join(bulletin_lines()) or "nothing waiting on the owner")
    return 0


if __name__ == "__main__":
    sys.exit(main())
