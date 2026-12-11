"""A project's lead context reading (F19b): the newest `make note CONTEXT=NN` from its current lead.

Split from work.py to keep that file under its size limit.
"""

from __future__ import annotations

from typing import Any


def note_context(p: Any, ev: dict[str, Any]) -> None:
    """Set p.lead_context from one event: a note with a 0-100 int `context`, or None after a takeover."""
    pct = ev.get("context")  # why: a takeover clears the reading; it belongs to the Lead who posted it
    ok = ev["kind"] == "note" and type(pct) is int and 0 <= pct <= 100
    if (ok or ev["kind"] == "coordinator") and ev["at"] >= p.lead_context_at:
        p.lead_context, p.lead_context_at = (pct if ok else None), ev["at"]
