"""Desk radio bridge decisions, free of audio and network code (wiki/projects/remote-dispatch.md)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Literal

RATE = 48000
FRAME_MS = 20
FRAME_SAMPLES = RATE * FRAME_MS // 1000

SILENCE_DBFS = -120.0


def dbfs(samples: list[int] | tuple[int, ...]) -> float:
    if not samples:
        return SILENCE_DBFS
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    if rms < 1:
        return SILENCE_DBFS
    return 20 * math.log10(rms / 32768)


@dataclass
class VoiceGate:
    open_dbfs: float = -40.0
    close_dbfs: float = -48.0
    hang_ms: int = 500
    is_open: bool = False
    _quiet_ms: int = 0

    def feed(self, level_dbfs: float, frame_ms: int = FRAME_MS) -> bool:
        if level_dbfs >= self.open_dbfs:
            self.is_open = True
            self._quiet_ms = 0
        elif self.is_open:
            if level_dbfs < self.close_dbfs:
                self._quiet_ms += frame_ms
            else:
                self._quiet_ms = 0
            if self._quiet_ms >= self.hang_ms:
                self.is_open = False
                self._quiet_ms = 0
        return self.is_open

    def reset(self) -> None:
        self.is_open = False
        self._quiet_ms = 0


Refusal = Literal["muted", "busy", "timed out"]


@dataclass(frozen=True)
class Event:
    kind: Literal["tx start", "tx end", "tx cut", "refused"]
    talker: str
    at: float
    detail: str = ""


@dataclass
class Transmitter:
    max_tx_s: float = 60.0
    release_s: float = 0.6
    muted: bool = False
    flush: bool = False
    talker: str | None = None
    started: float = 0.0
    last_heard: float = 0.0
    _cut: set[str] = field(default_factory=set)
    _last_refusal: tuple[str, str] | None = None
    events: list[Event] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return self.talker is not None

    def offer(self, user: str, now: float) -> bool:
        if self.muted:
            self._refuse(user, now, "muted")
            return False
        if user in self._cut:
            self.last_heard = now if self.talker == user else self.last_heard
            return False
        if self.talker is None:
            self.talker, self.started, self.last_heard = user, now, now
            self._last_refusal = None
            self.events.append(Event("tx start", user, now))
            return True
        if self.talker != user:
            self._refuse(user, now, "busy")
            return False
        self.last_heard = now
        if now - self.started > self.max_tx_s:
            self._cut.add(user)
            self.flush = True
            self.events.append(Event("tx cut", user, now, f"over {self.max_tx_s:.0f} s"))
            return False
        return True

    def idle(self, now: float) -> None:
        if self.talker is not None and now - self.last_heard >= self.release_s:
            self.events.append(Event("tx end", self.talker, now, f"{self.last_heard - self.started:.1f} s"))
            self._cut.discard(self.talker)
            self.talker = None
        self._cut = {u for u in self._cut if u == self.talker}

    def set_muted(self, muted: bool, now: float) -> None:
        self.muted = muted
        self._last_refusal = None
        if muted and self.talker is not None:
            self.events.append(Event("tx cut", self.talker, now, "muted"))
            self.flush = True
            self.talker = None
            self._cut.clear()

    def _refuse(self, user: str, now: float, why: Refusal) -> None:
        if self._last_refusal == (user, why):
            return
        self._last_refusal = (user, why)
        self.events.append(Event("refused", user, now, why))


def lead_in(ms: int, level_dbfs: float = -24.0, hz: float = 1000.0) -> list[int]:
    n = RATE * ms // 1000
    amp = 32767 * 10 ** (level_dbfs / 20)
    return [int(amp * math.sin(2 * math.pi * hz * i / RATE)) for i in range(n)]


def should_send(gate: VoiceGate, tx: Transmitter, level_dbfs: float, playing: bool = False) -> bool:
    if tx.active or playing:
        gate.reset()
        return False
    return gate.feed(level_dbfs)


def static_bed(ms: int, level_dbfs: float, seed: int = 1, low_hz: float = 300.0, high_hz: float = 3000.0) -> list[int]:
    """Soft static at an RMS level, kept to the voice band.

    The radio cable keys on sound and drops in the pauses of speech; a faint bed under the
    dispatcher's voice holds it keyed (stage 1 test, 2026-12-08).
    """
    n = RATE * ms // 1000
    rng = random.Random(seed)
    hp = math.exp(-2 * math.pi * low_hz / RATE)
    lp = 1 - math.exp(-2 * math.pi * high_hz / RATE)
    out: list[float] = []
    prev_in = prev_hp = low = 0.0
    for _ in range(n):
        x = rng.gauss(0.0, 1.0)
        prev_hp = hp * (prev_hp + x - prev_in)
        prev_in = x
        low += lp * (prev_hp - low)
        out.append(low)
    rms = math.sqrt(sum(v * v for v in out) / n) if n else 0.0
    if not rms:
        return [0] * n
    scale = 32768 * 10 ** (level_dbfs / 20) / rms
    return [max(-32768, min(32767, int(v * scale))) for v in out]


def voice_level(samples: list[int], gain_db: float, ceiling_dbfs: float) -> list[int]:
    """A dispatcher's audio turned down and held under a ceiling: louder audio overdrives the cable."""
    gain = 10 ** (gain_db / 20)
    top = int(32767 * 10 ** (ceiling_dbfs / 20))
    return [max(-top, min(top, round(s * gain))) for s in samples]
