from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Literal, TypedDict

MM_S_TO_MPH_HO = 3.6 * 87 / 1609.34

Num = int | float
Status = Literal[
    "waiting", "starting", "warming", "settling", "measuring", "computing", "done", "stopped", "error", "aborted"
]
Level = Literal["debug", "info", "warn", "error"]


class Block(TypedDict):
    """One block of a route, in route order; mm is None when no length is known."""

    sensor: str
    name: str
    mm: Num | None


class BlockView(Block):
    """A route block with the current step's crossing speed, for the focused run's panel."""

    mm_s: Num | None
    current: bool


class Event(TypedDict):
    t: float
    text: str
    level: Level


class BlockRow(TypedDict):
    """A BLOCK line: one block crossed during a distance-mode step."""

    step: Num | None
    block: str
    mm: Num | None
    dt: Num | None
    mm_s: Num | None
    t: float


class ReadRow(TypedDict):
    """A READ line of the older time-window mode."""

    i: Num | None
    mm_s: Num | None
    dt: Num | None
    mm: Num | None
    blocks: Num | None
    t: float


class StepResult(TypedDict):
    """A STEPDONE line: the step's reading and whether it is used."""

    mm_s: Num | None
    n: Num | None
    mm: Num | None
    s: Num | None
    relsd: Num | None
    valid: bool
    reason: str | None
    blocks: list[BlockRow] | list[ReadRow]


PassInfo = TypedDict("PassInfo", {"step": int, "from": str, "to": str, "t": float, "reason": str | None})


def mph_ho(mm_s):
    """HO scale mph for a speed in mm/s."""
    return None if mm_s is None else mm_s * MM_S_TO_MPH_HO


def kv(tokens):
    """key=value tokens to a dict; underscores in values stand for spaces."""
    out = {}
    for t in tokens:
        if "=" in t:
            k, v = t.split("=", 1)
            out[k] = v.replace("_", " ")
    return out


def num(v, default=None):
    try:
        f = float(v)
        if not math.isfinite(f):
            return default
        return int(f) if f == int(f) else f
    except (TypeError, ValueError, OverflowError):
        return default


def parse_line(line):
    """(epoch, kind, rest-string) or None for a line that does not start with a time.

    kind is the first word of the message (RUN, STEP, SENS, ...); a message starting with
    "NO GUARD" has kind "NO_GUARD"."""
    line = line.strip()
    if not line:
        return None
    head, _, msg = line.partition(" ")
    try:
        t = float(head)
    except ValueError:
        return None
    msg = msg.strip()
    if msg.startswith("NO GUARD"):
        return t, "NO_GUARD", msg[len("NO GUARD") :].strip()
    kind, _, rest = msg.partition(" ")
    return t, kind, rest.strip()


def kind_of_log(name):
    base = Path(name).name
    for k in ("steprun", "stoptest", "pass", "preflight"):
        if base.startswith(k + "_"):
            return k
    return "other"


def norm(name):
    return re.sub(r"\s+", " ", name.replace("_", " ")).strip().lower()
