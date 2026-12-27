"""A clock that sleeps by adding to its time, for the capacity and triage gate tests; no tests."""

from __future__ import annotations


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.t = start
        self.slept = list[float]()

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds
