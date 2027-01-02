"""Seconds per phase of a ux_measure.py run (--timing): archive/history/wiki/projects/ux-eight.md."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

_LOCK = threading.Lock()
_LOCAL = threading.local()
TOTALS: dict[tuple[str, str], list[float]] = {}


def page(name: str) -> None:
    # why: Chrome tabs run in worker threads, so the page a phase belongs to is kept per thread
    _LOCAL.page = name


@contextmanager
def phase(name: str) -> Iterator[None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        spent = time.perf_counter() - start
        key = (getattr(_LOCAL, "page", ""), name)
        with _LOCK:
            got = TOTALS.setdefault(key, [0.0, 0])
            got[0] += spent
            got[1] += 1


def table() -> str:
    with _LOCK:
        rows = {k: list(v) for k, v in TOTALS.items()}
    pages = sorted({p for p, _ in rows})
    names = sorted({n for _, n in rows})
    lines = ["phase\t" + "\t".join(p or "(run)" for p in pages) + "\tall"]
    for n in names:
        cells = [rows.get((p, n), [0.0, 0]) for p in pages]
        total = sum(c[0] for c in cells)
        lines.append(f"{n}\t" + "\t".join(f"{c[0]:.2f}s/{c[1]:g}" if c[1] else "-" for c in cells) + f"\t{total:.2f}s")
    return "\n".join(lines)
