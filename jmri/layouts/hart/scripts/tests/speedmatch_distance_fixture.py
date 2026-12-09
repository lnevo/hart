"""The loop-1 ring, event maker and lengths file the speed-match tests share (docs/jmri/speedmatching/RUNBOOK.md)."""

from __future__ import annotations

from test_speedmatch import analyze
from lengths_fixture import write_lengths


ORDER1 = analyze.route_order("loop1")
LEN1 = dict.fromkeys(ORDER1, 1500.0)


def steady(order, start, v, lengths, n, t0=100.0, step=1):
    """n ACTIVE events at one speed, entering the sensors of the ring in order from `start`."""
    out, t, i = [], t0, order.index(start)
    for _ in range(n):
        out.append((t, order[i]))
        t += lengths[order[i]] / v
        i = (i + step) % len(order)
    return out


def loop_csv(path, loop):
    write_lengths(path, {name: (60, 59.055) for _sensor, name in loop})  # 59.055 in is 1500 mm
