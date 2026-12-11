from __future__ import annotations

from typing import Any


def note_context(p: Any, ev: dict[str, Any]) -> None:
    pct = ev.get("context")  # why: a takeover clears the reading; it belongs to the Lead who posted it
    ok = ev["kind"] == "note" and type(pct) is int and 0 <= pct <= 100
    if (ok or ev["kind"] == "coordinator") and ev["at"] >= p.lead_context_at:
        p.lead_context, p.lead_context_at = (pct if ok else None), ev["at"]
