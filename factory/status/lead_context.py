from __future__ import annotations

from typing import Any


def note_context(p: Any, ev: dict[str, Any]) -> None:
    pct = ev.get("context")  # why: lead_context_at starts at the takeover, so an earlier lead's reading does not count
    if ev["kind"] == "note" and type(pct) is int and 0 <= pct <= 100 and ev["at"] >= p.lead_context_at:
        p.lead_context, p.lead_context_at = pct, ev["at"]
