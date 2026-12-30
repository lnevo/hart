"""The Dispatcher System's station tracks, by block name: the lower level block rows the device master marks `stop`, or,
while the feature is parked (hartlib.layout.parked), the stations of its frozen MoveInProgress sensors.

    python3 -m hartlib.layout.dispatcher_stations     the names, one per line
"""

from __future__ import annotations

from collections.abc import Collection

from . import devices, parked
from .levels import LOWER
from ..core.errors import FactsError

SENSOR = "MoveInProgress"


def names(parked_features: Collection[str] = parked.PARKED) -> tuple[str, ...]:
    if "dispatcher" in parked_features:
        users = (s.findtext("userName") or "" for s in parked.read().iter("sensor"))
        found = [u.removeprefix(SENSOR).replace("_", " ") for u in users if u.startswith(SENSOR)]
    else:
        found = [r.user_name for r in devices.load() if r.level == LOWER and r.layer == "block" and r.stop == "yes"]
    if not found:
        raise FactsError("no Dispatcher station: no block row marked stop, or no MoveInProgress sensor while parked")
    return tuple(found)


if __name__ == "__main__":
    print("\n".join(names()))
