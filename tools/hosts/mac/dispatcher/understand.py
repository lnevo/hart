from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Literal

from route_table import Direction

Kind = Literal["call-in", "request", "read-back", "repeat", "unclear"]

SPOKEN = {
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "seven": "7",
    "nine": "9",
    "zero": "0",
    "oh": "0",
}
REPEAT = re.compile(r"\b(say again|repeat|cut off|cut out|didn't (get|copy)|broken)\b")
READ_BACK = re.compile(r"\b(roger|copy|copied|understood|read back|proceeding|wilco|clear to)\b")


@dataclass(frozen=True)
class Call:
    kind: Kind
    crew: str | None
    place: str | None
    destination: str | None
    direction: Direction | None
    text: str


def _words(text: str) -> list[str]:
    low = re.sub(
        r"\b(?:(east|west) main|main (east|west)) extension\b",
        lambda m: f"{m.group(1) or m.group(2)} ext",
        text.lower(),
    )
    raw = re.findall(r"[a-z0-9-]+", low.replace("extension", "ext"))
    return [SPOKEN.get(w, w) for w in raw]


def crew_of(text: str, crews: list[str]) -> str | None:
    words = _words(text)
    joined = [a + b for a, b in zip(words, words[1:])] + words
    codes = [c.replace("-", "").upper() for c in crews]
    tokens = [
        t.replace("-", "")
        for t in joined
        if re.search(r"\d", t) or any(c in t.upper() for c in codes) or (t in words and 3 <= len(t) <= 4)
    ]
    best, score = None, 0.0
    for t in tokens:
        for c in crews:
            r = difflib.SequenceMatcher(None, t.upper(), c.replace("-", "").upper()).ratio()
            if c.upper() in t.upper():
                r = max(r, 0.9)
            if r > score:
                best, score = c, r
    return best if score >= 0.6 else None


def direction_of(text: str) -> Direction | None:
    low = text.lower()
    found = re.findall(
        r"\b(east|west)(?:bound|ward)\b|\b(?:heading|headed|head|going|go|moving|move|proceed|proceeding)\s+(east|west)\b",
        low,
    )
    last = [a or b for a, b in found]
    return "east" if last and last[-1] == "east" else "west" if last else None


def places_in(text: str, places: list[str]) -> list[str]:
    words = _words(text)
    hits: list[tuple[int, str]] = []
    for name in places:
        key = _words(name.removeprefix("Track "))
        n = len(key)
        spans = [words[i : i + n] for i in range(len(words) - n + 1)]
        exact = [i for i, w in enumerate(spans) if w == key or (n == 2 and w == key[::-1])]
        near = [
            i for i, w in enumerate(spans) if difflib.SequenceMatcher(None, " ".join(w), " ".join(key)).ratio() >= 0.92
        ]
        if exact or near:
            hits.append(((exact or near)[0], name))
    hits.sort()
    out: list[str] = []
    for _, name in hits:
        if name not in out:
            out.append(name)
    return out


def understand(text: str, crews: list[str], places: list[str]) -> Call:
    low = text.lower()
    crew = crew_of(text, crews)
    tos = list(re.finditer(r"\b(to|onto|into|for|toward|towards)\b", low))
    dest = places_in(low[tos[-1].end() :], places) if tos else []
    destination = dest[0] if dest else None
    at = re.search(r"\b(at|on|in)\b(.*)$", low)
    here = places_in(at.group(2), places) if at else []
    place = next((p for p in here if p != destination), None)
    direction = direction_of(text)
    if REPEAT.search(low):
        kind: Kind = "repeat"
    elif READ_BACK.search(low):
        kind = "read-back"
    elif place or destination or direction:
        kind = "request"
    elif crew and re.search(r"\bdispatch|\bcalling\b|\bthis is\b", low):
        kind = "call-in"
    else:
        kind = "unclear"
    return Call(kind, crew, place, destination, direction, text)
