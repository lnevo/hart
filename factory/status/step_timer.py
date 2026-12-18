from __future__ import annotations

import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TextIO


class Steps:
    def __init__(self, prefix: str, out: TextIO | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self.prefix, self.out, self.clock = prefix, out, clock
        self.start = clock()
        self.times: list[tuple[str, float]] = []

    @contextmanager
    def step(self, name: str) -> Iterator[None]:
        # why: the line is written even when the step raises, so a crash still shows where the time went
        t = self.clock()
        try:
            yield
        finally:
            took = self.clock() - t
            self.times.append((name, took))
            print(f"{self.prefix}: step {name} {took:.2f}s", file=self.out or sys.stderr)

    def total(self) -> float:
        took = self.clock() - self.start
        print(f"{self.prefix}: total {took:.2f}s", file=self.out or sys.stderr)
        return took
