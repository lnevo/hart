"""The type names strand_keys.py keys every level's strands with, and the error its functions raise
(LowerLevelMapError)."""

from __future__ import annotations

from collections.abc import Callable

import publish_draft  # noqa: F401  first: it puts the plugin on the path
from schematic.plan_tracks import Leg

Ref = tuple[str, bool]  # a strand's (piece reference, whether it runs against the piece): piece_refs
Beyond = Callable[[Leg], str]  # the key of what is beyond a connector end (band_refs)


class LowerLevelMapError(RuntimeError):
    """The lower level's device-map rows, masts.csv's lower level rows or the lower level drawing break a rule
    device_map_as_built_reader reads them by; the message names the file and row, or the switch or track."""
