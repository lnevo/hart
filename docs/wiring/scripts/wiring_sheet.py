"""The cells of the LCOS inventory sheets as the wiring viewer reads them: header tables, notes without their rename
history, sort keys, and what a DNOU8 or DNIN8 pin drives or reads."""

from __future__ import annotations

import re
from collections import Counter

HEAD_RE = re.compile(r"^Head (?P<head>.+?) (?P<color>[RYG])$")
NOT_WIRED = ("spare", "reserved", "cal")  # output kinds that are not a device


def table(rows: list[list[str]], header_idx: int = 0) -> list[dict]:
    """Rows under header_idx as dicts keyed by header; rows with no values dropped."""
    header = rows[header_idx]
    cols = [(i, h) for i, h in enumerate(header) if h]
    out = [{h: (r[i] if i < len(r) else "") for i, h in cols} for r in rows[header_idx + 1 :]]
    return [d for d in out if any(d.values())]


def strip_history(note: str) -> str:
    """Drop rename history ("was S3-6 G", "renamed for linear6"): the inventory's old IDs disagree with each other."""
    note = re.sub(r"\s*\([^)]*\bwas\b[^)]*\)", "", note)
    keep = [
        p
        for p in re.split(r"\s*[;|]\s*", note)
        if p and not re.match(r"(?i)was\b", p) and "renamed for" not in p.lower()
    ]
    return "; ".join(keep).strip()


def split_list(s: str) -> list[str]:
    return [x.strip() for x in s.split(",") if x.strip()]


def node_sort(n: str) -> tuple[int, int]:
    """M nodes, then C, then D, each by number."""
    return {"M": 0, "C": 1, "D": 2}[n[0]], int(n[1:])


def board_sort(b: str) -> tuple[str, int]:
    m = re.match(r"([A-Z]+)(\d+)", b)
    return m.group(1), int(m.group(2))


def pick_location(locs: list[str]) -> str:
    """A board's place: the most common specific location among its used pins."""
    locs = [loc for loc in locs if loc]
    specific = [loc for loc in locs if "(" in loc]
    return Counter(specific or locs).most_common(1)[0][0] if locs else ""


def out_kind(device: str, dtype: str) -> tuple[str, str, str]:
    """What a DNOU8 pin drives: (kind, lamp colour, head)."""
    m, t = HEAD_RE.match(device), dtype.lower()
    if m:
        return "lamp", m.group("color"), m.group("head")
    for word, kind in (("turnout", "motor"), ("cal", "cal"), ("relay", "relay"), ("reserved", "reserved")):
        if word in t:
            return kind, "", ""
    return ("reserved" if device.lower() == "reserved" else "other" if device else "spare"), "", ""


def in_kind(device: str, dtype: str) -> str:
    t = dtype.lower()
    return "feedback" if "feedback" in t else "button" if "button" in t else "other" if device else "spare"
